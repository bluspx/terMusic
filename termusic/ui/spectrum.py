"""
Hybrid ASCII audio spectrum visualiser with dynamic frequency bars and real-time waveform detail,
styled adaptively using the active AlbumPalette.
"""

from __future__ import annotations
from typing import List, Optional

from termusic.config import SPECTRUM_BLOCKS, WAVEFORM_SYMBOLS, THEME
from termusic.artwork.palette import AlbumPalette


class SpectrumVisualizer:
    """Renders dynamic frequency spectrum bars with peak decay and waveform accent."""

    def __init__(self, num_bars: int = 24, max_height: int = 3):
        self.num_bars = num_bars
        self.max_height = max_height
        self._peaks: List[float] = [0.0] * num_bars
        self._current_levels: List[float] = [0.0] * num_bars
        self._waveform_history: List[float] = [0.0] * num_bars
        self._decay_rate = 0.26
        self._smooth_factor = 0.55

    def update_size(self, num_bars: int, max_height: int):
        if num_bars != self.num_bars or max_height != self.max_height:
            self.num_bars = max(4, num_bars)
            self.max_height = max(1, max_height)
            self._peaks = [0.0] * self.num_bars
            self._current_levels = [0.0] * self.num_bars
            self._waveform_history = [0.0] * self.num_bars

    def update_frame(self, raw_bars: List[int], is_playing: bool = True):
        """Update smoothed bar amplitudes and decaying peak markers."""
        if not raw_bars:
            raw_bars = [0] * self.num_bars

        # Resample raw_bars if length differs
        if len(raw_bars) != self.num_bars:
            step = len(raw_bars) / float(self.num_bars)
            resampled = []
            for i in range(self.num_bars):
                src_idx = min(len(raw_bars) - 1, int(i * step))
                resampled.append(raw_bars[src_idx])
            raw_bars = resampled

        for i in range(self.num_bars):
            target = (raw_bars[i] / 255.0) * self.max_height if is_playing else 0.0

            if target > self._current_levels[i]:
                # Responsive attack
                self._current_levels[i] = self._current_levels[i] * 0.25 + target * 0.75
            else:
                self._current_levels[i] = max(
                    0.0,
                    self._current_levels[i] * self._smooth_factor + target * (1.0 - self._smooth_factor),
                )

            if self._current_levels[i] >= self._peaks[i]:
                self._peaks[i] = self._current_levels[i]
            else:
                self._peaks[i] = max(0.0, self._peaks[i] - self._decay_rate)

            self._waveform_history[i] = (self._waveform_history[i] * 0.4) + (self._current_levels[i] * 0.6)

    def render_spectrum_lines(self, palette: Optional[AlbumPalette] = None) -> List[str]:
        """
        Renders the spectrum grid adaptively colored by the album palette.
        Returns list of strings from top to bottom row.
        """
        lines: List[str] = []
        n_blocks = len(SPECTRUM_BLOCKS) - 1

        pal = palette or AlbumPalette.default_theme()
        col_bass = pal.dominant_ansi
        col_mid = pal.secondary_ansi
        col_treble = pal.highlight_ansi
        col_peak = "\033[38;2;255;255;255m"

        bass_cutoff = int(self.num_bars * 0.32)
        mid_cutoff = int(self.num_bars * 0.72)

        for row in range(self.max_height - 1, -1, -1):
            row_chunks: List[str] = []
            row_floor = float(row)
            row_ceil = float(row + 1)

            for col in range(self.num_bars):
                lvl = self._current_levels[col]
                peak = self._peaks[col]

                if col < bass_cutoff:
                    color = col_bass
                elif col < mid_cutoff:
                    color = col_mid
                else:
                    color = col_treble

                is_last_col = (col == self.num_bars - 1)
                spacer = "" if is_last_col else " "

                # Peak marker
                if row_floor <= peak < row_ceil and peak > 0.3 and peak > (lvl + 0.4):
                    row_chunks.append(f"{col_peak}.{THEME.reset}{spacer}")
                    continue

                if lvl >= row_ceil:
                    char = SPECTRUM_BLOCKS[-1]
                    row_chunks.append(f"{color}{char}{THEME.reset}{spacer}")
                elif lvl > row_floor:
                    frac = (lvl - row_floor) / (row_ceil - row_floor)
                    b_idx = max(1, min(n_blocks, int(frac * n_blocks)))
                    char = SPECTRUM_BLOCKS[b_idx]
                    row_chunks.append(f"{color}{char}{THEME.reset}{spacer}")
                else:
                    row_chunks.append(f" {spacer}")

            # Keep exact fixed visual width across all rows to prevent horizontal center jitter
            lines.append("".join(row_chunks))

        return lines

    def render_waveform_line(self, palette: Optional[AlbumPalette] = None) -> str:
        """Renders subtle real-time waveform sparkline detail underneath the spectrum."""
        symbols = WAVEFORM_SYMBOLS
        n_sym = len(symbols)
        chunks = []

        pal = palette or AlbumPalette.default_theme()
        col_bass = pal.dominant_ansi
        col_mid = pal.secondary_ansi
        col_treble = pal.highlight_ansi

        bass_cutoff = int(self.num_bars * 0.32)
        mid_cutoff = int(self.num_bars * 0.72)

        for i, val in enumerate(self._waveform_history):
            if i < bass_cutoff:
                color = col_bass
            elif i < mid_cutoff:
                color = col_mid
            else:
                color = col_treble

            norm = min(1.0, val / float(self.max_height)) if self.max_height > 0 else 0.0
            idx = int(norm * (n_sym - 1))
            sym = symbols[idx]
            is_last_col = (i == len(self._waveform_history) - 1)
            spacer = "" if is_last_col else " "
            chunks.append(f"{color}{sym}{THEME.reset}{spacer}")

        return "".join(chunks)
