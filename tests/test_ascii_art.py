"""
Unit tests for ASCII artwork conversion and fallback generator.
"""

from PIL import Image
from termusic.artwork.ascii_art import ASCIIArtworkConverter
from termusic.ui.colors import strip_ansi, visible_len


def test_ascii_conversion():
    converter = ASCIIArtworkConverter()
    img = Image.new("RGB", (100, 100), color=(128, 64, 200))
    lines = converter.convert_image(img, max_w=24, max_h=12)

    assert len(lines) > 0
    assert len(lines) <= 12
    # Check that visible length matches width
    for line in lines:
        vlen = visible_len(line)
        assert vlen > 0
        assert vlen <= 24


def test_fallback_artwork():
    converter = ASCIIArtworkConverter()
    lines = converter.create_fallback_artwork(width=20, height=8)

    assert len(lines) == 8
    for line in lines:
        assert visible_len(line) == 20
