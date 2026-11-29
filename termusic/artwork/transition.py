"""
Track switch transitions: dynamic particle transformation and cyber title decode.
"""

from __future__ import annotations
import time
from typing import List, Optional
from termusic.artwork.palette import AlbumPalette
from termusic.artwork.morph import ParticleMorphTransition
from termusic.config import THEME

DECODE_GLYPHS = "01XYZ/=#*+~░▒▓"


def decode_title(text: str, progress: float) -> str:
    """
    Subtle cyber decode reveal for track titles on track switch.
    Resolves characters left-to-right over ~0.22s.
    """
    if progress >= 1.0 or not text:
        return text

    resolved_count = max(0, min(len(text), int(progress * len(text))))
    result = []
    t_int = int(progress * 100)

    for i, ch in enumerate(text):
        if i < resolved_count:
            result.append(ch)
        elif ch in (" ", "-", "/", ":", "[", "]"):
            result.append(ch)
        else:
            g_idx = (i * 7 + t_int) % len(DECODE_GLYPHS)
            result.append(DECODE_GLYPHS[g_idx])

    return "".join(result)


def apply_scanline_reveal(
    old_lines: List[str],
    new_lines: List[str],
    progress: float,
    width: int,
    height: int,
    palette: AlbumPalette,
) -> List[str]:
    """
    Phosphor laser scanline beam reveal animation.
    Sweeps a glowing beam down over ~0.35s to smoothly reveal the new artwork.
    """
    progress = max(0.0, min(1.0, progress))
    split_row = int(progress * height)
    out_lines: List[str] = []

    beam_char = "━"
    beam_line = f"{palette.highlight_ansi}{beam_char * width}{THEME.reset}"

    for y in range(height):
        if y < split_row:
            # Revealed new artwork line
            if y < len(new_lines):
                out_lines.append(new_lines[y])
            else:
                out_lines.append(" " * width)
        elif y == split_row:
            # Active laser phosphor beam
            out_lines.append(beam_line)
        else:
            # Outgoing artwork line
            if y < len(old_lines):
                out_lines.append(old_lines[y])
            else:
                out_lines.append(" " * width)

    return out_lines


class TrackTransitionManager:
    """Manages the visual lifecycle of track transitions using the particle morph engine."""

    def __init__(self, fps: int = 30, title_duration: float = 0.22, reveal_duration: float = 0.35):
        self.fps = fps
        self.title_duration = title_duration
        self.reveal_duration = reveal_duration
        self.morph = ParticleMorphTransition(fps=fps)

        self.current_track_id: Optional[str] = None
        self.switch_time: float = 0.0
        self.reveal_start_time: Optional[float] = None
        self.is_art_final: bool = False
        self.prev_artwork: List[str] = []
        self._target_supplied: bool = False

    def on_track_changed(
        self,
        new_track_id: str,
        current_artwork: Optional[List[str]] = None,
        width: int = 0,
        height: int = 0,
        from_palette: Optional[AlbumPalette] = None,
        to_palette: Optional[AlbumPalette] = None,
    ):
        """Called immediately when MPRIS reports a new track. Triggers AsciiMorph deconstruction."""
        if new_track_id != self.current_track_id:
            self.current_track_id = new_track_id
            self.switch_time = time.time()
            self.reveal_start_time = None
            self.is_art_final = False
            self._target_supplied = False
            self.prev_artwork = list(current_artwork or [])

            lines = current_artwork or []
            w = width if width > 0 else (max(len(line) for line in lines) if lines else 0)
            h = height if height > 0 else len(lines)
            from_pal = from_palette or AlbumPalette.default_theme()
            to_pal = to_palette or AlbumPalette.default_theme()

            if w > 0 and h > 0:
                if not lines:
                    lines = [" " * w] * h
                self.morph.start_morph(
                    from_lines=lines,
                    width=w,
                    height=h,
                    from_palette=from_pal,
                    to_palette=to_pal,
                )
            else:
                self.morph.stop()

    def on_image_loaded(
        self,
        to_lines: Optional[List[str]] = None,
        to_palette: Optional[AlbumPalette] = None,
    ):
        """Called when the new artwork image arrives. Triggers AsciiMorph expansion."""
        if self.reveal_start_time is None:
            self.reveal_start_time = time.time()

        if to_lines and not self._target_supplied:
            self._target_supplied = True
            pal = to_palette or AlbumPalette.default_theme()
            self.morph.supply_target_artwork(to_lines, pal)

    def is_morphing(self) -> bool:
        return self.morph.is_active()

    def is_revealing(self) -> bool:
        if self.morph.is_active():
            return True
        if self.reveal_start_time is None:
            return False
        return (time.time() - self.reveal_start_time) < self.reveal_duration

    def get_reveal_progress(self) -> float:
        if self.reveal_start_time is None:
            return 0.0
        elapsed = time.time() - self.reveal_start_time
        return max(0.0, min(1.0, elapsed / self.reveal_duration))

    def get_morph_frame(self, phase: float = 0.0) -> Optional[List[str]]:
        return self.morph.get_current_frame(phase)

    def get_title_progress(self) -> float:
        elapsed = time.time() - self.switch_time
        return max(0.0, min(1.0, elapsed / self.title_duration))

    def mark_complete(self):
        self.is_art_final = True
        self.reveal_start_time = None
        self.morph.stop()
