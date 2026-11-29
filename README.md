# terMusic

**A minimal, ASCII-first terminal music visualiser and player HUD for Linux and macOS (Intel & Apple Silicon).**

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
- Detects your Homebrew prefix automatically (`/opt/homebrew` on Apple Silicon, `/usr/local` on Intel).
- Installs `cava` (and Python >= 3.10 if needed) via Homebrew.
- Offers optional `ungive/media-control` for browser **YouTube Music** and full Now Playing support on macOS 15.4+.
- On macOS **< 14.2** (such as older Intel Macs), offers `blackhole-2ch` for system audio loopback.
- Creates an isolated virtual environment at `~/Library/Application Support/termusic/venv` and links `termusic` into your Homebrew `bin` (or `~/.local/bin/termusic`).

Useful flags:
- `./install-mac.sh --with-media-control` — auto-install `ungive/media-control`
- `./install-mac.sh --with-blackhole` — auto-install `blackhole-2ch`
- `./install-mac.sh --dev` — editable install for local development
- `./install-mac.sh --no-sys-deps` — skip Homebrew package installs
- `./install-mac.sh --uninstall` — remove the venv and launcher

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

Or directly via Python:

```bash
python3 -m termusic
```

---

## Platform Support Matrix

| Feature | Linux (PipeWire / MPRIS) | macOS 14.2+ (Intel & Apple Silicon) | macOS < 14.2 (Intel) |
|:---|:---|:---|:---|
| **Spotify** | MPRIS (`D-Bus`) | AppleScript + `media-control` | AppleScript + `media-control` |
| **Apple Music** | — | AppleScript + `media-control` | AppleScript + `media-control` |
| **YouTube Music** | Browser MPRIS (`music.youtube.com`) | Tab detection + `media-control` | Tab detection + `media-control` |
| **Audio Visualiser** | Per-app PipeWire isolation (`pw-dump` + CAVA) | Native CoreAudio Tap (`coreaudio` / `tap`) | PortAudio + `blackhole-2ch` |
| **Terminal** | Any TrueColor terminal (Ghostty, Kitty, Alacritty, Foot, etc.) | Any TrueColor terminal (Ghostty, iTerm2, Kitty, Alacritty, etc.) | Any TrueColor terminal |

### macOS Notes
- **macOS 14.2+ (Sonoma / Sequoia / Tahoe):** On first launch with the visualiser enabled, grant **System Audio Recording** permission to your terminal app under **System Settings > Privacy & Security** so CAVA's CoreAudio tap can read playback audio.
- **macOS < 14.2:** After installing `blackhole-2ch`, open **Audio MIDI Setup** -> `+` -> **Create Multi-Output Device** (check your speakers/headphones first, then **BlackHole 2ch**), and select it as your **Sound Output**.

---

## Features

- **Full-Terminal ASCII Album Art:** Scales dynamically to fill the terminal canvas with aspect-ratio correction (`TERMINAL_CELL_ASPECT = 0.50`), 24-bit TrueColor ANSI output (with 256-color fallback), particle morph transitions on track change, and persistent disk caching (`~/.cache/termusic/artwork/`).
- **Adaptive Album Palette Theming:** Extracts `dominant`, `secondary`, `highlight`, and `muted` tones from the active cover and smoothly interpolates UI colors across track switches.
- **Real-Time CAVA Visualiser (`V`):** Renders spectrum bars and waveform detail synced to the album palette; toggle off anytime with `V` for artwork-only mode.
- **Synchronized Floating Lyrics (`L`):** Timestamp-matched lyrics via LRCLIB with local caching (`~/.cache/termusic/lyrics/`).
- **Audio Stream Telemetry HUD (`I`):** Compact diagnostics panel showing the active audio backend (`PipeWire/CAVA`, `CoreAudio/CAVA`, or `PortAudio/CAVA`), stream/source info, PID, palette swatches, and canvas dimensions.

---

## Keyboard Controls

| Key | Action |
|:---|:---|
| `SPACE` | Play / Pause |
| `N` | Next track |
| `B` | Previous track |
| `LEFT` | Seek backward 5 seconds |
| `RIGHT` | Seek forward 5 seconds |
| `V` | Toggle CAVA Visualiser (On / Off) |
| `L` | Toggle Synchronized Lyrics |
| `I` | Toggle Telemetry & Audio Stream HUD |
| `Q` / `ESC` / `Ctrl+C` | Quit and restore terminal |

---

## Development & Tests

Run the test suite:

```bash
pytest
```

Covers responsive layout dimensions (`40x10` through `160x50`) in Artwork and CAVA modes, ASCII conversion, palette extraction, particle morph transitions, synced lyrics, HUD rendering, Linux MPRIS/PipeWire isolation, and macOS (Intel `x86_64` & Apple Silicon `arm64`) detection/audio resolution.
