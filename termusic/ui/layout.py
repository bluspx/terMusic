"""
Full-terminal responsive layout engine maximizing ASCII artwork canvas.
"""

from __future__ import annotations
from dataclasses import dataclass


@dataclass
class LayoutPlan:
    term_w: int
    term_h: int

    # Full terminal box bounds
    box_w: int
    box_h: int

    # Artwork canvas geometry
    avail_art_w: int
    avail_art_h: int
    art_w: int
    art_h: int
    art_pad_top: int
    art_pad_bottom: int
    art_pad_left: int
    show_artwork: bool

    # Bottom panel controls & visualizer geometry
    bottom_panel_h: int
    cava_enabled: bool
    lyrics_enabled: bool
    show_lyrics: bool
    lyrics_h: int
    info_enabled: bool
    show_info: bool
    info_h: int
    spectrum_bars: int
    spectrum_h: int
    show_spectrum: bool
    show_waveform: bool
    progress_bar_w: int
    show_controls: bool
    show_album: bool
    compact_mode: bool


class ResponsiveLayoutEngine:
    """Calculates responsive component geometries taking full advantage of the terminal canvas."""

    @staticmethod
    def calculate_layout(
        term_w: int,
        term_h: int,
        cava_enabled: bool = True,
        lyrics_enabled: bool = True,
        info_enabled: bool = False,
    ) -> LayoutPlan:
        w = max(36, term_w)
        h = max(10, term_h)

        box_w = w
        box_h = h
        inner_w = box_w - 4  # 2 chars padding on each side inside borders

        # Determine bottom panel height
        compact_mode = h < 14 or w < 55

        if compact_mode:
            # Ultra-compact bottom panel
            show_spectrum = cava_enabled and h >= 12
            spectrum_h = 2 if show_spectrum else 0
            show_waveform = False
            show_album = False
            show_controls = h >= 11
            show_lyrics = lyrics_enabled and h >= 14
            lyrics_h = 1 if show_lyrics else 0
            show_info = info_enabled and h >= 14
            info_h = 4 if show_info else 0
            bottom_panel_h = 4 + (spectrum_h if show_spectrum else 0) + (1 if show_controls else 0) + lyrics_h + info_h
        else:
            # Standard & large full-terminal layout
            show_spectrum = cava_enabled
            spectrum_h = 3 if (cava_enabled and h >= 22) else (2 if cava_enabled else 0)
            show_waveform = cava_enabled and h >= 28
            show_album = h >= 16
            show_controls = h >= 13
            show_lyrics = lyrics_enabled and h >= 16
            lyrics_h = 2 if (show_lyrics and h >= 22) else (1 if show_lyrics else 0)
            show_info = info_enabled and h >= 15
            info_h = 5 if (show_info and h >= 22) else (4 if show_info else 0)
            bottom_panel_h = (
                4
                + (1 if show_album else 0)
                + (spectrum_h if show_spectrum else 0)
                + (1 if show_waveform else 0)
                + (1 if show_controls else 0)
                + lyrics_h
                + info_h
            )

        # Upper canvas available for large ASCII artwork
        # Top border = 1 line
        avail_art_h = max(2, h - bottom_panel_h - 1)
        avail_art_w = max(4, inner_w)

        # Square aspect ratio image on ~2:1 terminal cells
        cell_aspect = 0.50
        # Target dimensions calculation maximizing canvas
        target_h = avail_art_h
        target_w = int(avail_art_h / cell_aspect)  # default 1:1 image aspect

        if target_w > avail_art_w:
            target_w = avail_art_w
            target_h = int(avail_art_w * cell_aspect)

        art_w = max(4, min(target_w, avail_art_w))
        art_h = max(2, min(target_h, avail_art_h))

        art_pad_top = max(0, (avail_art_h - art_h) // 2)
        art_pad_bottom = max(0, avail_art_h - art_h - art_pad_top)
        art_pad_left = max(0, (inner_w - art_w) // 2)

        # Spectrum bar width in bottom panel
        spectrum_bars = max(8, min(48, (inner_w // 2) - 2))
        progress_bar_w = max(10, min(64, inner_w - 6))

        return LayoutPlan(
            term_w=w,
            term_h=h,
            box_w=box_w,
            box_h=box_h,
            avail_art_w=avail_art_w,
            avail_art_h=avail_art_h,
            art_w=art_w,
            art_h=art_h,
            art_pad_top=art_pad_top,
            art_pad_bottom=art_pad_bottom,
            art_pad_left=art_pad_left,
            show_artwork=True,
            bottom_panel_h=bottom_panel_h,
            cava_enabled=cava_enabled,
            lyrics_enabled=lyrics_enabled,
            show_lyrics=show_lyrics,
            lyrics_h=lyrics_h,
            info_enabled=info_enabled,
            show_info=show_info,
            info_h=info_h,
            spectrum_bars=spectrum_bars,
            spectrum_h=spectrum_h,
            show_spectrum=show_spectrum,
            show_waveform=show_waveform,
            progress_bar_w=progress_bar_w,
            show_controls=show_controls,
            show_album=show_album,
            compact_mode=compact_mode,
        )
