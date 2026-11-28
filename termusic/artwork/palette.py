"""
Dynamic album-derived color palette extraction and smooth transitions.
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from typing import List, Optional, Tuple
from PIL import Image

RGBColor = Tuple[int, int, int]


def rgb_to_ansi(rgb: RGBColor) -> str:
    r, g, b = max(0, min(255, int(rgb[0]))), max(0, min(255, int(rgb[1]))), max(0, min(255, int(rgb[2])))
    return f"\033[38;2;{r};{g};{b}m"


def rgb_to_bg_ansi(rgb: RGBColor) -> str:
    r, g, b = max(0, min(255, int(rgb[0]))), max(0, min(255, int(rgb[1]))), max(0, min(255, int(rgb[2])))
    return f"\033[48;2;{r};{g};{b}m"


def luminance(rgb: RGBColor) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def clamp_rgb(rgb: RGBColor) -> RGBColor:
    return (
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def adjust_lightness(rgb: RGBColor, target_lum: float) -> RGBColor:
    """Scale RGB to reach target luminance while preserving hue."""
    cur_lum = luminance(rgb)
    if cur_lum <= 1:
        return (int(target_lum), int(target_lum), int(target_lum))
    factor = target_lum / cur_lum
    return clamp_rgb((rgb[0] * factor, rgb[1] * factor, rgb[2] * factor))


def lerp_rgb(c1: RGBColor, c2: RGBColor, t: float) -> RGBColor:
    t = max(0.0, min(1.0, t))
    return clamp_rgb((
        c1[0] + (c2[0] - c1[0]) * t,
        c1[1] + (c2[1] - c1[1]) * t,
        c1[2] + (c2[2] - c1[2]) * t,
    ))


@dataclass
class AlbumPalette:
    dominant: RGBColor
    secondary: RGBColor
    highlight: RGBColor
    muted: RGBColor

    # Default typography colors
    fg_primary: RGBColor = (240, 242, 245)
    fg_secondary: RGBColor = (160, 166, 178)
    fg_dim: RGBColor = (90, 96, 110)

    @property
    def dominant_ansi(self) -> str:
        return rgb_to_ansi(self.dominant)

    @property
    def secondary_ansi(self) -> str:
        return rgb_to_ansi(self.secondary)

    @property
    def highlight_ansi(self) -> str:
        return rgb_to_ansi(self.highlight)

    @property
    def muted_ansi(self) -> str:
        return rgb_to_ansi(self.muted)

    @property
    def primary_ansi(self) -> str:
        return rgb_to_ansi(self.fg_primary)

    @property
    def secondary_text_ansi(self) -> str:
        return rgb_to_ansi(self.fg_secondary)

    @property
    def dim_ansi(self) -> str:
        return rgb_to_ansi(self.fg_dim)

    def lerp(self, target: AlbumPalette, t: float) -> AlbumPalette:
        """Blend smoothly between current and target palette."""
        return AlbumPalette(
            dominant=lerp_rgb(self.dominant, target.dominant, t),
            secondary=lerp_rgb(self.secondary, target.secondary, t),
            highlight=lerp_rgb(self.highlight, target.highlight, t),
            muted=lerp_rgb(self.muted, target.muted, t),
            fg_primary=lerp_rgb(self.fg_primary, target.fg_primary, t),
            fg_secondary=lerp_rgb(self.fg_secondary, target.fg_secondary, t),
            fg_dim=lerp_rgb(self.fg_dim, target.fg_dim, t),
        )

    @classmethod
    def default_theme(cls) -> AlbumPalette:
        """Fallback retro-futuristic theme (cyan, icy blue, violet, muted slate)."""
        return cls(
            dominant=(0, 229, 255),       # Electric cyan
            secondary=(125, 211, 252),    # Icy blue
            highlight=(192, 132, 252),    # Violet accent
            muted=(45, 55, 72),           # Muted dark slate
        )


class PaletteExtractor:
    """Extracts harmonious terminal-readable palettes from PIL images."""

    @staticmethod
    def extract_from_image(img: Image.Image) -> AlbumPalette:
        try:
            # Downsample to 64x64 for instant analysis
            thumb = img.convert("RGB").resize((64, 64), Image.Resampling.BOX)
            quant = thumb.quantize(colors=16, method=Image.Quantize.FASTOCTREE)
            raw_palette = quant.getpalette()[:48]
            counts = quant.histogram()[:16]

            candidates = []
            for i in range(16):
                r = raw_palette[i * 3]
                g = raw_palette[i * 3 + 1]
                b = raw_palette[i * 3 + 2]
                cnt = counts[i]
                if cnt <= 0:
                    continue

                lum = luminance((r, g, b))
                max_c = max(r, g, b)
                min_c = min(r, g, b)
                sat = (max_c - min_c) / max_c if max_c > 0 else 0.0
                candidates.append((cnt, (r, g, b), lum, sat))

            if not candidates:
                return AlbumPalette.default_theme()

            # Filter candidates for dominant and highlight
            # 1. Highlight: highest saturation with decent luminance
            vibrant = sorted(candidates, key=lambda c: c[3] * 1.5 + (c[2] / 255.0), reverse=True)
            raw_highlight = vibrant[0][1] if vibrant else (0, 229, 255)

            # 2. Dominant: frequent non-black/white color
            non_monochrome = [c for c in candidates if c[3] > 0.15 and 25 < c[2] < 235]
            if non_monochrome:
                non_monochrome.sort(key=lambda c: c[0], reverse=True)
                raw_dominant = non_monochrome[0][1]
            else:
                raw_dominant = candidates[0][1]

            # 3. Secondary: different tone from dominant
            diff_candidates = []
            for c in candidates:
                dist = (
                    (c[1][0] - raw_dominant[0]) ** 2
                    + (c[1][1] - raw_dominant[1]) ** 2
                    + (c[1][2] - raw_dominant[2]) ** 2
                ) ** 0.5
                if dist > 35:
                    diff_candidates.append((c[0], c[1]))

            if diff_candidates:
                diff_candidates.sort(key=lambda c: c[0], reverse=True)
                raw_secondary = diff_candidates[0][1]
            else:
                raw_secondary = raw_highlight

            # Ensure proper luminance for dark terminal readability
            # Dominant: clear bright tone (~140-190 lum)
            dom_lum = luminance(raw_dominant)
            if dom_lum < 110:
                dom_color = adjust_lightness(raw_dominant, 140)
            elif dom_lum > 220:
                dom_color = adjust_lightness(raw_dominant, 190)
            else:
                dom_color = raw_dominant

            # Highlight: punchy bright accent (~190-230 lum)
            high_lum = luminance(raw_highlight)
            if high_lum < 160:
                high_color = adjust_lightness(raw_highlight, 205)
            else:
                high_color = raw_highlight

            # Secondary: subtle pastel / icy tone (~130-170 lum)
            sec_lum = luminance(raw_secondary)
            if sec_lum < 100:
                sec_color = adjust_lightness(raw_secondary, 135)
            elif sec_lum > 210:
                sec_color = adjust_lightness(raw_secondary, 170)
            else:
                sec_color = raw_secondary

            # Muted: dark boundary color (~35-55 lum) based on dominant hue
            muted_color = adjust_lightness(raw_dominant, 45)

            return AlbumPalette(
                dominant=dom_color,
                secondary=sec_color,
                highlight=high_color,
                muted=muted_color,
            )

        except Exception:
            return AlbumPalette.default_theme()
