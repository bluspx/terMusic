"""
Unit tests for spectrum visualizer alignment, smoothing, and terminal hyperlinks.
"""

from termusic.ui.spectrum import SpectrumVisualizer
from termusic.ui.colors import strip_ansi, visible_len


def test_spectrum_row_lengths_are_strictly_equal():
    """All rows of the spectrum must have the exact same visible length to prevent center glitching."""
    num_bars = 24
    max_height = 3
    vis = SpectrumVisualizer(num_bars=num_bars, max_height=max_height)

    # Simulate asymmetric frequencies where only bass/center has height, treble is 0
    raw = [200, 255, 180, 140, 100, 50, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    vis.update_frame(raw, is_playing=True)

    lines = vis.render_spectrum_lines()
    assert len(lines) == max_height

    # Check visible lengths of every row
    vlens = [visible_len(line) for line in lines]
    # Expected width: 24 bars * 2 chars - 1 trailing space = 47
    expected_len = num_bars * 2 - 1
    for i, vl in enumerate(vlens):
        assert vl == expected_len, f"Row {i} length {vl} != expected {expected_len}"

    # Waveform line should also match
    wf = vis.render_waveform_line()
    assert visible_len(wf) == expected_len


def test_osc8_hyperlink_visible_len():
    """OSC 8 terminal hyperlinks must not inflate visible string length."""
    url = "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"
    button_text = "[SOURCE: SPOTIFY ↗]"
    hyperlink = f"\033]8;;{url}\033\\\033[36m{button_text}\033[0m\033]8;;\033\\"

    assert visible_len(hyperlink) == len(button_text)
    assert strip_ansi(hyperlink) == button_text
