#!/usr/bin/env bash
set -euo pipefail

# terMusic macOS Installer
# Supports both Apple Silicon (arm64 / M-series) and Intel (x86_64) Macs.

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${HOME}/Library/Application Support/termusic/venv"
LOCAL_BIN_DIR="${HOME}/.local/bin"
LOCAL_BIN_LINK="${LOCAL_BIN_DIR}/termusic"

DEV_MODE=0
INSTALL_SYS_DEPS=1
WITH_MEDIA_CONTROL=0
WITH_BLACKHOLE=0
UNINSTALL=0
AUTO_YES=0

usage() {
  cat <<'EOF'
Usage: ./install-mac.sh [OPTIONS]

Options:
  --dev                 Install in editable/development mode (-e)
  --with-media-control  Also install ungive/media-control (recommended for browser YouTube Music)
  --with-blackhole      Also install blackhole-2ch (needed on macOS < 14.2)
  --no-sys-deps         Skip Homebrew dependency installation
  -y, --yes             Non-interactive mode (no prompts)
  --uninstall           Remove terMusic venv and launcher symlinks
  -h, --help            Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dev) DEV_MODE=1; shift ;;
    --with-media-control) WITH_MEDIA_CONTROL=1; shift ;;
    --with-blackhole) WITH_BLACKHOLE=1; shift ;;
    --no-sys-deps) INSTALL_SYS_DEPS=0; shift ;;
    -y|--yes) AUTO_YES=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
  esac
done

log()  { printf '[terMusic] %s\n' "$*"; }
warn() { printf '[terMusic] WARNING: %s\n' "$*" >&2; }
err()  { printf '[terMusic] ERROR: %s\n' "$*" >&2; exit 1; }

if [[ "$(uname -s)" != "Darwin" ]]; then
  err "This installer is for macOS. On Linux, run ./install-linux.sh instead."
fi

ARCH="$(uname -m)"
if [[ "$ARCH" == "arm64" ]]; then
  BREW_DEFAULT="/opt/homebrew/bin/brew"
else
  BREW_DEFAULT="/usr/local/bin/brew"
fi

if command -v brew >/dev/null 2>&1; then
  BREW_BIN="$(command -v brew)"
elif [[ -x "$BREW_DEFAULT" ]]; then
  BREW_BIN="$BREW_DEFAULT"
  eval "$("$BREW_BIN" shellenv)"
else
  BREW_BIN=""
fi

BREW_BIN_DIR=""
if [[ -n "$BREW_BIN" ]]; then
  BREW_BIN_DIR="$("$BREW_BIN" --prefix)/bin"
fi

if [[ "$UNINSTALL" -eq 1 ]]; then
  log "Removing terMusic..."
  rm -f "$LOCAL_BIN_LINK"
  if [[ -n "$BREW_BIN_DIR" && -L "${BREW_BIN_DIR}/termusic" ]]; then
    rm -f "${BREW_BIN_DIR}/termusic"
  fi
  rm -rf "$VENV_DIR"
  log "Uninstalled terMusic."
  exit 0
fi

MACOS_VER="$(sw_vers -productVersion 2>/dev/null || echo "0.0")"
MACOS_MAJOR="${MACOS_VER%%.*}"
MACOS_REST="${MACOS_VER#*.}"
MACOS_MINOR="${MACOS_REST%%.*}"
[[ "$MACOS_MAJOR" =~ ^[0-9]+$ ]] || MACOS_MAJOR=0
[[ "$MACOS_MINOR" =~ ^[0-9]+$ ]] || MACOS_MINOR=0

log "Detected macOS ${MACOS_VER} (${ARCH})."

if [[ "$INSTALL_SYS_DEPS" -eq 1 ]]; then
  if [[ -z "$BREW_BIN" ]]; then
    err "Homebrew is required to install dependencies. Install it from https://brew.sh and re-run."
  fi

  log "Installing cava via Homebrew (${BREW_BIN})..."
  "$BREW_BIN" install cava

  # Ensure Python >= 3.10 is available
  NEED_PY=1
  for cand in "$(command -v python3 || true)" "/opt/homebrew/bin/python3" "/usr/local/bin/python3"; do
    if [[ -n "$cand" && -x "$cand" ]] && "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
      NEED_PY=0
      break
    fi
  done
  if [[ "$NEED_PY" -eq 1 ]]; then
    log "Installing Python 3.12 via Homebrew..."
    "$BREW_BIN" install python@3.12
  fi

  if [[ "$WITH_MEDIA_CONTROL" -eq 0 && "$AUTO_YES" -eq 0 ]]; then
    printf '[terMusic] Install optional media-control for browser YouTube Music & macOS 15.4+ Now Playing? [Y/n] '
    read -r reply
    if [[ -z "$reply" || "$reply" =~ ^[Yy]$ ]]; then
      WITH_MEDIA_CONTROL=1
    fi
  fi

  if [[ "$WITH_MEDIA_CONTROL" -eq 1 ]]; then
    log "Installing ungive/media-control..."
    "$BREW_BIN" tap ungive/media-control
    "$BREW_BIN" install media-control
  fi

  if (( MACOS_MAJOR < 14 || (MACOS_MAJOR == 14 && MACOS_MINOR < 2) )); then
    if [[ "$WITH_BLACKHOLE" -eq 0 && "$AUTO_YES" -eq 0 ]]; then
      printf '[terMusic] macOS < 14.2 detected. Install blackhole-2ch for system audio capture? [Y/n] '
      read -r bh_reply
      if [[ -z "$bh_reply" || "$bh_reply" =~ ^[Yy]$ ]]; then
        WITH_BLACKHOLE=1
      fi
    fi
  fi

  if [[ "$WITH_BLACKHOLE" -eq 1 ]]; then
    log "Installing blackhole-2ch..."
    "$BREW_BIN" install blackhole-2ch
    warn "Open 'Audio MIDI Setup' -> '+' -> 'Create Multi-Output Device' (Speakers + BlackHole 2ch) and select it as System Sound Output."
  fi
fi

# Pick the best Python >= 3.10 binary
PYTHON_BIN=""
for cand in \
  "${BREW_BIN_DIR}/python3.13" \
  "${BREW_BIN_DIR}/python3.12" \
  "${BREW_BIN_DIR}/python3.11" \
  "${BREW_BIN_DIR}/python3.10" \
  "${BREW_BIN_DIR}/python3" \
  "$(command -v python3 || true)" \
  "/opt/homebrew/bin/python3" \
  "/usr/local/bin/python3"; do
  if [[ -n "$cand" && -x "$cand" ]] && "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PYTHON_BIN="$cand"
    break
  fi
done

[[ -z "$PYTHON_BIN" ]] && err "Python >= 3.10 not found. Install Python 3.12 (brew install python@3.12) and re-run."

log "Using Python: $PYTHON_BIN ($("$PYTHON_BIN" --version 2>&1))"
log "Creating virtual environment at $VENV_DIR..."
mkdir -p "$(dirname "$VENV_DIR")" "$LOCAL_BIN_DIR"
"$PYTHON_BIN" -m venv "$VENV_DIR"

log "Installing terMusic..."
"$VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
if [[ "$DEV_MODE" -eq 1 ]]; then
  "$VENV_DIR/bin/pip" install -e "$REPO_DIR"
else
  "$VENV_DIR/bin/pip" install --upgrade "$REPO_DIR"
fi

ln -sf "$VENV_DIR/bin/termusic" "$LOCAL_BIN_LINK"
INSTALLED_LINK="$LOCAL_BIN_LINK"

if [[ -n "$BREW_BIN_DIR" && -d "$BREW_BIN_DIR" && -w "$BREW_BIN_DIR" ]]; then
  ln -sf "$VENV_DIR/bin/termusic" "${BREW_BIN_DIR}/termusic"
  INSTALLED_LINK="${BREW_BIN_DIR}/termusic"
fi

log "Installed launcher at $INSTALLED_LINK"

if [[ ":$PATH:" != *":$(dirname "$INSTALLED_LINK"):"* ]]; then
  warn "$(dirname "$INSTALLED_LINK") is not in your PATH. Add this to ~/.zshrc:"
  printf '  export PATH="%s:$PATH"\n' "$(dirname "$INSTALLED_LINK")"
fi

if (( MACOS_MAJOR > 14 || (MACOS_MAJOR == 14 && MACOS_MINOR >= 2) )); then
  log "Audio capture uses macOS CoreAudio Tap. Grant 'System Audio Recording' permission to your terminal on first run."
fi

log "Done! Launch with: termusic"
