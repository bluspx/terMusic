"""
Unit tests for macOS (Intel x86_64 & Apple Silicon arm64) player discovery,
audio resolution, CAVA config generation, and HUD rendering.
"""

from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from termusic.artwork.fetcher import ArtworkFetcher
from termusic.artwork.palette import AlbumPalette
from termusic.audio.cava import CavaManager
from termusic.audio.macos import MacOSAudioResolver, MacOSAudioStream
from termusic.macos.detector import MacOSPlayerDetector
from termusic.macos.player import MacOSController
from termusic.mpris.player import PlayerState, TrackMetadata
from termusic.platform import find_binary, parse_version_tuple
from termusic.ui.layout import ResponsiveLayoutEngine
from termusic.ui.views import render_stream_stats_hud


def test_parse_version_tuple():
    assert parse_version_tuple("14.2.1") == (14, 2, 1)
    assert parse_version_tuple("15.4") == (15, 4, 0)
    assert parse_version_tuple("1.0.0-alpha") == (1, 0, 0)
    assert parse_version_tuple("") == (0, 0, 0)


def test_find_binary_homebrew_paths():
    with patch("termusic.platform.shutil.which", return_value=None), patch(
        "termusic.platform.os.path.isfile",
        side_effect=lambda p: p == "/opt/homebrew/bin/cava",
    ), patch("termusic.platform.os.access", return_value=True):
        assert find_binary("cava") == "/opt/homebrew/bin/cava"

    with patch("termusic.platform.shutil.which", return_value=None), patch(
        "termusic.platform.os.path.isfile",
        side_effect=lambda p: p == "/usr/local/bin/cava",
    ), patch("termusic.platform.os.access", return_value=True):
        assert find_binary("cava") == "/usr/local/bin/cava"


def test_macos_audio_resolver_sonoma_coreaudio_tap():
    resolver = MacOSAudioResolver()
    devices = [
        {"_name": "MacBook Pro Speakers", "coreaudio_default_audio_output_device": "spaudio_yes"},
    ]
    with patch("termusic.audio.macos.find_binary", return_value="/opt/homebrew/bin/cava"), patch(
        "termusic.audio.macos.get_arch", return_value="arm64"
    ):
        stream, diag = resolver.resolve_stream_for_player(
            player_source="Spotify",
            player_pid=1234,
            bus_name="macos:spotify",
            macos_version=(15, 2, 0),
            cava_version=(1, 0, 0),
            devices=devices,
        )

    assert stream is not None
    assert diag is None
    assert stream.method == "coreaudio"
    assert stream.source == "tap"
    assert stream.backend == "CoreAudio"
    assert stream.arch == "arm64"


def test_macos_audio_resolver_intel_legacy_blackhole():
    resolver = MacOSAudioResolver()
    devices = [
        {"_name": "Built-in Output", "coreaudio_default_audio_output_device": "spaudio_yes"},
        {"_name": "BlackHole 2ch", "coreaudio_device_input": 2},
    ]
    with patch("termusic.audio.macos.find_binary", return_value="/usr/local/bin/cava"), patch(
        "termusic.audio.macos.get_arch", return_value="x86_64"
    ):
        stream, diag = resolver.resolve_stream_for_player(
            player_source="Spotify",
            player_pid=1234,
            bus_name="macos:spotify",
            macos_version=(13, 6, 0),
            cava_version=(1, 0, 0),
            devices=devices,
        )

    assert stream is not None
    assert diag is None
    assert stream.method == "portaudio"
    assert stream.source == "BlackHole 2ch"
    assert stream.backend == "PortAudio"
    assert stream.arch == "x86_64"


def test_macos_audio_resolver_missing_cava():
    resolver = MacOSAudioResolver()
    with patch("termusic.audio.macos.find_binary", return_value=None):
        stream, diag = resolver.resolve_stream_for_player("Spotify", 123, "macos:spotify")
    assert stream is None
    assert diag is not None
    assert "cava" in diag.lower()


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

    # ArtworkFetcher loads cached file:// and data:image/png;base64, URIs cleanly
    fetcher = ArtworkFetcher()
    img1 = fetcher._load_image_sync(state.metadata.art_url)
    img2 = fetcher._load_image_sync(f"data:image/png;base64,{b64_png}")
    assert img1 is not None and img1.size == (8, 8)
    assert img2 is not None and img2.size == (8, 8)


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


def test_cava_manager_macos_config_generation(tmp_path):
    mgr = CavaManager(bars=16)

    class DummyProc:
        pid = 99999
        stderr = None

        def poll(self):
            return None

    with patch("termusic.audio.cava.PIPE_DIR", tmp_path), patch(
        "termusic.audio.cava.CACHE_DIR", tmp_path
    ), patch("termusic.audio.cava.find_binary", return_value="/opt/homebrew/bin/cava"), patch(
        "termusic.audio.cava.os.mkfifo"
    ), patch(
        "termusic.audio.cava.os.open", return_value=42
    ), patch(
        "termusic.audio.cava.os.close"
    ), patch(
        "termusic.audio.cava.os.killpg"
    ), patch(
        "termusic.audio.cava.subprocess.Popen", return_value=DummyProc()
    ) as mock_popen:
        started = mgr.start(
            source_serial="BlackHole 2ch",
            bars=16,
            method="portaudio",
            source="BlackHole 2ch",
        )
        assert started is True
        conf_path = Path(mock_popen.call_args.args[0][2])
        conf_text = conf_path.read_text()
        assert "method = portaudio" in conf_text
        assert "source = BlackHole 2ch" in conf_text
        assert " " not in conf_path.name
        mgr.stop()


def test_render_stream_stats_hud_macos():
    player = PlayerState(
        bus_name="macos:spotify",
        source_name="Spotify",
        pid=4321,
        status="Playing",
        position_sec=30.0,
    )
    player.metadata = TrackMetadata(
        title="Apple Silicon Beat",
        artist="Mac Artist",
        album="Arm64",
        length_sec=180.0,
        source_name="Spotify",
    )
    stream = MacOSAudioStream(
        object_serial="tap",
        node_id="arm64",
        application_name="Spotify",
        state="running",
        pid=4321,
        method="coreaudio",
        source="tap",
        device_name="MacBook Pro Speakers",
        arch="arm64",
        backend="CoreAudio",
    )
    layout = ResponsiveLayoutEngine.calculate_layout(90, 25, cava_enabled=True, lyrics_enabled=True, info_enabled=True)
    rows = render_stream_stats_hud(player=player, stream=stream, layout=layout, palette=AlbumPalette.default_theme())
    assert len(rows) == layout.info_h
    hud_text = "\n".join(rows)
    assert "CoreAudio/CAVA" in hud_text
    assert "#tap" in hud_text


def test_app_macos_wiring_and_coreaudio_fallback():
    from termusic.app import TerMusicApp

    with patch("termusic.app.IS_MACOS", True):
        app = TerMusicApp()
        assert app.cava_enabled is False
        assert isinstance(app.mpris_controller, MacOSController)
        assert isinstance(app.detector, MacOSPlayerDetector)
        assert isinstance(app.pipewire, MacOSAudioResolver)

        app_opt_in = TerMusicApp(cava_enabled=True)
        assert app_opt_in.cava_enabled is True
        app_opt_in.shutdown()

        stream = MacOSAudioStream(
            object_serial="tap",
            node_id="arm64",
            application_name="Spotify",
            state="running",
            pid=111,
            method="coreaudio",
            source="tap",
            device_name="MacBook Pro Speakers",
            arch="arm64",
            backend="CoreAudio",
        )
        # Simulate CoreAudio tap failing and PortAudio auto succeeding
        with patch.object(app.cava, "start", side_effect=[False, True]) as mock_start:
            ok = app._start_cava_for_stream(stream, bars=24)

        assert ok is True
        assert mock_start.call_count == 2
        assert stream.method == "portaudio"
        assert stream.source == "auto"
        assert stream.backend == "PortAudio"
        assert app._stream_diagnostic is not None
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
