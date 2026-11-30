"""
CLI entry point for terMusic.
"""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from termusic.app import TerMusicApp


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse command-line options for terMusic."""
    parser = argparse.ArgumentParser(
        prog="termusic",
        description="Full-terminal ASCII album art and synced lyrics music experience.",
    )
    cava_group = parser.add_mutually_exclusive_group()
    cava_group.add_argument(
        "--cava",
        action="store_true",
        help="Enable CAVA audio visualiser on startup (off by default on macOS)",
    )
    cava_group.add_argument(
        "--no-cava",
        action="store_true",
        help="Start in clean artwork-only mode without CAVA audio capture",
    )
    parser.add_argument(
        "--no-lyrics",
        action="store_true",
        help="Disable synchronized floating lyrics on startup",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None):
    args = parse_args(argv)
    cava_override: Optional[bool] = None
    if args.cava:
        cava_override = True
    elif args.no_cava:
        cava_override = False

    app = TerMusicApp(cava_enabled=cava_override, lyrics_enabled=not args.no_lyrics)
    try:
        app.run()
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()
    sys.exit(0)


if __name__ == "__main__":
    main()
