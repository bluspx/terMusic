"""
Unit tests for track switch transitions and automatic artwork updates.
"""

import time
from PIL import Image
from termusic.artwork.palette import AlbumPalette
from termusic.artwork.transition import TrackTransitionManager, apply_scanline_reveal, decode_title
from termusic.artwork.ascii_art import ASCIIArtworkConverter


def test_decode_title():
    text = "TEST TITLE"
    assert decode_title(text, 1.0) == "TEST TITLE"
    mid = decode_title(text, 0.5)
    assert len(mid) == len(text)
    assert mid.startswith("TEST")


def test_scanline_reveal():
    pal = AlbumPalette.default_theme()
    w, h = 20, 8
    old_art = ["O" * w] * h
    new_art = ["N" * w] * h

    res = apply_scanline_reveal(old_art, new_art, 0.5, w, h, pal)
    assert len(res) == h
    # At least top lines should be N and bottom lines should be O
    assert "N" in res[0]
    assert "O" in res[-1]


def test_transition_manager_lifecycle():
    tm = TrackTransitionManager(reveal_duration=0.1, title_duration=0.1)
    tm.on_track_changed("track_1", ["art_1"])

    assert tm.current_track_id == "track_1"
    assert tm.is_art_final is False
    assert tm.is_revealing() is False

    # Image arrives
    tm.on_image_loaded()
    assert tm.is_revealing() is True
    assert 0.0 <= tm.get_reveal_progress() <= 1.0

    time.sleep(0.12)
    assert tm.get_reveal_progress() >= 1.0

    tm.mark_complete()
    assert tm.is_art_final is True
    assert tm.is_revealing() is False


def test_animated_fallback_artwork_sheen():
    converter = ASCIIArtworkConverter()
    pal = AlbumPalette.default_theme()

    # Different phases should produce different rotating reflection lines
    art1 = converter.create_fallback_artwork(24, 12, pal, phase=0.0)
    art2 = converter.create_fallback_artwork(24, 12, pal, phase=1.57)

    assert len(art1) == 12
    assert len(art2) == 12
    assert art1 != art2  # Rotating sheen produces different ASCII characters
