"""
Unit tests for responsive layout engine across required terminal dimensions.
"""

import pytest
from termusic.ui.layout import ResponsiveLayoutEngine


@pytest.mark.parametrize(
    "width,height",
    [
        (40, 10),
        (55, 15),
        (70, 20),
        (90, 25),
        (120, 35),
        (160, 50),
    ],
)
def test_required_terminal_dimensions_artwork_mode(width, height):
    layout = ResponsiveLayoutEngine.calculate_layout(width, height, cava_enabled=False)

    assert layout.term_w == width
    assert layout.term_h == height
    assert layout.box_w == width
    assert layout.box_h == height
    assert layout.art_w <= width - 4
    assert layout.art_h <= height - 4
    assert layout.progress_bar_w >= 4
    assert layout.cava_enabled is False


@pytest.mark.parametrize(
    "width,height",
    [
        (40, 10),
        (55, 15),
        (70, 20),
        (90, 25),
        (120, 35),
        (160, 50),
    ],
)
def test_required_terminal_dimensions_cava_mode(width, height):
    layout = ResponsiveLayoutEngine.calculate_layout(width, height, cava_enabled=True)

    assert layout.term_w == width
    assert layout.term_h == height
    assert layout.box_w == width
    assert layout.box_h == height
    assert layout.art_w <= width - 4
    assert layout.art_h <= height - 4
    assert layout.progress_bar_w >= 4
    assert layout.cava_enabled is True


def test_extreme_small_dimensions():
    # Application must never crash even on tiny or unusual terminals
    for w, h in [(25, 6), (36, 10), (200, 100)]:
        layout = ResponsiveLayoutEngine.calculate_layout(w, h)
        assert layout.box_w > 0
        assert layout.box_h > 0
        assert layout.art_w > 0
        assert layout.art_h > 0


def test_default_cava_enabled():
    layout = ResponsiveLayoutEngine.calculate_layout(80, 24)
    assert layout.cava_enabled is True


def test_info_hud_compresses_artwork():
    layout_standard = ResponsiveLayoutEngine.calculate_layout(80, 24, info_enabled=False)
    layout_with_info = ResponsiveLayoutEngine.calculate_layout(80, 24, info_enabled=True)

    # Info HUD must compress available artwork height to fit in bottom panel
    assert layout_with_info.show_info is True
    assert layout_with_info.info_h > 0
    assert layout_with_info.art_h < layout_standard.art_h
    assert layout_with_info.avail_art_h < layout_standard.avail_art_h
