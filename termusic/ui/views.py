"""
Full-terminal ASCII view rendering templates with adaptive album-derived color theming.
"""

from __future__ import annotations
from typing import List, Optional

from termusic.config import THEME
from termusic.mpris.player import PlayerState
from termusic.artwork.palette import AlbumPalette
from termusic.ui.colors import (
    pad_center,
    pad_right,
    strip_ansi,
    truncate,
    visible_len,
    format_time,
)
from termusic.ui.layout import LayoutPlan
from termusic.ui.spectrum import SpectrumVisualizer


def render_progress_bar(
    current_sec: float,
    total_sec: float,
    bar_w: int,
    palette: AlbumPalette,
) -> str:
    """Render a clean minimal progress bar: 02:14  [=================-----------]  04:03"""
    c_time = format_time(current_sec)
    t_time = format_time(total_sec)

    inner_w = max(4, bar_w - len(c_time) - len(t_time) - 6)
    ratio = max(0.0, min(1.0, current_sec / total_sec)) if total_sec > 0 else 0.0

    filled_chars = int(ratio * inner_w)
    empty_chars = inner_w - filled_chars

    fill_color = palette.dominant_ansi
    empty_color = palette.muted_ansi
    bracket_color = palette.muted_ansi

    bar = f"{fill_color}{'=' * filled_chars}{empty_color}{'-' * empty_chars}{THEME.reset}"
    return (
        f"{palette.secondary_text_ansi}{c_time}{THEME.reset}  "
        f"{bracket_color}[{bar}{bracket_color}]{THEME.reset}  "
        f"{palette.secondary_text_ansi}{t_time}{THEME.reset}"
    )


def render_player_view(
    player: PlayerState,
    spectrum: SpectrumVisualizer,
    artwork_lines: List[str],
    layout: LayoutPlan,
    palette: Optional[AlbumPalette] = None,
    diagnostic_msg: Optional[str] = None,
    display_title: Optional[str] = None,
) -> List[str]:
    """
    Render full-terminal music player interface where the ASCII album art dominates the screen.
    """
    pal = palette or AlbumPalette.default_theme()
    w = layout.box_w
    h = layout.term_h
    inner_w = w - 4
    lines: List[str] = []

    border_color = pal.muted_ansi
    b_h = f"{border_color}+{'-' * (w - 2)}+{THEME.reset}"
    b_sep = f"{border_color}|{'-' * (w - 2)}|{THEME.reset}"
    b_side = f"{border_color}|{THEME.reset}"

    def wrap_row(content: str) -> str:
        if visible_len(content) > inner_w:
            content = truncate(content, inner_w)
        vlen = visible_len(content)
        pad = " " * max(0, inner_w - vlen)
        return f"{b_side} {content}{pad} {b_side}"

    # 1. Top border
    lines.append(b_h)

    # 2. Upper Canvas: Large ASCII Album Artwork
    # Top padding rows
    for _ in range(layout.art_pad_top):
        lines.append(wrap_row(""))

    # Artwork rows
    art_left_spaces = " " * layout.art_pad_left
    for row_idx in range(layout.art_h):
        if row_idx < len(artwork_lines):
            art_chunk = artwork_lines[row_idx]
            lines.append(wrap_row(f"{art_left_spaces}{art_chunk}"))
        else:
            lines.append(wrap_row(""))

    # Bottom padding rows
    for _ in range(layout.art_pad_bottom):
        lines.append(wrap_row(""))

    # 3. Separator between artwork canvas and playback info
    lines.append(b_sep)

    # 4. Track Information Section
    meta = player.metadata
    cur_pos = player.estimated_position()
    tot_len = meta.length_sec

    # Title & Source tag line
    source_tag = f"SOURCE: {player.source_name.upper()}"
    raw_title = display_title if display_title is not None else meta.title
    title_text = f"{pal.dominant_ansi}{THEME.bold}{raw_title.upper()}{THEME.reset}"
    title_vlen = visible_len(title_text)
    source_vlen = len(source_tag)

    if inner_w - title_vlen - source_vlen >= 3:
        sp = inner_w - title_vlen - source_vlen
        header_row = f"{title_text}{' ' * sp}{pal.dim_ansi}{source_tag}{THEME.reset}"
    else:
        # Narrow width fallback
        title_avail = max(10, inner_w - source_vlen - 2)
        trunc_title = truncate(title_text, title_avail)
        sp = max(1, inner_w - visible_len(trunc_title) - source_vlen)
        header_row = f"{trunc_title}{' ' * sp}{pal.dim_ansi}{source_tag}{THEME.reset}"

    lines.append(wrap_row(header_row))

    # Artist & Album line
    if layout.show_album and meta.album:
        sub_text = f"{pal.secondary_ansi}{meta.artist}{THEME.reset} {pal.dim_ansi}/ {meta.album}{THEME.reset}"
    else:
        sub_text = f"{pal.secondary_ansi}{meta.artist}{THEME.reset}"
    lines.append(wrap_row(sub_text))

    # Optional CAVA Visualiser Section
    if layout.show_spectrum:
        spec_lines = spectrum.render_spectrum_lines(palette=pal)
        for sl in spec_lines:
            lines.append(wrap_row(pad_center(truncate(sl, inner_w), inner_w)))

        if layout.show_waveform:
            lines.append(wrap_row(pad_center(truncate(spectrum.render_waveform_line(palette=pal), inner_w), inner_w)))

    if diagnostic_msg and layout.cava_enabled:
        lines.append(wrap_row(pad_center(f"{THEME.accent_amber}* {truncate(diagnostic_msg, inner_w)}{THEME.reset}", inner_w)))

    # Playback Progress Bar
    prog = render_progress_bar(cur_pos, tot_len, layout.progress_bar_w, pal)
    lines.append(wrap_row(pad_center(prog, inner_w)))

    # Minimal Keyboard Controls Hints
    if layout.show_controls:
        status_word = "PLAY" if player.is_paused else "PAUSE"
        cava_label = "CAVA [ON]" if layout.cava_enabled else "CAVA"

        ctrl_items = [
            f"{pal.highlight_ansi}[B]{THEME.reset} {pal.dim_ansi}PREV{THEME.reset}",
            f"{pal.highlight_ansi}[SPACE]{THEME.reset} {pal.dim_ansi}{status_word}{THEME.reset}",
            f"{pal.highlight_ansi}[N]{THEME.reset} {pal.dim_ansi}NEXT{THEME.reset}",
            f"{pal.highlight_ansi}[V]{THEME.reset} {pal.secondary_ansi if layout.cava_enabled else pal.dim_ansi}{cava_label}{THEME.reset}",
            f"{pal.highlight_ansi}[Q]{THEME.reset} {pal.dim_ansi}QUIT{THEME.reset}",
        ]
        controls_str = "   ".join(ctrl_items)

        if visible_len(controls_str) > inner_w:
            # Compact controls for narrower terminals
            ctrl_items = [
                f"{pal.highlight_ansi}[B]{pal.dim_ansi}P{THEME.reset}",
                f"{pal.highlight_ansi}[SPC]{pal.dim_ansi}{status_word[:2]}{THEME.reset}",
                f"{pal.highlight_ansi}[N]{pal.dim_ansi}N{THEME.reset}",
                f"{pal.highlight_ansi}[V]{pal.dim_ansi}V{THEME.reset}",
                f"{pal.highlight_ansi}[Q]{pal.dim_ansi}Q{THEME.reset}",
            ]
            controls_str = "  ".join(ctrl_items)

        lines.append(wrap_row(pad_center(controls_str, inner_w)))

    # Bottom border
    lines.append(b_h)

    # Strict vertical constraint: guarantee exact terminal height
    if len(lines) > h:
        lines = lines[:h]
        lines[-1] = b_h
    elif len(lines) < h:
        # Pad with empty rows between separator and title if needed
        deficit = h - len(lines)
        sep_idx = 1 + layout.avail_art_h
        for _ in range(deficit):
            lines.insert(sep_idx, wrap_row(""))
        lines = lines[:h]

    return lines


def render_idle_view(
    layout: LayoutPlan,
    palette: Optional[AlbumPalette] = None,
    diagnostic_msg: Optional[str] = None,
) -> List[str]:
    """Render full-terminal minimal retro-futuristic idle screen."""
    pal = palette or AlbumPalette.default_theme()
    w = layout.box_w
    h = layout.term_h
    inner_w = w - 4
    lines: List[str] = []

    border_color = pal.muted_ansi
    b_h = f"{border_color}+{'-' * (w - 2)}+{THEME.reset}"
    b_side = f"{border_color}|{THEME.reset}"

    def wrap_row(content: str) -> str:
        if visible_len(content) > inner_w:
            content = truncate(content, inner_w)
        vlen = visible_len(content)
        pad = " " * max(0, inner_w - vlen)
        return f"{b_side} {content}{pad} {b_side}"

    lines.append(b_h)

    # Fill canvas with subtle ambient geometric grid / center title
    avail_rows = h - 2
    center_row = avail_rows // 2

    for r in range(avail_rows):
        if r == center_row - 2:
            lines.append(wrap_row(pad_center(f"{pal.dominant_ansi}{THEME.bold}terMusic{THEME.reset}", inner_w)))
        elif r == center_row - 1:
            lines.append(wrap_row(pad_center(f"{pal.dim_ansi}. : :  {pal.secondary_ansi}STANDBY{pal.dim_ansi}  : : .{THEME.reset}", inner_w)))
        elif r == center_row + 1:
            lines.append(
                wrap_row(
                    pad_center(
                        f"{pal.dim_ansi}Awaiting active playback from {pal.dominant_ansi}Spotify{pal.dim_ansi} or {pal.highlight_ansi}YouTube Music{THEME.reset}",
                        inner_w,
                    )
                )
            )
        elif r == center_row + 2 and diagnostic_msg:
            lines.append(wrap_row(pad_center(f"{THEME.accent_amber}* {diagnostic_msg}{THEME.reset}", inner_w)))
        elif r == avail_rows - 1:
            lines.append(wrap_row(pad_center(f"{pal.highlight_ansi}[Q]{THEME.reset} {pal.dim_ansi}QUIT{THEME.reset}", inner_w)))
        else:
            lines.append(wrap_row(""))

    lines.append(b_h)
    return lines[:h]
