"""
Full-terminal ASCII view rendering templates with adaptive album-derived color theming.
"""

from __future__ import annotations
from typing import Any, List, Optional, Tuple

from termusic.config import THEME
from termusic.mpris.player import PlayerState
from termusic.artwork.palette import AlbumPalette
from termusic.platform import IS_MACOS, IS_WINDOWS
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


def render_stream_stats_hud(
    player: PlayerState,
    stream: Optional[Any],
    layout: LayoutPlan,
    palette: AlbumPalette,
    diagnostic_msg: Optional[str] = None,
) -> List[str]:
    """
    Renders compact technical audio stream telemetry & diagnostics HUD for the bottom panel.
    Returns exactly layout.info_h rows, designed to sit cleanly in the compressed bottom area.
    """
    pal = palette
    inner_w = layout.box_w - 4
    info_h = layout.info_h if layout.info_h > 0 else 4
    hud_rows: List[str] = []

    meta = player.metadata
    cur_pos = player.estimated_position()
    tot_len = meta.length_sec
    pct = (cur_pos / tot_len * 100.0) if tot_len > 0 else 0.0

    c_head = f"{pal.highlight_ansi}{THEME.bold}"
    c_label = pal.secondary_ansi
    c_val = pal.dominant_ansi
    c_dim = pal.dim_ansi
    c_border = pal.muted_ansi

    sw_dom = f"{pal.dominant_ansi}██{THEME.reset}"
    sw_sec = f"{pal.secondary_ansi}██{THEME.reset}"
    sw_hi = f"{pal.highlight_ansi}██{THEME.reset}"
    sw_mut = f"{pal.muted_ansi}██{THEME.reset}"

    non_cava_os = IS_MACOS or IS_WINDOWS
    stream_serial = str(stream.object_serial) if stream else "UNLINKED"
    stream_node = str(stream.node_id) if stream else "N/A"
    stream_state = stream.state.upper() if stream else (player.status.upper() if non_cava_os else ("SEARCHING" if diagnostic_msg else "STANDBY"))
    stream_app = stream.application_name if stream else player.source_name
    stream_pid = str((stream.pid if stream else None) or player.pid or "N/A")
    default_backend = "Windows SMTC" if IS_WINDOWS else ("macOS Media" if IS_MACOS else "Audio")
    stream_backend = getattr(stream, "backend", "PipeWire") if stream else default_backend

    # Row 1: Header boundary
    h_title = " [ TELEMETRY & PLAYBACK HUD ] " if non_cava_os else " [ TELEMETRY & AUDIO STREAM ] "
    d_avail = max(0, inner_w - len(h_title) - 2)
    l_d = 2
    r_d = max(0, d_avail - l_d)
    hud_rows.append(f"{c_border}+" + "-" * l_d + f"{c_head}{h_title}{THEME.reset}{c_border}" + "-" * r_d + f"+{THEME.reset}")

    # Row 2: Engine, State, Application, PID
    if non_cava_os and stream is None:
        engine_label = "Windows SMTC" if IS_WINDOWS else "macOS MediaSession"
    else:
        engine_label = f"{stream_backend}/CAVA"
    line2 = (
        f"| {c_label}ENGINE:{THEME.reset} {c_val}{engine_label}{THEME.reset} ({pal.highlight_ansi}{stream_state}{THEME.reset})"
        f"  {c_label}TARGET:{THEME.reset} {c_val}{truncate(stream_app, 16)}{THEME.reset} (PID:{stream_pid})"
    )
    vlen2 = visible_len(line2)
    if vlen2 < inner_w - 1:
        line2 += " " * (inner_w - 1 - vlen2) + f"{c_border}|{THEME.reset}"
    else:
        line2 = truncate(line2, inner_w - 1) + f"{c_border}|{THEME.reset}"
    hud_rows.append(line2)

    # Row 3: Stream Serial / Source, Artist & Track info
    track_title_short = truncate(meta.title, max(24, inner_w - 55))
    artist_short = truncate(meta.artist, max(16, (inner_w - 45) // 2))
    if non_cava_os and stream is None:
        stream_col = f"{c_label}SOURCE:{THEME.reset} {c_val}{truncate(player.source_name, 14)}{THEME.reset}"
    else:
        stream_col = f"{c_label}STREAM:{THEME.reset} #{stream_serial} (Node:{stream_node})"
    line3 = (
        f"| {stream_col}"
        f"  {c_label}BY:{THEME.reset} {c_val}{artist_short}{THEME.reset}"
        f"  {c_label}TRACK:{THEME.reset} {c_val}{track_title_short}{THEME.reset} ({pct:.0f}%)"
    )
    vlen3 = visible_len(line3)
    if vlen3 < inner_w - 1:
        line3 += " " * (inner_w - 1 - vlen3) + f"{c_border}|{THEME.reset}"
    else:
        line3 = truncate(line3, inner_w - 1) + f"{c_border}|{THEME.reset}"
    hud_rows.append(line3)

    # Row 4: Palette Swatches & Canvas/FPS
    tail_col = (
        f"{c_label}MODE:{THEME.reset} Artwork"
        if (non_cava_os and stream is None)
        else f"{c_label}CAVA:{THEME.reset} {layout.spectrum_bars}b"
    )
    line4 = (
        f"| {c_label}PALETTE:{THEME.reset} Dom{sw_dom} Hi{sw_hi} Sec{sw_sec} Mut{sw_mut}"
        f"  {c_label}CANVAS:{THEME.reset} {layout.art_w}x{layout.art_h} ({layout.box_w}x{layout.term_h})"
        f"  {tail_col}"
    )
    vlen4 = visible_len(line4)
    if vlen4 < inner_w - 1:
        line4 += " " * (inner_w - 1 - vlen4) + f"{c_border}|{THEME.reset}"
    else:
        line4 = truncate(line4, inner_w - 1) + f"{c_border}|{THEME.reset}"
    hud_rows.append(line4)

    # Row 5 (if info_h >= 5): Closing boundary with dismiss shortcut
    if info_h >= 5:
        close_hint = f" [ PRESS {pal.highlight_ansi}I{c_dim} TO CLOSE HUD ] "
        c_avail = max(0, inner_w - visible_len(close_hint) - 2)
        l_c = 2
        r_c = max(0, c_avail - l_c)
        hud_rows.append(f"{c_border}+" + "-" * l_c + f"{c_dim}{close_hint}{c_border}" + "-" * r_c + f"+{THEME.reset}")

    # Ensure exact line count
    if len(hud_rows) > info_h:
        hud_rows = hud_rows[:info_h]
    elif len(hud_rows) < info_h:
        hud_rows.extend([""] * (info_h - len(hud_rows)))

    return hud_rows


def render_player_view(
    player: PlayerState,
    spectrum: SpectrumVisualizer,
    artwork_lines: List[str],
    layout: LayoutPlan,
    palette: Optional[AlbumPalette] = None,
    diagnostic_msg: Optional[str] = None,
    display_title: Optional[str] = None,
    stream: Optional[Any] = None,
    show_info_hud: bool = False,
    active_lyrics: Optional[Tuple[Optional[str], Optional[str]]] = None,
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

    # 2. Upper Canvas: Large ASCII Album Artwork (ALWAYS visible, scaled/compressed when bottom HUD is active)
    for _ in range(layout.art_pad_top):
        lines.append(wrap_row(""))

    art_left_spaces = " " * layout.art_pad_left
    for row_idx in range(layout.art_h):
        if row_idx < len(artwork_lines):
            art_chunk = artwork_lines[row_idx]
            lines.append(wrap_row(f"{art_left_spaces}{art_chunk}"))
        else:
            lines.append(wrap_row(""))

    for _ in range(layout.art_pad_bottom):
        lines.append(wrap_row(""))

    # 3. Separator between artwork canvas and playback info
    lines.append(b_sep)

    # 4. Track Information Section
    meta = player.metadata
    cur_pos = player.estimated_position()
    tot_len = meta.length_sec

    # Title line
    raw_title = display_title if display_title is not None else meta.title
    title_text = f"{pal.dominant_ansi}{THEME.bold}{raw_title.upper()}{THEME.reset}"
    lines.append(wrap_row(title_text))

    # Artist & Album line
    if layout.show_album and meta.album:
        sub_text = f"{pal.secondary_ansi}{meta.artist}{THEME.reset} {pal.dim_ansi}/ {meta.album}{THEME.reset}"
    else:
        sub_text = f"{pal.secondary_ansi}{meta.artist}{THEME.reset}"
    lines.append(wrap_row(sub_text))

    # 5. Synced Floating Lyrics Section
    if layout.show_lyrics:
        if active_lyrics:
            cur_lyric, next_lyric = active_lyrics
            if cur_lyric:
                lyric_str = f"{pal.highlight_ansi}{THEME.bold}♪  {cur_lyric}  ♪{THEME.reset}"
                lines.append(wrap_row(pad_center(truncate(lyric_str, inner_w), inner_w)))
                if layout.lyrics_h >= 2:
                    if next_lyric:
                        next_str = f"{pal.dim_ansi}{next_lyric}{THEME.reset}"
                        lines.append(wrap_row(pad_center(truncate(next_str, inner_w), inner_w)))
                    else:
                        lines.append(wrap_row(""))
            else:
                lines.append(wrap_row(pad_center(f"{pal.dim_ansi}· · · · · ·{THEME.reset}", inner_w)))
                if layout.lyrics_h >= 2:
                    lines.append(wrap_row(""))
        else:
            lines.append(wrap_row(pad_center(f"{pal.dim_ansi}· · · Synchronizing lyrics · · ·{THEME.reset}", inner_w)))
            if layout.lyrics_h >= 2:
                lines.append(wrap_row(""))

    # 6. Technical Audio Stream Telemetry HUD (compressed into bottom panel)
    if show_info_hud and layout.show_info:
        hud_lines = render_stream_stats_hud(
            player=player,
            stream=stream,
            layout=layout,
            palette=pal,
            diagnostic_msg=diagnostic_msg,
        )
        for hl in hud_lines:
            lines.append(wrap_row(hl))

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
        lyrics_label = "LYRICS [ON]" if layout.lyrics_enabled else "LYRICS"
        info_label = "INFO [ON]" if show_info_hud else "INFO"

        ctrl_items = [
            f"{pal.highlight_ansi}[B]{THEME.reset} {pal.dim_ansi}PREV{THEME.reset}",
            f"{pal.highlight_ansi}[SPACE]{THEME.reset} {pal.dim_ansi}{status_word}{THEME.reset}",
            f"{pal.highlight_ansi}[N]{THEME.reset} {pal.dim_ansi}NEXT{THEME.reset}",
        ]
        if not (IS_MACOS or IS_WINDOWS):
            ctrl_items.append(
                f"{pal.highlight_ansi}[V]{THEME.reset} {pal.secondary_ansi if layout.cava_enabled else pal.dim_ansi}{cava_label}{THEME.reset}"
            )
        ctrl_items.extend([
            f"{pal.highlight_ansi}[L]{THEME.reset} {pal.secondary_ansi if layout.lyrics_enabled else pal.dim_ansi}{lyrics_label}{THEME.reset}",
            f"{pal.highlight_ansi}[I]{THEME.reset} {pal.secondary_ansi if show_info_hud else pal.dim_ansi}{info_label}{THEME.reset}",
            f"{pal.highlight_ansi}[Q]{THEME.reset} {pal.dim_ansi}QUIT{THEME.reset}",
        ])
        controls_str = "   ".join(ctrl_items)

        if visible_len(controls_str) > inner_w:
            # Compact controls for narrower terminals
            ctrl_items = [
                f"{pal.highlight_ansi}[B]{pal.dim_ansi}P{THEME.reset}",
                f"{pal.highlight_ansi}[SPC]{pal.dim_ansi}{status_word[:2]}{THEME.reset}",
                f"{pal.highlight_ansi}[N]{pal.dim_ansi}N{THEME.reset}",
            ]
            if not (IS_MACOS or IS_WINDOWS):
                ctrl_items.append(f"{pal.highlight_ansi}[V]{pal.dim_ansi}V{THEME.reset}")
            ctrl_items.extend([
                f"{pal.highlight_ansi}[L]{pal.dim_ansi}L{THEME.reset}",
                f"{pal.highlight_ansi}[I]{pal.dim_ansi}I{THEME.reset}",
                f"{pal.highlight_ansi}[Q]{pal.dim_ansi}Q{THEME.reset}",
            ])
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
            sources_msg = (
                f"{pal.dominant_ansi}Spotify{pal.dim_ansi}, {pal.secondary_ansi}Apple Music{pal.dim_ansi}, or {pal.highlight_ansi}YouTube Music"
                if (IS_MACOS or IS_WINDOWS)
                else f"{pal.dominant_ansi}Spotify{pal.dim_ansi} or {pal.highlight_ansi}YouTube Music"
            )
            lines.append(
                wrap_row(
                    pad_center(
                        f"{pal.dim_ansi}Awaiting active playback from {sources_msg}{THEME.reset}",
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
