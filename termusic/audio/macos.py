"""
macOS audio device inspection and CAVA input backend selection.
Supports both Intel (x86_64) and Apple Silicon (arm64 / M-series) Macs:
- macOS 14.2+ with CAVA >= 1.0.0: native CoreAudio Process Tap (`coreaudio` / `tap`)
- macOS < 14.2 or virtual loopback setups: PortAudio (`portaudio` / BlackHole / Background Music)
"""

from __future__ import annotations

import json
import logging
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from termusic.platform import find_binary, get_arch, get_macos_version, parse_version_tuple

logger = logging.getLogger(__name__)

_LOOPBACK_KEYWORDS = ("blackhole", "background music", "soundflower", "loopback")


@dataclass
class MacOSAudioStream:
    """Represents the resolved macOS CAVA capture target for HUD & CavaManager."""

    object_serial: str
    node_id: str
    application_name: str
    state: str
    pid: Optional[int]
    method: str  # "coreaudio" | "portaudio"
    source: str  # "tap" | "BlackHole 2ch" | "auto"
    device_name: str
    arch: str
    backend: str = "CoreAudio"


class MacOSAudioResolver:
    """Inspects macOS audio hardware, CAVA version, and OS capabilities."""

    def __init__(self):
        self._cached_devices: List[Dict[str, Any]] = []
        self._last_device_scan = 0.0
        self._cached_cava_version: Optional[Tuple[int, int, int]] = None

    def get_cava_version(self) -> Tuple[int, int, int]:
        """Query `cava -v` and return (major, minor, patch)."""
        if self._cached_cava_version is not None:
            return self._cached_cava_version
        cava_bin = find_binary("cava")
        if not cava_bin:
            return (0, 0, 0)
        try:
            out = subprocess.check_output(
                [cava_bin, "-v"],
                stderr=subprocess.STDOUT,
                timeout=1.5,
            ).decode("utf-8", errors="ignore")
            for token in out.split():
                if any(ch.isdigit() for ch in token) and "." in token:
                    self._cached_cava_version = parse_version_tuple(token.lstrip("v"))
                    return self._cached_cava_version
        except Exception as e:
            logger.debug("Failed reading cava version: %s", e)
        self._cached_cava_version = (0, 0, 0)
        return self._cached_cava_version

    def list_audio_devices(self, cache_ttl: float = 5.0) -> List[Dict[str, Any]]:
        """Query macOS audio devices via `system_profiler SPAudioDataType -json`."""
        now = time.time()
        if self._cached_devices and (now - self._last_device_scan) < cache_ttl:
            return self._cached_devices

        try:
            out = subprocess.check_output(
                ["system_profiler", "SPAudioDataType", "-json"],
                stderr=subprocess.DEVNULL,
                timeout=3.0,
            ).decode("utf-8", errors="ignore")
            parsed = json.loads(out)
            items = parsed.get("SPAudioDataType", [])
            devices: List[Dict[str, Any]] = []
            for section in items:
                for dev in section.get("_items", []):
                    if isinstance(dev, dict):
                        devices.append(dev)
            self._cached_devices = devices
            self._last_device_scan = now
            return devices
        except Exception as e:
            logger.debug("system_profiler SPAudioDataType failed: %s", e)
            return self._cached_devices

    @staticmethod
    def find_loopback_device(devices: List[Dict[str, Any]]) -> Optional[str]:
        """Find an installed virtual loopback input device (e.g. BlackHole 2ch)."""
        for dev in devices:
            name = str(dev.get("_name") or "")
            has_input = bool(dev.get("coreaudio_device_input"))
            if has_input and any(k in name.lower() for k in _LOOPBACK_KEYWORDS):
                return name
        return None

    @staticmethod
    def find_default_output_device(devices: List[Dict[str, Any]]) -> str:
        """Return the active default output device name if present."""
        for dev in devices:
            if dev.get("coreaudio_default_audio_output_device") == "spaudio_yes":
                return str(dev.get("_name") or "Default Output")
        return "Default Output"

    def resolve_stream_for_player(
        self,
        player_source: str,
        player_pid: Optional[int],
        bus_name: str,
        macos_version: Optional[Tuple[int, int, int]] = None,
        cava_version: Optional[Tuple[int, int, int]] = None,
        devices: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[Optional[MacOSAudioStream], Optional[str]]:
        """
        Determine the optimal CAVA input method/source on macOS (Intel & M-series).
        Returns (MacOSAudioStream, optional_diagnostic_note).
        """
        if not find_binary("cava"):
            return None, "cava binary not found (install with: brew install cava)"

        os_ver = macos_version if macos_version is not None else get_macos_version()
        cava_ver = cava_version if cava_version is not None else self.get_cava_version()
        dev_list = devices if devices is not None else self.list_audio_devices()
        arch = get_arch()

        loopback = self.find_loopback_device(dev_list)
        default_out = self.find_default_output_device(dev_list)

        # If a loopback device is explicitly part of the active output (e.g. Multi-Output Device),
        # or if macOS < 14.2 / CAVA < 1.0.0, prefer PortAudio with that loopback device.
        if loopback and (loopback.lower() in default_out.lower() or os_ver < (14, 2, 0) or cava_ver < (1, 0, 0)):
            return (
                MacOSAudioStream(
                    object_serial=loopback,
                    node_id=arch,
                    application_name=player_source,
                    state="running",
                    pid=player_pid,
                    method="portaudio",
                    source=loopback,
                    device_name=loopback,
                    arch=arch,
                    backend="PortAudio",
                ),
                None,
            )

        # macOS 14.2+ + CAVA 1.0.0+: native CoreAudio tap (no BlackHole required)
        if os_ver >= (14, 2, 0) and cava_ver >= (1, 0, 0):
            return (
                MacOSAudioStream(
                    object_serial="tap",
                    node_id=arch,
                    application_name=player_source,
                    state="running",
                    pid=player_pid,
                    method="coreaudio",
                    source="tap",
                    device_name=default_out,
                    arch=arch,
                    backend="CoreAudio",
                ),
                None,
            )

        # Older macOS (e.g. Intel Macs on Monterey/Ventura) without BlackHole
        if loopback:
            return (
                MacOSAudioStream(
                    object_serial=loopback,
                    node_id=arch,
                    application_name=player_source,
                    state="running",
                    pid=player_pid,
                    method="portaudio",
                    source=loopback,
                    device_name=loopback,
                    arch=arch,
                    backend="PortAudio",
                ),
                None,
            )

        return (
            MacOSAudioStream(
                object_serial="auto",
                node_id=arch,
                application_name=player_source,
                state="running",
                pid=player_pid,
                method="portaudio",
                source="auto",
                device_name=default_out,
                arch=arch,
                backend="PortAudio",
            ),
            "No virtual loopback found; install blackhole-2ch or upgrade to macOS 14.2+.",
        )
