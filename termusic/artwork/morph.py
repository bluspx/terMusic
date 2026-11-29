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
RGB_RE = re.compile(r"\x1b\[38;2;(\d+);(\d+);(\d+)m")
MORPH_GLYPHS = ["+", "*", "/", "\\", "~", "#", "%", "░", "▒", "·", ":"]


def parse_rgb(color_code: str) -> Optional[Tuple[int, int, int]]:
    """Extract RGB tuple from TrueColor ANSI escape sequence."""
    m = RGB_RE.search(color_code)
    if m:
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def lerp_color(c1: str, c2: str, t: float) -> str:
    """Smoothly interpolate between two TrueColor ANSI strings."""
    rgb1 = parse_rgb(c1)
    rgb2 = parse_rgb(c2)
    if rgb1 and rgb2:
        r = int(rgb1[0] + (rgb2[0] - rgb1[0]) * t)
        g = int(rgb1[1] + (rgb2[1] - rgb1[1]) * t)
        b = int(rgb1[2] + (rgb2[2] - rgb1[2]) * t)
        return f"\033[38;2;{max(0, min(255, r))};{max(0, min(255, g))};{max(0, min(255, b))}m"
    return c2 if t >= 0.5 else c1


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


def generate_top_fall_preview_frames(
    from_lines: List[str],
    width: int,
    height: int,
    to_palette: AlbumPalette,
    target_count: int = 8,
) -> List[List[str]]:
    """Preliminary shower of particles with new palette falling from top while awaiting image."""
    from_grid = parse_ansi_lines(from_lines, width, height)
    rng = random.Random(42)
    frames: List[List[str]] = []

    cols = [x for x in range(width) if x % 3 == 0]

    for f in range(target_count):
        grid = [list(row) for row in from_grid]
        p = f / float(max(1, target_count))
        for x in cols:
            start_y = -1 - (x % 3)
            cur_y = int(round(start_y + p * (height // 2 + 2)))
            if 0 <= cur_y < height:
                glyph = rng.choice(MORPH_GLYPHS)
                grid[cur_y][x] = (glyph, to_palette.highlight_ansi)
        frames.append(unparse_grid(grid))
    return frames


def generate_transform_frames(
    from_lines: List[str],
    to_lines: List[str],
    width: int,
    height: int,
    from_palette: AlbumPalette,
    to_palette: AlbumPalette,
    total_frames: int = 24,
) -> List[List[str]]:
    """
    3-Stage Particle Transformation:
    Stage 1: New characters fall from top into the canvas with dynamic gravity.
    Stage 2: Reused characters and colors rearrange across the canvas to their new locations.
    Stage 3: Not required characters fall downwards off the bottom of the canvas.
    """
    from_grid = parse_ansi_lines(from_lines, width, height)
    to_grid = parse_ansi_lines(to_lines, width, height)

    from_cells = [
        (x, y, from_grid[y][x][0], from_grid[y][x][1])
        for y in range(height)
        for x in range(width)
        if from_grid[y][x][0] != " "
    ]
    to_cells = [
        (x, y, to_grid[y][x][0], to_grid[y][x][1])
        for y in range(height)
        for x in range(width)
        if to_grid[y][x][0] != " "
    ]

    if not from_cells and not to_cells:
        return [to_lines] * total_frames

    n_from = len(from_cells)
    n_to = len(to_cells)
    k = min(n_from, n_to)

    if k == 0:
        num_reused = 0
    elif k <= 3:
        num_reused = k
    else:
        num_reused = max(1, int(0.50 * k))

    # Interleaved distribution so particles are distributed across the canvas
    reused_from = [from_cells[i] for i in range(0, n_from, 2)][:num_reused]
    discard_from = [c for c in from_cells if c not in reused_from]

    reused_to = [to_cells[i] for i in range(0, n_to, 2)][:num_reused]
    new_to = [c for c in to_cells if c not in reused_to]

    # Spatial pairing
    reused_from.sort(key=lambda c: (c[1], c[0]))
    reused_to.sort(key=lambda c: (c[1], c[0]))
    pairs = list(zip(reused_from, reused_to))

    f1 = total_frames // 3
    f2 = 2 * (total_frames // 3)
    f3 = total_frames

    frames: List[List[str]] = []

    for f in range(total_frames):
        grid = [[(" ", THEME.reset) for _ in range(width)] for _ in range(height)]

        if f < f1:
            # Stage 1: New characters fall from top
            p1 = f / float(max(1, f1))
            # 1.1 Render discard_from in place
            for x, y, ch, col in discard_from:
                grid[y][x] = (ch, col)
            # 1.2 Render reused in place
            for (fx, fy, fch, fcol), _ in pairs:
                grid[fy][fx] = (fch, fcol)
            # 1.3 Render new_to falling from top
            for tx, ty, tch, tcol in new_to:
                start_y = -1 - ((tx * 7 + ty * 13) % max(1, height // 2))
                stagger = ((tx * 3 + ty * 5) % 10) / 25.0
                effective_p = max(0.0, min(1.0, (p1 - stagger) / max(0.01, 1.0 - stagger)))
                cur_y = int(round(start_y + (ty - start_y) * (effective_p ** 1.6)))
                if 0 <= cur_y < height:
                    if cur_y < ty:
                        grid[cur_y][tx] = (tch, to_palette.highlight_ansi)
                    else:
                        grid[cur_y][tx] = (tch, tcol)

        elif f < f2:
            # Stage 2: Rearrange characters & colors
            p2 = (f - f1) / float(max(1, f2 - f1))
            ease_p = 3.0 * (p2 ** 2) - 2.0 * (p2 ** 3)
            # 2.1 Discard particles still at rest
            for x, y, ch, col in discard_from:
                grid[y][x] = (ch, col)
            # 2.2 New particles settled at destination
            for tx, ty, tch, tcol in new_to:
                grid[ty][tx] = (tch, tcol)
            # 2.3 Reused particles migrating and shifting color
            for (fx, fy, fch, fcol), (tx, ty, tch, tcol) in pairs:
                cur_x = int(round(fx + (tx - fx) * ease_p))
                cur_y = int(round(fy + (ty - fy) * ease_p))
                cur_col = lerp_color(fcol, tcol, ease_p)
                cur_ch = tch if p2 >= 0.70 else fch
                if 0 <= cur_y < height and 0 <= cur_x < width:
                    grid[cur_y][cur_x] = (cur_ch, cur_col)

        else:
            # Stage 3: Not required characters fall down
            p3 = (f - f2) / float(max(1, f3 - f2))
            # 3.1 All target particles locked in final positions
            for tx, ty, tch, tcol in new_to:
                grid[ty][tx] = (tch, tcol)
            for _, (tx, ty, tch, tcol) in pairs:
                grid[ty][tx] = (tch, tcol)
            # 3.2 Discard particles falling down off bottom
            for x, y, ch, col in discard_from:
                stagger = ((x * 5 + y * 7) % 10) / 25.0
                effective_p = max(0.0, min(1.0, (p3 - stagger) / max(0.01, 1.0 - stagger)))
                cur_y = int(round(y + (effective_p ** 1.8) * (height - y + 6)))
                if 0 <= cur_y < height:
                    if grid[cur_y][x][0] == " ":
                        dim_col = lerp_color(col, THEME.fg_dim, min(1.0, effective_p * 1.4))
                        grid[cur_y][x] = (ch, dim_col)

        frames.append(unparse_grid(grid))

    frames.append(to_lines)
    return frames


class ParticleMorphTransition:
    """Manages the 3-stage particle transformation: fall from top, rearrange, fall down."""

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
        self._from_lines: Optional[List[str]] = None
        self._from_palette: Optional[AlbumPalette] = None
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
        self._from_lines = list(from_lines)
        self._from_palette = from_palette
        self._to_palette = to_palette
        self._target_lines = None

        self._frames = generate_top_fall_preview_frames(
            from_lines, width, height, to_palette, target_count=self.decon_count
        )
        self._current_frame_idx = 0
        self._last_tick_time = time.time()
        self.state = "COLLAPSING"

    def supply_target_artwork(self, to_lines: List[str], to_palette: AlbumPalette):
        """Called when the new artwork image arrives. Prepares the outward expansion phase."""
        if self.state == "EXPANDING" and self._target_lines == to_lines:
            return

        self._to_palette = to_palette
        self._target_lines = list(to_lines)

        self._frames = generate_transform_frames(
            self._from_lines or [],
            to_lines,
            self._width,
            self._height,
            self._from_palette or AlbumPalette.default_theme(),
            to_palette,
            total_frames=24,
        )
        self._current_frame_idx = 0
        self._last_tick_time = time.time()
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

