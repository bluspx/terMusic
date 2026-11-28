"""
Unit tests for adaptive album palette extraction and interpolation.
"""

from PIL import Image
from termusic.artwork.palette import PaletteExtractor, AlbumPalette, lerp_rgb


def test_palette_extraction_vibrant():
    img = Image.new("RGB", (64, 64), (200, 30, 80))
    pal = PaletteExtractor.extract_from_image(img)

    assert pal.dominant is not None
    assert pal.secondary is not None
    assert pal.highlight is not None
    assert pal.muted is not None

    assert "\033[38;2;" in pal.dominant_ansi
    assert "\033[38;2;" in pal.highlight_ansi
    assert "\033[38;2;" in pal.secondary_ansi


def test_palette_fallback():
    img = Image.new("RGB", (1, 1), (0, 0, 0))
    pal = PaletteExtractor.extract_from_image(img)

    assert pal.dominant is not None


def test_palette_lerp():
    p1 = AlbumPalette((0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0))
    p2 = AlbumPalette((100, 100, 100), (100, 100, 100), (100, 100, 100), (100, 100, 100))

    mid = p1.lerp(p2, 0.5)
    assert mid.dominant == (50, 50, 50)
    assert mid.highlight == (50, 50, 50)
