"""
CLI entry point for terMusic.
"""

import sys
from termusic.app import TerMusicApp


def main():
    app = TerMusicApp()
    try:
        app.run()
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()
    sys.exit(0)


if __name__ == "__main__":
    main()
