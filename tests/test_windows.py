"""
Unit tests for Windows SMTC detection, playback controls, Windows terminal input/resize,
HUD rendering, and app dispatch.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from termusic.artwork.palette import AlbumPalette
from termusic.mpris.player import PlayerState, TrackMetadata
from termusic.ui.layout import ResponsiveLayoutEngine
from termusic.ui.spectrum import SpectrumVisualizer
from termusic.ui.terminal import TerminalManager
from termusic.ui.views import render_idle_view, render_player_view, render_stream_stats_hud
from termusic.windows.detector import WindowsPlayerDetector, timespan_to_seconds
from termusic.windows.player import WindowsController


def test_timespan_to_seconds():
    assert timespan_to_seconds(timedelta(seconds=42.5)) == 42.5
    assert timespan_to_seconds(150_000_000) == 15.0
    assert timespan_to_seconds(SimpleNamespace(duration=300_000_000)) == 30.0
    assert timespan_to_seconds(None) == 0.0


def test_windows_identify_music_source():
    det = WindowsPlayerDetector()
    assert det.identify_music_source("Spotify.exe") == "Spotify"
    assert det.identify_music_source("AppleInc.AppleMusicWin_nzyj5cx40ttqa!App") == "Apple Music"
    assert det.identify_music_source("com.github.th-ch.youtube-music") == "YouTube Music"
    assert det.identify_music_source("chrome.exe", title="LOUIE V", album="Area 51") == "YouTube Music"
    assert det.identify_music_source("firefox.exe", title="Track", album="Single") == "YouTube Music"
    assert det.identify_music_source("msedge.exe", title="Random Video", album="") is None
    assert det.identify_music_source("firefox.exe", title="Song - YouTube Music", album="") == "YouTube Music"


def test_windows_build_player_state_and_selection():
    det = WindowsPlayerDetector()
    raw = [
        {
            "app_id": "firefox.exe",
            "status_code": 4,  # Playing
            "title": "Midnight City",
            "artist": "M83",
            "album": "Hurry Up, We're Dreaming",
            "position_sec": 35.0,
            "duration_sec": 243.0,
            "art_url": "",
            "can_seek": True,
        },
        {
            "app_id": "Spotify.exe",
            "status_code": 5,  # Paused
            "title": "Old Track",
            "artist": "Artist",
            "album": "Album",
            "position_sec": 10.0,
            "duration_sec": 200.0,
            "art_url": "",
            "can_seek": True,
        },
    ]

    with patch.object(det, "_poll_powershell_sessions", return_value=raw), patch(
        "termusic.windows.detector.WinRTSessionManager", None
    ):
        selected = det.get_selected_player()

    assert selected is not None
    assert selected.bus_name == "windows:firefox.exe"
    assert selected.source_name == "YouTube Music"
    assert selected.is_playing is True
    assert selected.metadata.title == "Midnight City"
    assert selected.metadata.length_sec == 243.0


def test_windows_controller_seek_ticks():
    ctrl = WindowsController()
    with patch.object(ctrl, "_dispatch") as mock_dispatch:
        ctrl.play_pause("windows:Spotify.exe")
        ctrl.next("windows:Spotify.exe")
        ctrl.previous("windows:Spotify.exe")
        ctrl.seek("windows:Spotify.exe", +5.0, current_pos=20.0)
        ctrl.seek("windows:Spotify.exe", -10.0, current_pos=3.0)

    assert mock_dispatch.call_args_list[0].args == ("windows:Spotify.exe", "play_pause")
    assert mock_dispatch.call_args_list[1].args == ("windows:Spotify.exe", "next")
    assert mock_dispatch.call_args_list[2].args == ("windows:Spotify.exe", "previous")
    assert mock_dispatch.call_args_list[3].kwargs["target_ticks"] == 250_000_000
    # Clamped at 0
    assert mock_dispatch.call_args_list[4].kwargs["target_ticks"] == 0


def test_windows_terminal_keys_and_resize():
    seq = iter(["\xe0", "M", "\xe0", "K", " ", "\x1b", "\x03", "Q"])

    class DummyMsvcrt:
        @staticmethod
        def kbhit():
            return True

        @staticmethod
        def getwch():
            return next(seq)

    with patch("termusic.ui.terminal.IS_WINDOWS", True), patch("termusic.ui.terminal.msvcrt", DummyMsvcrt):
        term = TerminalManager()
        term._is_raw = True
        assert term.read_key() == "right"
        assert term.read_key() == "left"
        assert term.read_key() == "space"
        assert term.read_key() == "esc"
        assert term.read_key() == "ctrl_c"
        assert term.read_key() == "q"

        with patch.object(term, "get_size", side_effect=[(100, 30), (100, 30), (120, 40)]):
            term._last_size = (100, 30)
            assert term.has_resized() is False
            assert term.has_resized() is False
            assert term.has_resized() is True


def test_render_windows_hud_and_idle():
    player = PlayerState(
        bus_name="windows:Spotify.exe",
        source_name="Spotify",
        status="Playing",
        position_sec=15.0,
    )
    player.metadata = TrackMetadata(
        title="Windows Beat",
        artist="PC Artist",
        album="Win11",
        length_sec=180.0,
        source_name="Spotify",
    )
    layout = ResponsiveLayoutEngine.calculate_layout(90, 25, cava_enabled=False, lyrics_enabled=True, info_enabled=True)
    vis = SpectrumVisualizer(num_bars=layout.spectrum_bars, max_height=layout.spectrum_h)

    with patch("termusic.ui.views.IS_WINDOWS", True), patch("termusic.ui.views.IS_MACOS", False):
        hud_rows = render_stream_stats_hud(player=player, stream=None, layout=layout, palette=AlbumPalette.default_theme())
        view_rows = render_player_view(
            player=player,
            spectrum=vis,
            artwork_lines=["ART_ROW"] * layout.art_h,
            layout=layout,
            palette=AlbumPalette.default_theme(),
            show_info_hud=True,
        )
        idle_rows = render_idle_view(layout=layout, palette=AlbumPalette.default_theme())

    assert "Windows SMTC" in "\n".join(hud_rows)
    assert "[V]" not in "\n".join(view_rows)
    assert "Apple Music" in "\n".join(idle_rows)


def test_app_windows_wiring_disables_cava():
    from termusic.app import TerMusicApp

    with patch("termusic.app.IS_WINDOWS", True), patch("termusic.app.IS_MACOS", False):
        app = TerMusicApp(cava_enabled=True)
        assert app.cava_enabled is False
        assert app.pipewire is None
        assert isinstance(app.mpris_controller, WindowsController)
        assert isinstance(app.detector, WindowsPlayerDetector)
        assert app.handle_input("v", 24) is True
        assert app.cava_enabled is False
        app.shutdown()
