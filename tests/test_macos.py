"""
Unit tests for macOS (Intel x86_64 & Apple Silicon arm64) player discovery,
artwork decoding/fallback, no-CAVA app behavior, and HUD rendering.
"""

from __future__ import annotations

import base64
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from termusic.artwork.fetcher import ArtworkFetcher
from termusic.artwork.palette import AlbumPalette
from termusic.macos.detector import MacOSPlayerDetector, _cache_base64_artwork
from termusic.macos.player import MacOSController
from termusic.mpris.player import PlayerState, TrackMetadata
from termusic.platform import find_binary, parse_version_tuple
from termusic.ui.layout import ResponsiveLayoutEngine
from termusic.ui.spectrum import SpectrumVisualizer
from termusic.ui.views import render_player_view, render_stream_stats_hud


def test_parse_version_tuple():
    assert parse_version_tuple("14.2.1") == (14, 2, 1)
    assert parse_version_tuple("15.4") == (15, 4, 0)
    assert parse_version_tuple("1.0.0-alpha") == (1, 0, 0)
    assert parse_version_tuple("") == (0, 0, 0)


def test_find_binary_homebrew_paths():
    with patch("termusic.platform.shutil.which", return_value=None), patch(
        "termusic.platform.os.path.isfile",
        side_effect=lambda p: p == "/opt/homebrew/bin/media-control",
    ), patch("termusic.platform.os.access", return_value=True):
        assert find_binary("media-control") == "/opt/homebrew/bin/media-control"

    with patch("termusic.platform.shutil.which", return_value=None), patch(
        "termusic.platform.os.path.isfile",
        side_effect=lambda p: p == "/usr/local/bin/media-control",
    ), patch("termusic.platform.os.access", return_value=True):
        assert find_binary("media-control") == "/usr/local/bin/media-control"


def test_macos_identify_music_source():
    detector = MacOSPlayerDetector()
    assert detector.identify_music_source("com.spotify.client") == "Spotify"
    assert detector.identify_music_source("com.apple.Music") == "Apple Music"
    assert detector.identify_music_source("com.github.th-ch.youtube-music") == "YouTube Music"
    assert detector.identify_music_source("com.google.Chrome", title="Some Video", has_ytm_browser_tab=False) is None
    assert detector.identify_music_source("com.google.Chrome", title="Track", has_ytm_browser_tab=True) == "YouTube Music"
    assert detector.identify_music_source("com.apple.Safari", title="Song - YouTube Music") == "YouTube Music"
    assert detector.identify_music_source("org.mozilla.firefox", title="LOUIE V", album="Area 51") == "YouTube Music"
    assert detector.identify_music_source("org.mozilla.firefox", title="Random Video", album="") is None


def test_cache_base64_artwork_validation(tmp_path):
    buf = BytesIO()
    Image.new("RGB", (8, 8), (255, 80, 30)).save(buf, format="PNG")
    b64_png = base64.b64encode(buf.getvalue()).decode("ascii")

    with patch("termusic.macos.detector.ARTWORK_CACHE_DIR", tmp_path):
        # Supports data URI prefix, whitespace, and stripped padding
        unpadded = f"data:image/png;base64,{b64_png}".rstrip("=")
        url = _cache_base64_artwork(f"  {unpadded}\n")
        assert url.startswith("file://")
        assert Path(url[7:]).exists()

        # Corrupt / non-image bytes must be rejected so fallback can run
        assert _cache_base64_artwork(base64.b64encode(b"not an image at all" * 4).decode("ascii")) == ""
        assert _cache_base64_artwork("!!!invalid!!!") == ""


def test_macos_parse_media_control_dict_and_artwork(tmp_path):
    buf = BytesIO()
    Image.new("RGB", (8, 8), (120, 40, 200)).save(buf, format="PNG")
    b64_png = base64.b64encode(buf.getvalue()).decode("ascii")

    detector = MacOSPlayerDetector()
    with patch("termusic.macos.detector.ARTWORK_CACHE_DIR", tmp_path):
        state = detector.parse_media_control_dict(
            {
                "bundleIdentifier": "com.spotify.client",
                "title": "Midnight City",
                "artist": "M83",
                "album": "Hurry Up, We're Dreaming",
                "duration": 243.0,
                "elapsedTime": 42.5,
                "playing": True,
                "artworkData": b64_png,
                "processIdentifier": 9876,
            },
            source_name="Spotify",
        )

    assert state.bus_name == "macos:spotify"
    assert state.is_playing is True
    assert state.pid == 9876
    assert state.metadata.title == "Midnight City"
    assert state.metadata.artist == "M83"
    assert state.metadata.length_sec == 243.0
    assert state.metadata.art_url.startswith("file://")
    art_path = Path(state.metadata.art_url[7:])
    assert art_path.exists()
    assert art_path.parent == tmp_path

    fetcher = ArtworkFetcher()
    img1 = fetcher._load_image_sync(state.metadata.art_url)
    img2 = fetcher._load_image_sync(f"data:image/png;base64,{b64_png}")
    assert img1 is not None and img1.size == (8, 8)
    assert img2 is not None and img2.size == (8, 8)
    fetcher.shutdown()


def test_artwork_fetcher_itunes_fallback(tmp_path):
    buf = BytesIO()
    Image.new("RGB", (12, 12), (40, 200, 140)).save(buf, format="JPEG")
    jpg_bytes = buf.getvalue()

    search_json = json.dumps({
        "results": [{"artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/x/100x100bb.jpg"}]
    }).encode("utf-8")

    fetcher = ArtworkFetcher()
    fetcher._cache_dir = tmp_path

    key = fetcher.get_track_art_key("Blinding Lights (Official Video)", "The Weeknd")
    assert key.startswith("trackart://")

    with patch("termusic.artwork.fetcher.http_get_bytes", side_effect=[search_json, jpg_bytes]) as mock_http:
        img = fetcher._load_image_sync(key, title="Blinding Lights (Official Video)", artist="The Weeknd")

    assert img is not None
    assert img.size == (12, 12)
    # Upgraded 100x100bb -> 600x600bb
    assert "600x600bb" in mock_http.call_args_list[1].args[0]
    fetcher.shutdown()


def test_macos_controller_applescript_and_seek():
    ctrl = MacOSController()
    with patch("termusic.macos.player.run_osascript") as mock_osa:
        ctrl.play_pause("macos:spotify")
        ctrl.next("macos:music")
        ctrl.seek("macos:spotify", 5.0)

    calls = [c.args[0] for c in mock_osa.call_args_list]
    assert any('tell application "Spotify" to playpause' in c for c in calls)
    assert any('tell application "Music" to next track' in c for c in calls)
    assert any("set player position to newPos" in c for c in calls)


def test_render_macos_hud_and_controls_hide_cava():
    player = PlayerState(
        bus_name="macos:music",
        source_name="Apple Music",
        pid=4321,
        status="Playing",
        position_sec=30.0,
    )
    player.metadata = TrackMetadata(
        title="Apple Silicon Beat",
        artist="Mac Artist",
        album="Arm64",
        length_sec=180.0,
        source_name="Apple Music",
    )
    layout = ResponsiveLayoutEngine.calculate_layout(90, 25, cava_enabled=False, lyrics_enabled=True, info_enabled=True)
    vis = SpectrumVisualizer(num_bars=layout.spectrum_bars, max_height=layout.spectrum_h)

    with patch("termusic.ui.views.IS_MACOS", True):
        rows = render_stream_stats_hud(player=player, stream=None, layout=layout, palette=AlbumPalette.default_theme())
        view_rows = render_player_view(
            player=player,
            spectrum=vis,
            artwork_lines=["ART_ROW"] * layout.art_h,
            layout=layout,
            palette=AlbumPalette.default_theme(),
            show_info_hud=True,
        )

    assert len(rows) == layout.info_h
    hud_text = "\n".join(rows)
    assert "macOS MediaSession" in hud_text
    assert "CAVA" not in hud_text

    view_text = "\n".join(view_rows)
    assert "[V]" not in view_text
    assert "[L]" in view_text


def test_app_macos_disables_cava_completely():
    from termusic.app import TerMusicApp

    with patch("termusic.app.IS_MACOS", True):
        app = TerMusicApp(cava_enabled=True)
        assert app.cava_enabled is False
        assert app.pipewire is None
        assert isinstance(app.mpris_controller, MacOSController)
        assert isinstance(app.detector, MacOSPlayerDetector)

        # Pressing 'v' on macOS must keep CAVA disabled
        assert app.handle_input("v", 24) is True
        assert app.cava_enabled is False
        app.shutdown()


def test_cli_parse_args():
    from termusic.__main__ import parse_args

    default_args = parse_args([])
    assert default_args.cava is False
    assert default_args.no_cava is False
    assert default_args.no_lyrics is False

    cava_args = parse_args(["--cava", "--no-lyrics"])
    assert cava_args.cava is True
    assert cava_args.no_cava is False
    assert cava_args.no_lyrics is True

    no_cava_args = parse_args(["--no-cava"])
    assert no_cava_args.no_cava is True
