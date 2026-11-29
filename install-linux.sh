#!/usr/bin/env bash
set -euo pipefail

# terMusic Linux Installer
# Supports Arch/Omarchy, Debian/Ubuntu, Fedora, openSUSE, and generic Linux.

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/termusic/venv"
BIN_DIR="${HOME}/.local/bin"
BIN_LINK="${BIN_DIR}/termusic"

DEV_MODE=0
INSTALL_SYS_DEPS=1
UNINSTALL=0
AUTO_YES=0

usage() {
  cat <<'EOF'
Usage: ./install-linux.sh [OPTIONS]

Options:
  --dev           Install in editable/development mode (-e)
  --no-sys-deps   Skip installing system packages (cava, pipewire, python3)
  -y, --yes       Non-interactive mode (auto-confirm package installs)
  --uninstall     Remove terMusic venv and launcher binary
  -h, --help      Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dev) DEV_MODE=1; shift ;;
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

if [[ "$(uname -s)" != "Linux" ]]; then
  err "This installer is for Linux. On macOS, run ./install-mac.sh instead."
fi

if [[ "$UNINSTALL" -eq 1 ]]; then
  log "Removing terMusic..."
  rm -f "$BIN_LINK"
  rm -rf "$VENV_DIR"
  log "Removed $BIN_LINK and $VENV_DIR."
  exit 0
fi

install_system_deps() {
  if command -v pacman >/dev/null 2>&1; then
    log "Detected Arch / Omarchy Linux (pacman)."
    local flags=(--needed)
    [[ "$AUTO_YES" -eq 1 ]] && flags+=(--noconfirm)
    sudo pacman -S "${flags[@]}" python python-pip cava pipewire wireplumber
  elif command -v apt-get >/dev/null 2>&1; then
    log "Detected Debian / Ubuntu (apt)."
    local flags=()
    [[ "$AUTO_YES" -eq 1 ]] && flags+=(-y)
    sudo apt-get update
    sudo apt-get install "${flags[@]}" python3 python3-venv python3-pip cava pipewire wireplumber
  elif command -v dnf >/dev/null 2>&1; then
    log "Detected Fedora / RHEL (dnf)."
    local flags=()
    [[ "$AUTO_YES" -eq 1 ]] && flags+=(-y)
    sudo dnf install "${flags[@]}" python3 python3-pip cava pipewire wireplumber
  elif command -v zypper >/dev/null 2>&1; then
    log "Detected openSUSE (zypper)."
    local flags=()
    [[ "$AUTO_YES" -eq 1 ]] && flags+=(-n)
    sudo zypper install "${flags[@]}" python3 python3-pip cava pipewire wireplumber
  else
    warn "Unsupported package manager. Ensure python >= 3.10, cava, pipewire, and wireplumber are installed."
  fi
}

if [[ "$INSTALL_SYS_DEPS" -eq 1 ]]; then
  install_system_deps
fi

PYTHON_BIN="$(command -v python3 || command -v python || true)"
[[ -z "$PYTHON_BIN" ]] && err "python3 not found. Install Python >= 3.10 and re-run."

if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  err "Python >= 3.10 is required (found $("$PYTHON_BIN" --version 2>&1))."
fi

if ! command -v cava >/dev/null 2>&1; then
  warn "cava was not found in PATH. Audio visualizer mode will be unavailable until cava is installed."
fi

if ! command -v pw-dump >/dev/null 2>&1; then
  warn "pw-dump (PipeWire) was not found in PATH. Per-app audio isolation requires PipeWire."
fi

log "Creating virtual environment at $VENV_DIR..."
mkdir -p "$(dirname "$VENV_DIR")" "$BIN_DIR"
"$PYTHON_BIN" -m venv "$VENV_DIR"

log "Installing terMusic dependencies..."
"$VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
if [[ "$DEV_MODE" -eq 1 ]]; then
  "$VENV_DIR/bin/pip" install -e "$REPO_DIR"
else
  "$VENV_DIR/bin/pip" install --upgrade "$REPO_DIR"
fi

ln -sf "$VENV_DIR/bin/termusic" "$BIN_LINK"
log "Installed launcher at $BIN_LINK"

if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
  warn "$BIN_DIR is not in your PATH. Add this to ~/.bashrc or ~/.zshrc:"
  printf '  export PATH="$HOME/.local/bin:$PATH"\n'
fi

log "Done! Launch with: termusic"
