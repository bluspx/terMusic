"""
Unit tests for track information & audio stream telemetry HUD rendering.
"""

from termusic.audio.pipewire import PipeWireStream
from termusic.mpris.player import PlayerState, TrackMetadata
from termusic.artwork.palette import AlbumPalette
from termusic.ui.layout import ResponsiveLayoutEngine
from termusic.ui.spectrum import SpectrumVisualizer
from termusic.ui.views import render_stream_stats_hud, render_player_view


def test_render_stream_stats_hud():
    player = PlayerState(
        bus_name="org.mpris.MediaPlayer2.spotify",
        source_name="Spotify",
        pid=12345,
        status="Playing",
        position_sec=45.0,
    )
    player.metadata = TrackMetadata(
        title="Telemetry Test Track",
        artist="Audio Engineer",
        album="Diagnostics Album",
        length_sec=180.0,
        track_id="spotify:track:abc12345",
        source_name="Spotify",
    )
    stream = PipeWireStream(
        node_id=42,
        object_serial=9988,
        node_name="spotify",
        application_name="Spotify",
        media_name="Playback Stream",
        client_id=12,
        pid=12345,
        state="running",
    )
    layout = ResponsiveLayoutEngine.calculate_layout(90, 25, cava_enabled=True, lyrics_enabled=True, info_enabled=True)
    pal = AlbumPalette.default_theme()

    hud_rows = render_stream_stats_hud(
        player=player,
        stream=stream,
        layout=layout,
        palette=pal,
        diagnostic_msg=None,
    )

    assert len(hud_rows) == layout.info_h
    hud_text = "\n".join(hud_rows)

    assert "TELEMETRY" in hud_text
    assert "PipeWire" in hud_text
    assert "9988" in hud_text
    assert "Telemetry Test Track" in hud_text
    assert "Audio Engineer" in hud_text


def test_render_player_view_with_hud_and_lyrics():
    player = PlayerState(
        bus_name="org.mpris.MediaPlayer2.spotify",
        source_name="Spotify",
        status="Playing",
    )
    player.metadata = TrackMetadata(
        title="Live Song",
        artist="Rock Band",
        length_sec=200.0,
        source_name="Spotify",
    )
    vis = SpectrumVisualizer(num_bars=24, max_height=3)
    layout_hud = ResponsiveLayoutEngine.calculate_layout(80, 24, cava_enabled=True, lyrics_enabled=True, info_enabled=True)
    layout_no_hud = ResponsiveLayoutEngine.calculate_layout(80, 24, cava_enabled=True, lyrics_enabled=True, info_enabled=False)
    assert layout_hud.art_h < layout_no_hud.art_h
    pal = AlbumPalette.default_theme()

    # Render with HUD enabled - artwork must be preserved and scaled, HUD must be in bottom panel
    lines_hud = render_player_view(
        player=player,
        spectrum=vis,
        artwork_lines=["ART_CANVAS_ROW"] * layout_hud.art_h,
        layout=layout_hud,
        palette=pal,
        show_info_hud=True,
        active_lyrics=("Active singing lyric line", "Upcoming lyric line"),
    )

    assert len(lines_hud) == layout_hud.term_h
    hud_text = "\n".join(lines_hud)
    assert "ART_CANVAS_ROW" in hud_text
    assert "TELEMETRY" in hud_text
    assert "Active singing lyric line" in hud_text
    assert "[I]" in hud_text
    assert "[L]" in hud_text
