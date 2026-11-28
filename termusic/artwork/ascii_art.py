"""
High-detail ASCII album artwork conversion engine with TrueColor rendering and aspect correction.
"""

from __future__ import annotations
import hashlib
from typing import Dict, List, Optional, Tuple
from PIL import Image, ImageEnhance, ImageFilter

from termusic.config import ARTWORK_RAMP, TERMINAL_CELL_ASPECT, THEME
from termusic.artwork.palette import AlbumPalette


def rgb_to_256(r: int, g: int, b: int) -> int:
    """Fallback 256-color cube index."""
    if r == g == b:
        if r < 8:
            return 16
        if r > 248:
            return 231
        return int(((r - 8) / 247) * 24) + 232
    return 16 + (36 * int(r / 51)) + (6 * int(g / 51)) + int(b / 51)


class ASCIIArtworkConverter:
    """Converts album cover images into high-detail colored ASCII art tailored for full-terminal displays."""

    def __init__(self, ramp: str = ARTWORK_RAMP, cell_aspect: float = TERMINAL_CELL_ASPECT):
        self.ramp = ramp
        self.cell_aspect = cell_aspect
        self._memory_cache: Dict[Tuple[str, int, int, bool], List[str]] = {}

    def calc_target_dimensions(self, img_w: int, img_h: int, max_w: int, max_h: int) -> Tuple[int, int]:
        """
        Calculate maximum possible ASCII canvas dimensions that fit within (max_w, max_h)
        while strictly preserving the artwork's native aspect ratio.
        """
        if max_w <= 0 or max_h <= 0:
            return 2, 2

        img_aspect = (img_w / img_h) if img_h > 0 else 1.0

        # Try maximizing height first
        target_h = max_h
        target_w = int(max_h * img_aspect / self.cell_aspect)

        # If width exceeds available space, constrain by width
        if target_w > max_w:
            target_w = max_w
            target_h = int(max_w * self.cell_aspect / img_aspect)

        target_w = max(4, min(target_w, max_w))
        target_h = max(2, min(target_h, max_h))
        return target_w, target_h

    def convert_image(
        self,
        img: Image.Image,
        max_w: int,
        max_h: int,
        cache_key: Optional[str] = None,
        use_truecolor: bool = True,
    ) -> List[str]:
        """
        Convert a PIL Image into a list of ANSI-colored ASCII lines.
        Scales to occupy maximum available terminal canvas space.
        """
        target_w, target_h = self.calc_target_dimensions(img.width, img.height, max_w, max_h)

        if cache_key:
            mem_key = (cache_key, target_w, target_h, use_truecolor)
            if mem_key in self._memory_cache:
                return self._memory_cache[mem_key]

        rgb_img = img.convert("RGB")

        # 1. Subtle sharpening to retain fine cover art edges
        try:
            rgb_img = ImageEnhance.Sharpness(rgb_img).enhance(1.35)
        except Exception:
            pass

        # 2. Contrast & subtle saturation enhancement
        try:
            rgb_img = ImageEnhance.Contrast(rgb_img).enhance(1.16)
        except Exception:
            pass

        # 3. Lanczos downscaling for anti-aliased clarity
        resized = rgb_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
        pixels = resized.load()

        ramp = self.ramp
        ramp_len = len(ramp)
        lines: List[str] = []

        for y in range(target_h):
            row_chunks: List[str] = []
            prev_color_code: Optional[str] = None

            for x in range(target_w):
                r, g, b = pixels[x, y]
                # Perceptual Rec.709 luminance
                lum = int(0.2126 * r + 0.7152 * g + 0.0722 * b)
                char_idx = min(ramp_len - 1, int(lum / 256.0 * ramp_len))
                char = ramp[char_idx]

                if use_truecolor:
                    color_code = f"\033[38;2;{r};{g};{b}m"
                else:
                    color_256 = rgb_to_256(r, g, b)
                    color_code = f"\033[38;5;{color_256}m"

                # Avoid redundant ANSI codes for same-colored runs
                if color_code != prev_color_code:
                    row_chunks.append(color_code)
                    prev_color_code = color_code

                row_chunks.append(char)

            row_chunks.append("\033[0m")
            lines.append("".join(row_chunks))

        if cache_key:
            mem_key = (cache_key, target_w, target_h, use_truecolor)
            if len(self._memory_cache) > 40:
                self._memory_cache.clear()
            self._memory_cache[mem_key] = lines

        return lines

    def create_fallback_artwork(
        self,
        width: int,
        height: int,
        palette: Optional[AlbumPalette] = None,
        phase: float = 0.0,
    ) -> List[str]:
        """
        Generates a responsive geometric retro-futuristic vinyl record emblem
        with dynamic light reflections when cover artwork is loading or unavailable.
        """
        import math
        w = max(4, width)
        h = max(2, height)
        pal = palette or AlbumPalette.default_theme()

        lines = []
        for y in range(h):
            row = []
            for x in range(w):
                nx = (x / (w - 1) if w > 1 else 0) * 2.0 - 1.0
                ny = (y / (h - 1) if h > 1 else 0) * 2.0 - 1.0
                dist = (nx**2 + ny**2) ** 0.5
                angle = (math.atan2(ny, nx) + phase) % math.pi

                # Dynamic glistening light sheen reflection
                is_sheen = 0.20 <= dist <= 0.88 and abs(angle - math.pi / 2) < 0.24

                if 0.86 <= dist <= 1.02:
                    # Outer vinyl rim
                    char = "█" if is_sheen else "#"
                    row.append(f"{pal.highlight_ansi if is_sheen else pal.dominant_ansi}{char}{THEME.reset}")
                elif 0.45 <= dist < 0.86:
                    # Sound grooves
                    if is_sheen:
                        row.append(f"{pal.highlight_ansi}*{THEME.reset}")
                    elif int(dist * 14) % 2 == 0:
                        row.append(f"{pal.secondary_ansi}:{THEME.reset}")
                    else:
                        row.append(f"{pal.muted_ansi}.{THEME.reset}")
                elif 0.16 <= dist < 0.45:
                    # Center label area
                    char = "*" if is_sheen else "~"
                    row.append(f"{pal.highlight_ansi if is_sheen else pal.dominant_ansi}{char}{THEME.reset}")
                elif dist < 0.16:
                    # Center spindle hole
                    row.append(f"{THEME.fg_primary}@{THEME.reset}")
                else:
                    # Clean canvas space outside the circular vinyl record
                    row.append(" ")
            lines.append("".join(row))

        return lines
