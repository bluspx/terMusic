"""
Unit tests for MPRIS metadata parsing and classification.
"""

from termusic.mpris.player import TrackMetadata
from termusic.mpris.detector import PlayerDetector


def test_track_metadata_from_dict():
    raw = {
        "xesam:title": ("s", "Test Track"),
        "xesam:artist": ("as", ["Artist Alpha", "Artist Beta"]),
        "xesam:album": ("s", "Greatest Hits"),
        "mpris:artUrl": ("s", "https://example.com/art.jpg"),
        "mpris:length": ("t", 180_000_000),
    }

    meta = TrackMetadata.from_mpris_dict(raw, source_name="Spotify")
    assert meta.title == "Test Track"
    assert meta.artist == "Artist Alpha, Artist Beta"
    assert meta.album == "Greatest Hits"
    assert meta.art_url == "https://example.com/art.jpg"
    assert meta.length_sec == 180.0
    assert meta.source_name == "Spotify"


def test_reject_plain_youtube():
    detector = PlayerDetector()
    props = {
        "Metadata": {
            "xesam:url": ("s", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            "xesam:title": ("s", "Rick Astley - Never Gonna Give You Up"),
        }
    }
    source = detector.identify_music_source("org.mpris.MediaPlayer2.chromium.instance123", props, pid=999)
    assert source is None  # Should NOT classify ordinary YouTube as YouTube Music


def test_accept_youtube_music_url():
    detector = PlayerDetector()
    props = {
        "Metadata": {
            "xesam:url": ("s", "https://music.youtube.com/watch?v=xyz123"),
            "xesam:title": ("s", "Song Title"),
        }
    }
    source = detector.identify_music_source("org.mpris.MediaPlayer2.brave.instance456", props, pid=888)
    assert source == "YouTube Music"
