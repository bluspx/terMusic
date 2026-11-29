"""
ANSI styling, text manipulation, and length calculation utilities.
"""

from __future__ import annotations
import re
from termusic.config import THEME

ANSI_ESCAPE_RE = re.compile(r"\x1B(?:\][^\x1b\x07]*(?:\x1b\\|\x07)|\[[0-?]*[ -/]*[@-~]|[@-Z\\-_])")


def strip_ansi(text: str) -> str:
    """Remove ANSI escape codes from string."""
    return ANSI_ESCAPE_RE.sub("", text)


def visible_len(text: str) -> int:
    """Compute visual character width of a string ignoring ANSI codes."""
    return len(strip_ansi(text))


def truncate(text: str, max_w: int, ellipsis: str = "…") -> str:
    """Truncate text to max_w visible characters preserving ANSI styling if possible."""
    if max_w <= 0:
        return ""
    plain = strip_ansi(text)
    if len(plain) <= max_w:
        return text

    # Simple slice if plain
    if text == plain:
        return text[: max_w - len(ellipsis)] + ellipsis

    # Walk characters and preserve active ANSI escapes
    result = []
    current_w = 0
    target_w = max_w - len(ellipsis) if max_w > len(ellipsis) else max_w
    i = 0
    n = len(text)

    while i < n:
        if text[i] == "\x1b":
            match = ANSI_ESCAPE_RE.match(text, i)
            if match:
                result.append(match.group(0))
                i = match.end()
                continue
        if current_w < target_w:
            result.append(text[i])
            current_w += 1
        elif current_w == target_w:
            result.append(ellipsis)
            result.append(THEME.reset)
            break
        i += 1

    return "".join(result)


def pad_right(text: str, total_w: int) -> str:
    """Pad text on the right with spaces up to total_w visible characters."""
    vlen = visible_len(text)
    if vlen >= total_w:
        return text
    return text + (" " * (total_w - vlen))


def pad_center(text: str, total_w: int) -> str:
    """Center text within total_w visible characters."""
    vlen = visible_len(text)
    if vlen >= total_w:
        return text
    left_pad = (total_w - vlen) // 2
    right_pad = total_w - vlen - left_pad
    return (" " * left_pad) + text + (" " * right_pad)


def format_time(seconds: float) -> str:
    """Format seconds into MM:SS string."""
    if seconds < 0:
        seconds = 0
    mins = int(seconds) // 60
    secs = int(seconds) % 60
    return f"{mins:02d}:{secs:02d}"
