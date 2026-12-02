"""
Low-level terminal management: raw input, alternate buffer, resize detection, and flicker-free rendering.
Supports POSIX (Linux/macOS via termios/select/SIGWINCH) and Windows (msvcrt + Virtual Terminal ANSI).
"""

from __future__ import annotations

import atexit
import os
import select
import signal
import sys
from typing import List, Optional, Tuple

try:
    import termios
    import tty
except ImportError:  # pragma: no cover - Windows
    termios = None  # type: ignore[assignment]
    tty = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None  # type: ignore[assignment]

from termusic.config import THEME
from termusic.platform import IS_WINDOWS
from termusic.ui.colors import visible_len


class TerminalManager:
    """Controls terminal raw mode, alternate screen buffer, resize events, and keyboard input."""

    def __init__(self):
        self._orig_termios = None
        self._orig_win_mode: Optional[int] = None
        self._is_raw = False
        self._resized = True
        self._last_size: Tuple[int, int] = self.get_size()
        self._prev_frame: List[str] = []

        if not IS_WINDOWS and hasattr(signal, "SIGWINCH"):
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
        if IS_WINDOWS:
            cur = self.get_size()
            if cur != self._last_size:
                self._last_size = cur
                return True
            return False
        if self._resized:
            self._resized = False
            return True
        return False

    def _enable_windows_vt_mode(self):
        """Enable ANSI / 24-bit TrueColor Virtual Terminal sequences on Windows consoles."""
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                self._orig_win_mode = mode.value
                # ENABLE_PROCESSED_OUTPUT (0x1) | ENABLE_VIRTUAL_TERMINAL_PROCESSING (0x4)
                kernel32.SetConsoleMode(handle, mode.value | 0x0001 | 0x0004)
        except Exception:
            pass

    def _restore_windows_vt_mode(self):
        if self._orig_win_mode is not None:
            try:
                import ctypes

                kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
                handle = kernel32.GetStdHandle(-11)
                kernel32.SetConsoleMode(handle, self._orig_win_mode)
            except Exception:
                pass
            self._orig_win_mode = None

    def enter_raw_mode(self):
        """Enter alternate screen buffer, hide cursor, and configure raw/non-blocking input."""
        if not sys.stdin.isatty():
            return

        if IS_WINDOWS:
            try:
                if hasattr(sys.stdout, "reconfigure"):
                    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
            self._enable_windows_vt_mode()
            self._is_raw = True
            self._last_size = self.get_size()
            try:
                sys.stdout.write("\033[?1049h\033[?25l\033[2J")
                sys.stdout.flush()
            except Exception:
                pass
            return

        if termios is None or tty is None:
            return

        try:
            self._orig_termios = termios.tcgetattr(sys.stdin.fileno())
            tty.setcbreak(sys.stdin.fileno())
            self._is_raw = True

            # Enter alternate screen buffer & hide cursor & clear screen
            sys.stdout.write("\033[?1049h\033[?25l\033[2J")
            sys.stdout.flush()
        except Exception:
            pass

    def restore(self):
        """Restore terminal to original cooked state, show cursor, and exit alternate buffer."""
        if not self._is_raw:
            return

        try:
            sys.stdout.write(f"{THEME.reset}\033[?25h\033[?1049l")
            sys.stdout.flush()
        except Exception:
            pass

        if IS_WINDOWS:
            self._restore_windows_vt_mode()
        elif termios is not None and self._orig_termios is not None:
            try:
                termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, self._orig_termios)
            except Exception:
                pass
        self._is_raw = False

    def _read_key_windows(self) -> Optional[str]:
        if msvcrt is None or not msvcrt.kbhit():
            return None
        try:
            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0"):
                code = msvcrt.getwch() if msvcrt.kbhit() else ""
                arrow_map = {"H": "up", "P": "down", "M": "right", "K": "left"}
                return arrow_map.get(code)
            if ch == "\x1b":
                return "esc"
            if ch == " ":
                return "space"
            if ch in ("\r", "\n"):
                return "enter"
            if ch == "\x03":
                return "ctrl_c"
            return ch.lower()
        except Exception:
            return None

    def read_key(self) -> Optional[str]:
        """Non-blocking keyboard read. Returns key string or None."""
        if not self._is_raw:
            return None

        if IS_WINDOWS:
            return self._read_key_windows()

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
