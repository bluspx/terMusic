"""
Dynamic particle morph transition engine for TrueColor terminal artwork.
Deconstructs outgoing artwork into shimmering particles and reconstructs into new artwork.
"""

from __future__ import annotations
import math
import random
import re
import time
from typing import List, Optional, Tuple

from termusic.artwork.palette import AlbumPalette
from termusic.config import THEME

ANSI_RE = re.compile(r"(\x1b\[[0-9;]*m)")
MORPH_GLYPHS = ["+", "*", "/", "\\", "~", "#", "%", "░", "▒", "·", ":"]


def parse_ansi_lines(lines: List[str], width: int, height: int) -> List[List[Tuple[str, str]]]:
    """Parse ANSI-styled strings into an exact (height x width) matrix of (char, color_code)."""
    grid: List[List[Tuple[str, str]]] = []
    for y in range(height):
        line = lines[y] if y < len(lines) else ""
        parts = ANSI_RE.split(line)
        row: List[Tuple[str, str]] = []
        cur_color = THEME.reset
        for part in parts:
            if not part:
                continue
            if ANSI_RE.match(part):
                cur_color = part
            else:
                for ch in part:
                    row.append((ch, cur_color))
        while len(row) < width:
            row.append((" ", THEME.reset))
        grid.append(row[:width])
    return grid


def unparse_grid(grid: List[List[Tuple[str, str]]]) -> List[str]:
    """Convert an exact (height x width) matrix of (char, color_code) back into optimized ANSI strings."""
    out: List[str] = []
    for row in grid:
        chunks: List[str] = []
        prev_color: Optional[str] = None
        for ch, color in row:
            if color != prev_color:
                chunks.append(color)
                prev_color = color
            chunks.append(ch)
        chunks.append(THEME.reset)
        out.append("".join(chunks))
    return out


def crush_grid_step(
    grid: List[List[Tuple[str, str]]],
    width: int,
    height: int,
    particle_color: str,
    rng: random.Random,
) -> Optional[List[List[Tuple[str, str]]]]:
    """
    Crushes outer non-space characters inward towards the center point by 1 unit,
    replacing moving boundaries with vibrant morph glyphs.
    """
    center_y = height // 2
    center_x = width // 2
    new_grid = [list(row) for row in grid]
    found = False

    for y in range(height):
        row = grid[y]
        first_idx: Optional[int] = None
        last_idx: Optional[int] = None

        for x in range(width):
            if row[x][0] != " ":
                if first_idx is None:
                    first_idx = x
                last_idx = x

        if first_idx is not None and last_idx is not None:
            found = True
            dy = 1 if y < center_y else (-1 if y > center_y else 0)
            target_y = max(0, min(height - 1, y + dy))

            # Clear outer bounds
            new_grid[y][first_idx] = (" ", THEME.reset)
            new_grid[y][last_idx] = (" ", THEME.reset)

            # Move towards center horizontally
            # Step size adapts to aspect ratio (~2 horizontal units per 1 vertical unit)
            step_x = 2 if width > height * 2 else 1
            nx1 = min(center_x, first_idx + step_x)
            nx2 = max(center_x, last_idx - step_x)

            glyph1 = rng.choice(MORPH_GLYPHS)
            glyph2 = rng.choice(MORPH_GLYPHS)

            new_grid[target_y][nx1] = (glyph1, particle_color)
            new_grid[target_y][nx2] = (glyph2, particle_color)

    return new_grid if found else None


def generate_deconstruction_frames(
    lines: List[str],
    width: int,
    height: int,
    particle_color: str,
    target_count: int = 8,
) -> List[List[str]]:
    """Generate collapse frames from image inward to center."""
    grid = parse_ansi_lines(lines, width, height)
    raw_frames = [unparse_grid(grid)]
    rng = random.Random(42)

    cur = grid
    for _ in range(35):
        nxt = crush_grid_step(cur, width, height, particle_color, rng)
        if nxt is None:
            break
        raw_frames.append(unparse_grid(nxt))
        cur = nxt

    if len(raw_frames) <= 1:
        return [lines] * target_count

    # Evenly resample raw_frames to target_count
    step = (len(raw_frames) - 1) / float(target_count - 1) if target_count > 1 else 1.0
    resampled: List[List[str]] = []
    for i in range(target_count):
        idx = min(len(raw_frames) - 1, int(round(i * step)))
        resampled.append(raw_frames[idx])
    return resampled


def generate_construction_frames(
    lines: List[str],
    width: int,
    height: int,
    particle_color: str,
    target_count: int = 8,
) -> List[List[str]]:
    """Generate expansion frames from center outward to final image (reversed deconstruction)."""
    decon = generate_deconstruction_frames(lines, width, height, particle_color, target_count)
    reversed_frames = list(reversed(decon))
    # Guarantee the final frame is the exact input image lines
    reversed_frames[-1] = lines
    return reversed_frames


class ParticleMorphTransition:
    """Manages the particle collapse, hold, and expansion transition phases."""

    def __init__(self, fps: int = 30):
        self.fps = fps
        self.frame_time = 1.0 / float(fps)
        self.decon_count = 7
        self.recon_count = 7

        self.state: str = "IDLE"  # "IDLE" | "COLLAPSING" | "HOLDING" | "EXPANDING"
        self._frames: List[List[str]] = []
        self._current_frame_idx: int = 0
        self._last_tick_time: float = 0.0

        self._width: int = 0
        self._height: int = 0
        self._to_palette: Optional[AlbumPalette] = None
        self._target_lines: Optional[List[str]] = None

    def start_morph(
        self,
        from_lines: List[str],
        width: int,
        height: int,
        from_palette: AlbumPalette,
        to_palette: AlbumPalette,
    ):
        """Begin morph deconstruction from the outgoing artwork."""
        self._width = width
        self._height = height
        self._to_palette = to_palette
        self._target_lines = None

        particle_color = from_palette.highlight_ansi
        self._frames = generate_deconstruction_frames(
            from_lines, width, height, particle_color, target_count=self.decon_count
        )
        self._current_frame_idx = 0
        self._last_tick_time = time.time()
        self.state = "COLLAPSING"

    def supply_target_artwork(self, to_lines: List[str], to_palette: AlbumPalette):
        """Called when the new artwork image arrives. Prepares the outward expansion phase."""
        if self.state == "EXPANDING" and self._target_lines == to_lines:
            return

        self._to_palette = to_palette
        self._target_lines = to_lines
        particle_color = to_palette.highlight_ansi

        recon_frames = generate_construction_frames(
            to_lines, self._width, self._height, particle_color, target_count=self.recon_count
        )

        if self.state in ("COLLAPSING", "HOLDING"):
            # If still collapsing, append expansion frames to play directly after collapse
            if self.state == "COLLAPSING":
                self._frames.extend(recon_frames)
            else:
                # If was holding, switch immediately to expanding
                self._frames = recon_frames
                self._current_frame_idx = 0
                self.state = "EXPANDING"
        else:
            # If idle or freshly triggered with target already cached
            self._frames = recon_frames
            self._current_frame_idx = 0
            self.state = "EXPANDING"

    def get_current_frame(self, phase: float = 0.0) -> Optional[List[str]]:
        """Advance animation based on clock timing and return current morph frame."""
        if self.state == "IDLE":
            return None

        now = time.time()
        elapsed = now - self._last_tick_time
        frames_to_advance = int(elapsed / self.frame_time)

        if frames_to_advance > 0:
            self._current_frame_idx += frames_to_advance
            self._last_tick_time = now

        if self.state == "COLLAPSING":
            if self._current_frame_idx >= len(self._frames):
                if self._target_lines is not None:
                    # Target already ready and appended!
                    self.state = "IDLE"
                    return self._target_lines
                else:
                    # Still waiting for download: enter HOLDING state
                    self.state = "HOLDING"
                    self._current_frame_idx = 0
            else:
                return self._frames[self._current_frame_idx]

        if self.state == "HOLDING":
            # Generate spinning center vortex while waiting for network download
            return self._render_center_vortex(phase)

        if self.state == "EXPANDING":
            if self._current_frame_idx >= len(self._frames):
                self.state = "IDLE"
                return self._target_lines
            return self._frames[self._current_frame_idx]

        return None

    def _render_center_vortex(self, phase: float) -> List[str]:
        """Renders a compact, shimmering particle vortex in the center during download."""
        w, h = self._width, self._height
        center_y = h // 2
        center_x = w // 2
        pal = self._to_palette or AlbumPalette.default_theme()

        lines: List[str] = []
        for y in range(h):
            row: List[str] = []
            for x in range(w):
                dx = (x - center_x) / 2.0
                dy = float(y - center_y)
                dist = (dx**2 + dy**2) ** 0.5
                angle = (math.atan2(dy, dx) + phase) % math.pi

                if dist < 1.0:
                    row.append(f"{THEME.fg_primary}@{THEME.reset}")
                elif 1.0 <= dist <= 2.2 and abs(angle - math.pi / 2) < 0.35:
                    row.append(f"{pal.highlight_ansi}*{THEME.reset}")
                elif 2.2 < dist <= 3.8:
                    char = MORPH_GLYPHS[int(dist * 3 + phase * 2) % len(MORPH_GLYPHS)]
                    row.append(f"{pal.dominant_ansi}{char}{THEME.reset}")
                else:
                    row.append(" ")
            lines.append("".join(row))
        return lines

    def is_active(self) -> bool:
        return self.state != "IDLE"

    def stop(self):
        self.state = "IDLE"
        self._frames.clear()


# Backward-compatibility alias
AsciiMorphTransition = ParticleMorphTransition

