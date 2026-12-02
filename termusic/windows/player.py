"""
Windows playback controller using WinRT GlobalSystemMediaTransportControlsSession
(via PyWinRT `winrt-Windows.Media.Control` with PowerShell WinRT fallback).
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
from typing import Optional

try:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as WinRTSessionManager,
    )
except ImportError:  # pragma: no cover - non-Windows or Python <3.11 without PyWinRT
    WinRTSessionManager = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)


def _run_ps(script: str, timeout: float = 2.5) -> Optional[str]:
    """Execute a short PowerShell script on Windows without flashing a console window."""
    kwargs = {"stderr": subprocess.DEVNULL, "timeout": timeout}
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if creationflags:
        kwargs["creationflags"] = creationflags
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
            **kwargs,
        )
        return out.decode("utf-8", errors="ignore").strip()
    except Exception as e:
        logger.debug("PowerShell SMTC command failed: %s", e)
        return None


class WindowsController:
    """Controls active Windows SMTC media players (Spotify, Apple Music, Browser YouTube Music)."""

    def __init__(self):
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def _run_async(self, coro):
        if self._loop is None or self._loop.is_closed():
            self._loop = asyncio.new_event_loop()
        return self._loop.run_until_complete(coro)

    @staticmethod
    def _extract_app_id(bus_name: str) -> str:
        if bus_name.startswith("windows:"):
            return bus_name[len("windows:") :]
        return bus_name

    async def _winrt_action(self, app_id: str, action: str, target_ticks: Optional[int] = None) -> bool:
        if WinRTSessionManager is None:
            return False
        manager = await WinRTSessionManager.request_async()
        sessions = list(manager.get_sessions() or [])
        target_session = None
        for s in sessions:
            if (s.source_app_user_model_id or "").lower() == app_id.lower():
                target_session = s
                break
        if target_session is None:
            target_session = manager.get_current_session()
        if target_session is None:
            return False

        if action == "play_pause":
            return bool(await target_session.try_toggle_play_pause_async())
        if action == "next":
            return bool(await target_session.try_skip_next_async())
        if action == "previous":
            return bool(await target_session.try_skip_previous_async())
        if action == "seek" and target_ticks is not None:
            return bool(await target_session.try_change_playback_position_async(max(0, int(target_ticks))))
        return False

    def _ps_action(self, app_id: str, action: str, target_ticks: Optional[int] = None):
        safe_id = app_id.replace("'", "''")
        if action == "play_pause":
            call = "$s.TryTogglePlayPauseAsync()"
        elif action == "next":
            call = "$s.TrySkipNextAsync()"
        elif action == "previous":
            call = "$s.TrySkipPreviousAsync()"
        elif action == "seek" and target_ticks is not None:
            call = f"$s.TryChangePlaybackPositionAsync([int64]{max(0, int(target_ticks))})"
        else:
            return

        script = f"""
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime] | Out-Null
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' }})[0]
function Await($op, $type) {{ $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }}
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$s = ($mgr.GetSessions() | Where-Object {{ $_.SourceAppUserModelId -eq '{safe_id}' }} | Select-Object -First 1)
if (-not $s) {{ $s = $mgr.GetCurrentSession() }}
if ($s) {{ Await ({call}) ([bool]) | Out-Null }}
"""
        _run_ps(script)

    def _dispatch(self, bus_name: str, action: str, target_ticks: Optional[int] = None):
        app_id = self._extract_app_id(bus_name)
        if WinRTSessionManager is not None:
            try:
                self._run_async(self._winrt_action(app_id, action, target_ticks=target_ticks))
                return
            except Exception as e:
                logger.debug("WinRT %s failed: %s", action, e)
        self._ps_action(app_id, action, target_ticks=target_ticks)

    def play_pause(self, bus_name: str):
        self._dispatch(bus_name, "play_pause")

    def next(self, bus_name: str):
        self._dispatch(bus_name, "next")

    def previous(self, bus_name: str):
        self._dispatch(bus_name, "previous")

    def seek(self, bus_name: str, offset_seconds: float, current_pos: Optional[float] = None):
        """Seek relative to current_pos using WinRT 100-nanosecond ticks."""
        base = current_pos if current_pos is not None else 0.0
        target_sec = max(0.0, float(base) + float(offset_seconds))
        target_ticks = int(target_sec * 10_000_000)
        self._dispatch(bus_name, "seek", target_ticks=target_ticks)
