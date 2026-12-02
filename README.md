# terMusic

**A minimal, ASCII-first terminal music visualiser and player HUD for Linux, macOS, and Windows.**

The album artwork is the interface. `terMusic` turns the active album cover into a full-terminal ANSI TrueColor ASCII canvas with adaptive palette theming, synced floating lyrics, playback controls, and an optional real-time CAVA spectrum visualiser.

```text
+--------------------------------------------------------------------+
|                     ..........######..........                     |
|                     ......#####....#####......                     |
|                     ...###....::::::....###...                     |
|                     ..##...:::......:::...##..                     |
|                     .##..:::....**....:::..##.                     |
|                     ###..:...***..***...:..###                     |
|                     ##..::...*.@@@@.*...::..##                     |
|                     ###..:...***..***...:..###                     |
|                     .##..:::....**....:::..##.                     |
|                     ..##...:::......:::...##..                     |
|                     ...###....::::::....###...                     |
|                     ......#####....#####......                     |
|                     ..........######..........                     |
|--------------------------------------------------------------------|
| LOUIE V                                            SOURCE: SPOTIFY |
| Cheema Y / Area 51                                                 |
|    00:42  [============--------------------------------]  02:23    |
|   [B] PREV   [SPACE] PAUSE   [N] NEXT   [V] CAVA   [Q] QUIT        |
+--------------------------------------------------------------------+
```

---

## Quick Install

Clone or enter the repository, then run the installer for your OS:

### Linux (Arch / Omarchy, Ubuntu / Debian, Fedora, openSUSE)

```bash
./install-linux.sh
```

What it does:
- Installs `python`, `cava`, `pipewire`, and `wireplumber` via your distro's package manager (`pacman`, `apt`, `dnf`, or `zypper`).
- Creates an isolated virtual environment at `~/.local/share/termusic/venv` (avoids PEP 668 system-Python conflicts).
- Symlinks `termusic` to `~/.local/bin/termusic`.

Useful flags:
- `./install-linux.sh --dev` — editable install for local development
- `./install-linux.sh --no-sys-deps` — skip `pacman`/`apt`/`dnf`/`zypper` step
- `./install-linux.sh -y` — non-interactive install
- `./install-linux.sh --uninstall` — remove the venv and launcher

### macOS (Apple Silicon M-series `arm64` & Intel `x86_64`)

```bash
./install-mac.sh
```

What it does:
- Detects your Homebrew prefix automatically (`/opt/homebrew` on Apple Silicon, `/usr/local` on Intel) or uses any existing Python `>= 3.10`.
- Runs in **Artwork + Synced Lyrics mode** (no `cava`, no BlackHole, and no audio-recording TCC permissions required).
- Offers optional `ungive/media-control` for browser **YouTube Music** and full Now Playing support on macOS 15.4+.
- Creates an isolated virtual environment at `~/Library/Application Support/termusic/venv` and links `termusic` into your Homebrew `bin` (or `~/.local/bin/termusic`).

Useful flags:
- `./install-mac.sh --with-media-control` — auto-install `ungive/media-control`
- `./install-mac.sh --dev` — editable install for local development
- `./install-mac.sh --no-sys-deps` — skip Homebrew package installs
- `./install-mac.sh --uninstall` — remove the venv and launcher

### Windows (Windows 10 / Windows 11)

In PowerShell:
```powershell
.\install-windows.ps1
```
Or from Command Prompt (`cmd.exe`):
```bat
install-windows.bat
```

What it does:
- Uses Python `>= 3.10` (or installs Python 3.12 via `winget` if missing).
- Installs `pillow` and PyWinRT (`winrt-Windows.*` on Python 3.11+) for native **Windows SMTC** playback detection and controls (falls back to built-in PowerShell WinRT on Python 3.10).
- Creates an isolated virtual environment at `%LOCALAPPDATA%\terMusic\venv`, installs a `termusic.cmd` launcher under `%LOCALAPPDATA%\terMusic\bin`, and adds it to your User `PATH`.

Useful flags:
- `.\install-windows.ps1 -Dev` — editable install for local development
- `.\install-windows.ps1 -NoSysDeps` — skip `winget` Python installation
- `.\install-windows.ps1 -Yes` — non-interactive mode
- `.\install-windows.ps1 -Uninstall` — remove the venv and launcher

<details>
<summary>Manual install (pip / venv)</summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

</details>

---

## Running

```bash
termusic
```

Useful CLI flags:
- `termusic --no-cava` — start in artwork-only mode on Linux
- `termusic --no-lyrics` — start with synced lyrics disabled

Or run directly via Python:

```bash
python3 -m termusic
```

---

## Platform Support Matrix

| Feature | Linux (PipeWire / MPRIS) | macOS (Intel & Apple Silicon) | Windows (10 / 11) |
|:---|:---|:---|:---|
| **Default Mode** | Artwork + Lyrics + PipeWire CAVA | **Artwork + Synced Lyrics** | **Artwork + Synced Lyrics** |
| **Spotify** | MPRIS (`D-Bus`) | AppleScript + `media-control` | Windows SMTC (`WinRT`) |
| **Apple Music** | — | AppleScript + `media-control` | Windows SMTC (`WinRT`) |
| **YouTube Music** | Browser MPRIS (`music.youtube.com`) | Safari / Chromium tabs + `media-control` | Browser SMTC (Chrome, Firefox, Edge, Brave) |
| **Audio Visualiser** | Per-app PipeWire isolation (`pw-dump` + CAVA) | Disabled (artwork-focused) | Disabled (artwork-focused) |
| **Terminal** | Any TrueColor terminal (Ghostty, Kitty, Alacritty, Foot, etc.) | Any TrueColor terminal (Ghostty, iTerm2, Kitty, Alacritty, etc.) | Windows Terminal, PowerShell, WezTerm, Alacritty |

---

## Features

- **Full-Terminal ASCII Album Art:** Scales dynamically to fill the terminal canvas with aspect-ratio correction (`TERMINAL_CELL_ASPECT = 0.50`), 24-bit TrueColor ANSI output (with 256-color fallback), particle morph transitions on track change, and persistent disk caching (`~/.cache/termusic/artwork/`).
- **Adaptive Album Palette Theming:** Extracts `dominant`, `secondary`, `highlight`, and `muted` tones from the active cover and smoothly interpolates UI colors across track switches.
- **Real-Time CAVA Visualiser (`V`, Linux):** Renders spectrum bars and waveform detail synced to the album palette; toggle off anytime with `V` for artwork-only mode.
- **Synchronized Floating Lyrics (`L`):** Timestamp-matched lyrics via LRCLIB with local caching (`~/.cache/termusic/lyrics/`).
- **Audio Stream Telemetry HUD (`I`):** Compact diagnostics panel showing the active backend (`PipeWire/CAVA`, `macOS MediaSession`, or `Windows SMTC`), stream/source info, PID, palette swatches, and canvas dimensions.

---

## Keyboard Controls

| Key | Action |
|:---|:---|
| `SPACE` | Play / Pause |
| `N` | Next track |
| `B` | Previous track |
| `LEFT` | Seek backward 5 seconds |
| `RIGHT` | Seek forward 5 seconds |
| `V` | Toggle CAVA Visualiser (Linux only) |
| `L` | Toggle Synchronized Lyrics |
| `I` | Toggle Telemetry & Audio Stream HUD |
| `Q` / `ESC` / `Ctrl+C` | Quit and restore terminal |

---

## Development & Tests

Run the test suite:

```bash
pytest
```

Covers responsive layout dimensions (`40x10` through `160x50`) in Artwork and CAVA modes, ASCII conversion, palette extraction, particle morph transitions, synced lyrics, HUD rendering, Linux MPRIS/PipeWire isolation, macOS (Intel `x86_64` & Apple Silicon `arm64`) detection/artwork fallback, and Windows SMTC detection/terminal handling.
