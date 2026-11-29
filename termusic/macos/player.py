"""
macOS playback controller supporting Spotify, Apple Music, and Now Playing
(via AppleScript / osascript and optional media-control / nowplaying-cli).
"""

from __future__ import annotations

import json
import logging
import subprocess
from typing import Optional

from termusic.platform import find_binary

logger = logging.getLogger(__name__)


def run_osascript(script: str, timeout: float = 1.5, language: Optional[str] = None) -> Optional[str]:
    """Execute an AppleScript or JXA snippet via osascript and return stdout, or None on error."""
    cmd = ["osascript"]
    if language:
        cmd.extend(["-l", language])
    cmd.extend(["-e", script])
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=timeout)
        return out.decode("utf-8", errors="ignore").strip()
    except Exception as e:
        logger.debug("osascript failed: %s", e)
        return None


class MacOSController:
    """Controls active macOS media players via AppleScript and/or media-control CLI."""

    def __init__(self):
        self._media_control_bin = find_binary("media-control")
        self._nowplaying_bin = find_binary("nowplaying-cli")
        self._media_control_uses_send: Optional[bool] = None

    def _detect_media_control_syntax(self) -> bool:
        """Return True if media-control CLI expects `send <CMD>`, False for direct subcommands."""
        if self._media_control_uses_send is not None:
            return self._media_control_uses_send
        if not self._media_control_bin:
            return False
        try:
            out = subprocess.check_output(
                [self._media_control_bin, "--help"],
                stderr=subprocess.STDOUT,
                timeout=1.0,
            ).decode("utf-8", errors="ignore")
            self._media_control_uses_send = "toggle-play-pause" not in out and "send" in out
        except Exception:
            self._media_control_uses_send = False
        return self._media_control_uses_send

    def _run_media_control(self, action: str, seek_target_sec: Optional[float] = None) -> bool:
        """Execute a transport action via media-control or nowplaying-cli."""
        if self._media_control_bin:
            uses_send = self._detect_media_control_syntax()
            if action == "seek" and seek_target_sec is not None:
                cmd = [self._media_control_bin, "seek", f"{max(0.0, seek_target_sec):.2f}"]
            elif uses_send:
                send_map = {
                    "play_pause": "kMRTogglePlayPause",
                    "next": "kMRNextTrack",
                    "previous": "kMRPreviousTrack",
                }
                cmd = [self._media_control_bin, "send", send_map[action]]
            else:
                sub_map = {
                    "play_pause": "toggle-play-pause",
                    "next": "next-track",
                    "previous": "previous-track",
                }
                cmd = [self._media_control_bin, sub_map[action]]
            try:
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1.5, check=True)
                return True
            except Exception as e:
                logger.debug("media-control %s failed: %s", action, e)

        if self._nowplaying_bin:
            if action == "seek" and seek_target_sec is not None:
                cmd = [self._nowplaying_bin, "seek", f"{max(0.0, seek_target_sec):.2f}"]
            else:
                np_map = {
                    "play_pause": "togglePlayPause",
                    "next": "next",
                    "previous": "previous",
                }
                cmd = [self._nowplaying_bin, np_map[action]]
            try:
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1.5, check=True)
                return True
            except Exception as e:
                logger.debug("nowplaying-cli %s failed: %s", action, e)

        return False

    def _get_mediaremote_position(self) -> Optional[float]:
        """Query current elapsedTime in seconds from media-control if available."""
        if not self._media_control_bin:
            return None
        try:
            out = subprocess.check_output(
                [self._media_control_bin, "get", "--no-artwork"],
                stderr=subprocess.DEVNULL,
                timeout=1.5,
            ).decode("utf-8", errors="ignore").strip()
            if not out or out == "null":
                return None
            data = json.loads(out)
            if isinstance(data, dict) and data.get("elapsedTime") is not None:
                return float(data["elapsedTime"])
        except Exception:
            pass
        return None

    @staticmethod
    def _osascript_app_name(bus_name: str) -> Optional[str]:
        if bus_name == "macos:spotify":
            return "Spotify"
        if bus_name == "macos:music":
            return "Music"
        return None

    def play_pause(self, bus_name: str):
        app = self._osascript_app_name(bus_name)
        if app:
            run_osascript(f'if application "{app}" is running then tell application "{app}" to playpause')
            return
        self._run_media_control("play_pause")

    def next(self, bus_name: str):
        app = self._osascript_app_name(bus_name)
        if app:
            run_osascript(f'if application "{app}" is running then tell application "{app}" to next track')
            return
        self._run_media_control("next")

    def previous(self, bus_name: str):
        app = self._osascript_app_name(bus_name)
        if app:
            run_osascript(f'if application "{app}" is running then tell application "{app}" to previous track')
            return
        self._run_media_control("previous")

    def seek(self, bus_name: str, offset_seconds: float, current_pos: Optional[float] = None):
        """Seek relative to current playback position (+5s / -5s)."""
        app = self._osascript_app_name(bus_name)
        if app:
            delta = float(offset_seconds)
            script = (
                f'if application "{app}" is running then\n'
                f'  tell application "{app}"\n'
                f'    set newPos to (player position) + ({delta})\n'
                f'    if newPos < 0 then set newPos to 0\n'
                f'    set player position to newPos\n'
                f'  end tell\n'
                f'end if'
            )
            run_osascript(script)
            return

        base_pos = current_pos if current_pos is not None else self._get_mediaremote_position()
        if base_pos is not None:
            self._run_media_control("seek", seek_target_sec=max(0.0, base_pos + float(offset_seconds)))
