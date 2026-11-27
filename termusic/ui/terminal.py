"""
Low-level terminal management: raw input, alternate buffer, SIGWINCH resize, and flicker-free rendering.
"""

from __future__ import annotations
import atexit
import os
import select
import signal
import sys
import termios
import tty
from typing import List, Optional, Tuple

from termusic.config import THEME
from termusic.ui.colors import strip_ansi, visible_len


class TerminalManager:
    """Controls terminal raw mode, alternate screen buffer, resize events, and keyboard input."""

    def __init__(self):
        self._orig_termios = None
        self._is_raw = False
        self._resized = True
        self._prev_frame: List[str] = []

        # Setup SIGWINCH handler
        try:
            signal.signal(signal.SIGWINCH, self._handle_sigwinch)
        except Exception:
            pass

        atexit.register(self.restore)

    def _handle_sigwinch(self, signum, frame):
        self._resized = True

    def get_size(self) -> Tuple[int, int]:
        """Return (width, height) in columns and rows."""
        try:
            sz = os.get_terminal_size()
            return sz.columns, sz.lines
        except Exception:
            return 80, 24

    def has_resized(self) -> bool:
        if self._resized:
            self._resized = False
            return True
        return False

    def enter_raw_mode(self):
        """Enter alternate screen buffer, hide cursor, and set cbreak raw mode."""
        if not sys.stdin.isatty():
            return

        try:
            self._orig_termios = termios.tcgetattr(sys.stdin.fileno())
            tty.setcbreak(sys.stdin.fileno())
            self._is_raw = True

            # Enter alternate screen buffer & hide cursor & clear screen
            sys.stdout.write("\033[?1049h\033[?25l\033[2J")
            sys.stdout.flush()
        except Exception as e:
            pass

    def restore(self):
        """Restore terminal to original cooked state, show cursor, and exit alternate buffer."""
        if self._is_raw and self._orig_termios is not None:
            try:
                # Show cursor, exit alternate buffer, reset styles
                sys.stdout.write(f"{THEME.reset}\033[?25h\033[?1049l")
                sys.stdout.flush()
                termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, self._orig_termios)
            except Exception:
                pass
            self._is_raw = False

    def read_key(self) -> Optional[str]:
        """Non-blocking keyboard read. Returns key string or None."""
        if not self._is_raw:
            return None

        # Check if stdin has bytes ready
        r, _, _ = select.select([sys.stdin], [], [], 0.0)
        if not r:
            return None

        try:
            ch = os.read(sys.stdin.fileno(), 16).decode("utf-8", errors="ignore")
            if not ch:
                return None

            # Escape sequences
            if ch == "\x1b":
                return "esc"
            elif ch == "\x1b[A":
                return "up"
            elif ch == "\x1b[B":
                return "down"
            elif ch == "\x1b[C":
                return "right"
            elif ch == "\x1b[D":
                return "left"
            elif ch == " ":
                return "space"
            elif ch in ("\r", "\n"):
                return "enter"
            elif ch == "\x03":  # Ctrl+C
                return "ctrl_c"
            else:
                return ch.lower()
        except Exception:
            return None

    def render_centered_box(
        self,
        box_lines: List[str],
        box_w: int,
        box_h: int,
        offset_x: int,
        offset_y: int,
        term_w: int,
        term_h: int,
    ):
        """
        Renders the box centered on the terminal.
        Uses home cursor position '\033[H' to ensure 0-flicker drawing.
        """
        out_rows: List[str] = []

        # Top padding lines
        for _ in range(offset_y):
            out_rows.append(" " * term_w)

        # Content rows
        left_pad = " " * offset_x
        for line in box_lines:
            vlen = visible_len(line)
            right_pad = " " * max(0, term_w - offset_x - vlen)
            out_rows.append(f"{left_pad}{line}{right_pad}")

        # Bottom padding lines
        current_rows = len(out_rows)
        for _ in range(max(0, term_h - current_rows)):
            out_rows.append(" " * term_w)

        # Join full frame with home-cursor escape
        frame_str = "\033[H" + "\n".join(out_rows[:term_h]) + "\033[0m"
        try:
            sys.stdout.write(frame_str)
            sys.stdout.flush()
        except Exception:
            pass
