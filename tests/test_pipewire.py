"""
Unit tests for PipeWire isolation and stream matching.
"""

from termusic.audio.pipewire import PipeWireResolver, PipeWireStream


def test_resolve_stream_exact_pid():
    resolver = PipeWireResolver()
    # Mock streams
    dummy_streams = [
        PipeWireStream(
            node_id=10,
            object_serial=1001,
            node_name="spotify",
            application_name="Spotify",
            media_name="Spotify",
            client_id=5,
            pid=4242,
            state="running",
        ),
        PipeWireStream(
            node_id=11,
            object_serial=1002,
            node_name="system_notification",
            application_name="libcanberra",
            media_name="Bell",
            client_id=6,
            pid=9999,
            state="running",
        ),
    ]

    # Monkeypatch get_all_playback_streams
    resolver.get_all_playback_streams = lambda: dummy_streams

    stream, diag = resolver.resolve_stream_for_player("Spotify", 4242, "org.mpris.MediaPlayer2.spotify")
    assert stream is not None
    assert stream.object_serial == 1001
    assert stream.pid == 4242
    assert diag is None


def test_never_fall_back_silently():
    resolver = PipeWireResolver()
    # No matching stream
    resolver.get_all_playback_streams = lambda: [
        PipeWireStream(
            node_id=11,
            object_serial=1002,
            node_name="system_notification",
            application_name="libcanberra",
            media_name="Bell",
            client_id=6,
            pid=9999,
            state="running",
        )
    ]

    stream, diag = resolver.resolve_stream_for_player("Spotify", 1234, "org.mpris.MediaPlayer2.spotify")
    assert stream is None
    assert diag is not None
    assert "not found" in diag.lower()
