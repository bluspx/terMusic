# terMusic — Full-Terminal ASCII Album Art Experience

A minimal, ASCII-first terminal music experience engineered for Omarchy Linux, PipeWire, and Ghostty.

The album artwork is the interface. terMusic converts the active album cover into a large, high-detail ASCII canvas styled with adaptive album-derived color theming, minimal bottom playback controls, and an optional CAVA audio visualiser.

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

## Design Philosophy

**MINIMAL. ASCII. MUSIC.**

- **Full-Terminal Canvas:** The ASCII album art dominates the screen, scaling dynamically to utilize the full terminal dimensions rather than being trapped in a tiny central box.
- **Dynamic Album Palette:** Asynchronously extracts dominant, secondary, highlight, and muted tones from the active album cover, seamlessly gliding interface colors to complement each track.
- **Terminal Native:** Monospace characters, ANSI 24-bit TrueColor, thin ASCII borders, zero graphical cards, zero emoji, zero fake HUD clutter.
- **Optional Visualiser:** CAVA is disabled by default (saving CPU and audio resources), but can be toggled instantly with `V` for isolated PipeWire spectrum visualization.

---

## Key Features

### 1. High-Detail ASCII Album Art
- **Aspect Ratio Correction:** Preserves native cover proportions on non-square terminal character cells (`TERMINAL_CELL_ASPECT = 0.50`).
- **Expressive Density Ramp:** ` .,:;irsXA253hMHGS#9B&@` with sharpness and contrast enhancement.
- **ANSI TrueColor:** Exact pixel RGB sampling with run-length optimization and 256-color fallback.
- **Multi-Tier Caching:** Disk cache (`~/.cache/termusic/artwork/`) and memory LRU cache for 0-latency resizing.

### 2. Adaptive Album Palette Theming
- Automatically samples color clusters using quantized color analysis.
- Extracts `dominant`, `secondary`, `highlight`, and `muted` values adjusted for high legibility on dark terminal surfaces.
- Smoothly transitions UI colors across track changes over a subtle linear interpolation glide.

### 3. Optional CAVA Visualiser (Toggled via `V`)
- **Default Mode (Artwork Mode):** Zero CAVA overhead, zero audio capture.
- **CAVA Mode (Press `V`):** Activates isolated PipeWire audio capture and embeds a compact spectrum and subtle waveform detail between the track info and progress bar, themed to the current album's palette.
- **Strict Per-Application Isolation:** Uses PipeWire `pw-dump` to locate the exact player stream node (`object.serial`), never touching default audio devices or capturing notification sounds.

### 4. Automatic Player Detection
- Continuous MPRIS discovery across D-Bus.
- Native **Spotify** (`org.mpris.MediaPlayer2.spotify`).
- **YouTube Music** via desktop apps or browser sessions (Brave, Chromium, Firefox) with tab URL and Hyprland window title verification to prevent misclassification of regular YouTube tabs.

---

## Keyboard Controls

| Key | Action |
|:---|:---|
| `SPACE` | Play / Pause |
| `N` | Next track |
| `B` | Previous track |
| `LEFT` | Seek backward 5 seconds |
| `RIGHT` | Seek forward 5 seconds |
| `V` | **Toggle CAVA Visualiser Mode** (On / Off) |
| `Q` / `ESC` / `Ctrl+C` | Quit and cleanly restore terminal |

---

## Installation & Running

### Requirements
- Linux (Omarchy / Arch Linux)
- `cava` (`sudo pacman -S cava`)
- `pipewire` & `wireplumber`
- Python `>= 3.10`

### Setup
```bash
cd /home/bluespecks/projects/terMusic
pip install -e .
```

### Launch
```bash
termusic
```
Or run directly with Python:
```bash
python -m termusic
```

---

## Test Suite

Run the full test suite:
```bash
pytest
```
Verifies layout dimensions and zero-overflow guarantees across `40x10`, `55x15`, `70x20`, `90x25`, `120x35`, `160x50` in both Artwork and CAVA modes, along with palette extraction and PipeWire stream isolation.
