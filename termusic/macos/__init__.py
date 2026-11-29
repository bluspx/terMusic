"""
macOS media discovery, metadata extraction, and playback control package.
Supports Intel (x86_64) and Apple Silicon (arm64 / M-series) Macs.
"""

from termusic.macos.detector import MacOSPlayerDetector
from termusic.macos.player import MacOSController

__all__ = ["MacOSController", "MacOSPlayerDetector"]
