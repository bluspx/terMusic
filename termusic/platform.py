"""
Platform detection and cross-architecture binary discovery helpers.
Supports Linux as well as both Intel (x86_64) and Apple Silicon (arm64) Macs.
"""

from __future__ import annotations

import os
import platform
import shutil
import sys
from pathlib import Path
from typing import Optional, Tuple

IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

# Common install locations on macOS (Apple Silicon Homebrew, Intel Homebrew) and Linux
_EXTRA_BIN_DIRS = (
    "/opt/homebrew/bin",   # Apple Silicon (arm64) Homebrew
    "/opt/homebrew/sbin",
    "/usr/local/bin",      # Intel Mac (x86_64) Homebrew & standard local installs
    "/usr/local/sbin",
    str(Path.home() / ".local" / "bin"),
)


def get_arch() -> str:
    """Return normalized machine architecture (e.g. 'arm64', 'x86_64')."""
    return platform.machine() or "unknown"


def get_macos_version() -> Tuple[int, int, int]:
    """Parse macOS version tuple (major, minor, patch). Returns (0, 0, 0) outside macOS."""
    if not IS_MACOS:
        return (0, 0, 0)
    ver_str = platform.mac_ver()[0] or ""
    return parse_version_tuple(ver_str)


def parse_version_tuple(ver_str: str) -> Tuple[int, int, int]:
    """Parse a dotted version string like '14.2.1' into a 3-integer tuple."""
    parts = []
    for raw in (ver_str or "").strip().split("."):
        digits = ""
        for ch in raw:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
        if len(parts) == 3:
            break
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2])


def find_binary(name: str) -> Optional[str]:
    """
    Locate an executable across PATH and standard Intel/Apple Silicon Homebrew directories.
    """
    found = shutil.which(name)
    if found:
        return found

    for directory in _EXTRA_BIN_DIRS:
        candidate = os.path.join(directory, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate

    return None
