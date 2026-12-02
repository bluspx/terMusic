"""
Windows SMTC (System Media Transport Controls) media discovery and playback control package.
"""

from termusic.windows.detector import WindowsPlayerDetector
from termusic.windows.player import WindowsController

__all__ = ["WindowsController", "WindowsPlayerDetector"]
