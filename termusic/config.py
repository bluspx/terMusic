"""
Configuration and aesthetic theme constants for terMusic.
"""

from dataclasses import dataclass
from pathlib import Path
import os

# Base cache directory
CACHE_DIR = Path(os.path.expanduser("~/.cache/termusic"))
CACHE_DIR.mkdir(parents=True, exist_ok=True)
ARTWORK_CACHE_DIR = CACHE_DIR / "artwork"
ARTWORK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
LYRICS_CACHE_DIR = CACHE_DIR / "lyrics"
LYRICS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
PIPE_DIR = CACHE_DIR / "pipes"
PIPE_DIR.mkdir(parents=True, exist_ok=True)

# Visualizer & Engine Settings
DEFAULT_FRAMERATE = 30
DEFAULT_BAR_WIDTH = 1
DEFAULT_BAR_SPACING = 1
DEFAULT_CAVA_ENABLED = True
DEFAULT_LYRICS_ENABLED = True
MIN_BARS = 8
MAX_BARS = 64
ASCII_MAX_RANGE = 100

# Expressive ASCII ramp for album artwork (from darkest/sparsest to brightest/densest)
ARTWORK_RAMP = " .,:;irsXA253hMHGS#9B&@"
ARTWORK_RAMP_FALLBACK = " .:-=+*#%@"

# Terminal character aspect ratio correction (character height is usually ~2x width)
TERMINAL_CELL_ASPECT = 0.50

# Unicode spectrum vertical blocks
SPECTRUM_BLOCKS = [" ", " ", "▂", "▃", "▄", "▅", "▆", "▇", "█"]
SPECTRUM_BLOCKS_ASCII = [" ", ".", ":", "-", "=", "+", "*", "#", "@"]

# Waveform sparkline symbols
WAVEFORM_SYMBOLS = ["─", "⎺", "⎻", "─", "⎼", "⎽", "_"]
WAVEFORM_SYMBOLS_ASCII = ["_", "-", "~", "-", "_"]

@dataclass(frozen=True)
class Theme:
    # Monochrome Typography
    fg_primary: str = "\033[38;2;240;242;245m"     # Crisp clean white
    fg_secondary: str = "\033[38;2;160;166;178m"   # Muted slate gray
    fg_dim: str = "\033[38;2;90;96;110m"          # Faint dark gray
    fg_faint: str = "\033[38;2;55;60;72m"         # Subtle boundary gray

    # Accents (Subtle Retro-Futuristic)
    accent_cyan: str = "\033[38;2;0;229;255m"      # Electric cyan
    accent_icy: str = "\033[38;2;125;211;252m"     # Icy blue
    accent_violet: str = "\033[38;2;192;132;252m"  # Occasional violet
    accent_amber: str = "\033[38;2;251;191;36m"    # Amber / warning

    # Spectrum Bar Gradient (Low -> Mid -> High)
    spec_bass: str = "\033[38;2;0;229;255m"        # Electric cyan punch
    spec_mid: str = "\033[38;2;125;211;252m"       # Icy blue
    spec_treble: str = "\033[38;2;192;132;252m"    # Violet top end
    spec_peak: str = "\033[38;2;255;255;255m"      # White peak caps

    # Background
    bg_dark: str = "\033[48;2;10;12;16m"           # Almost black
    reset: str = "\033[0m"
    bold: str = "\033[1m"
    dim: str = "\033[2m"

THEME = Theme()
