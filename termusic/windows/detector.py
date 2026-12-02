"""
Automatic media session discovery for Spotify, Apple Music, and YouTube Music on Windows 10/11
via Windows SMTC (WinRT GlobalSystemMediaTransportControlsSessionManager).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Dict, List, Optional

try:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as WinRTSessionManager,
    )
    from winrt.windows.storage.streams import DataReader
except ImportError:  # pragma: no cover - non-Windows or Python <3.11 without PyWinRT
    WinRTSessionManager = None  # type: ignore[assignment]
    DataReader = None  # type: ignore[assignment]

from termusic.artwork.fetcher import cache_artwork_bytes, cache_base64_artwork
from termusic.config import ARTWORK_CACHE_DIR
from termusic.mpris.player import PlayerState, TrackMetadata
from termusic.windows.player import WindowsController, _run_ps

logger = logging.getLogger(__name__)

_BROWSER_APP_IDS = (
    "chrome",
    "msedge",
    "edge",
    "firefox",
    "brave",
    "opera",
    "vivaldi",
    "zen",
    "arc",
    "waterfox",
    "floorp",
)


def timespan_to_seconds(ts: Any) -> float:
    """Convert WinRT TimeSpan (timedelta, ticks int, or .duration object) to seconds."""
    if ts is None:
        return 0.0
    if hasattr(ts, "total_seconds"):
        try:
            return max(0.0, float(ts.total_seconds()))
        except Exception:
            return 0.0
    if hasattr(ts, "duration"):
        try:
            return max(0.0, float(ts.duration) / 10_000_000.0)
        except Exception:
            return 0.0
    try:
        return max(0.0, float(ts) / 10_000_000.0)
    except (TypeError, ValueError):
        return 0.0


class WindowsPlayerDetector:
    """Discovers and tracks Spotify, Apple Music, and YouTube Music sessions on Windows."""

    def __init__(self, controller: Optional[WindowsController] = None):
        self.controller = controller or WindowsController()
        self._known_players: Dict[str, PlayerState] = {}
        self._active_bus: Optional[str] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thumb_cache: Dict[str, str] = {}

    def _run_async(self, coro):
        if self._loop is None or self._loop.is_closed():
            self._loop = asyncio.new_event_loop()
        return self._loop.run_until_complete(coro)

    @staticmethod
    def identify_music_source(app_id: str, title: str = "", album: str = "") -> Optional[str]:
        """
        Classify a Windows SMTC SourceAppUserModelId into:
        'Spotify', 'Apple Music', 'YouTube Music', or None.
        """
        lower_id = (app_id or "").lower()
        lower_title = (title or "").lower()

        if "spotify" in lower_id:
            return "Spotify"

        if "applemusic" in lower_id or "apple.music" in lower_id or "itunes" in lower_id:
            return "Apple Music"

        if "youtube-music" in lower_id or "youtubemusic" in lower_id or "pear" in lower_id or "ytmdesktop" in lower_id:
            return "YouTube Music"

        if any(b in lower_id for b in _BROWSER_APP_IDS):
            if bool((album or "").strip()) or "youtube music" in lower_title or "music.youtube.com" in lower_title:
                return "YouTube Music"
            return None

        return None

    async def _read_thumbnail_bytes(self, thumb_ref: Any) -> Optional[bytes]:
        if thumb_ref is None or DataReader is None:
            return None
        stream = await thumb_ref.open_read_async()
        if stream is None or getattr(stream, "size", 0) <= 0:
            return None
        size = int(stream.size)
        reader = DataReader(stream.get_input_stream_at(0))
        await reader.load_async(size)
        try:
            buf = reader.read_buffer(size)
            return bytes(buf)
        except Exception:
            return bytes(reader.read_byte() for _ in range(size))

    async def _poll_winrt_sessions(self) -> List[Dict[str, Any]]:
        if WinRTSessionManager is None:
            return []
        manager = await WinRTSessionManager.request_async()
        sessions = list(manager.get_sessions() or [])
        results: List[Dict[str, Any]] = []

        for session in sessions:
            app_id = str(session.source_app_user_model_id or "")
            info = session.get_playback_info()
            status_code = int(getattr(info, "playback_status", 0) or 0) if info else 0

            props = await session.try_get_media_properties_async()
            if props is None:
                continue

            title = str(getattr(props, "title", "") or "").strip()
            artist = str(getattr(props, "artist", "") or "").strip()
            album = str(getattr(props, "album_title", "") or "").strip()

            timeline = session.get_timeline_properties()
            position_sec = timespan_to_seconds(getattr(timeline, "position", None)) if timeline else 0.0
            end_sec = timespan_to_seconds(getattr(timeline, "end_time", None)) if timeline else 0.0
            start_sec = timespan_to_seconds(getattr(timeline, "start_time", None)) if timeline else 0.0
            duration_sec = max(0.0, end_sec - start_sec) if end_sec > start_sec else end_sec

            track_cache_key = f"{app_id}:{title}:{artist}:{album}"
            art_url = self._thumb_cache.get(track_cache_key, "")
            if not art_url and getattr(props, "thumbnail", None) is not None:
                try:
                    raw = await self._read_thumbnail_bytes(props.thumbnail)
                    if raw:
                        art_url = cache_artwork_bytes(raw, cache_dir=ARTWORK_CACHE_DIR, prefix="win")
                        if art_url:
                            self._thumb_cache[track_cache_key] = art_url
                except Exception as e:
                    logger.debug("WinRT thumbnail read failed: %s", e)

            controls = getattr(info, "controls", None) if info else None
            can_seek = bool(getattr(controls, "is_playback_position_enabled", False)) if controls else (duration_sec > 0)

            results.append(
                {
                    "app_id": app_id,
                    "status_code": status_code,
                    "title": title,
                    "artist": artist,
                    "album": album,
                    "position_sec": position_sec,
                    "duration_sec": duration_sec,
                    "art_url": art_url,
                    "can_seek": can_seek,
                }
            )

        return results

    def _poll_powershell_sessions(self) -> List[Dict[str, Any]]:
        """Fallback SMTC query via built-in PowerShell when PyWinRT isn't installed (e.g. Python 3.10)."""
        script = r"""
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime] | Out-Null
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$items = @()
foreach ($s in $mgr.GetSessions()) {
  $info = $s.GetPlaybackInfo()
  $props = Await ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
  if (-not $props) { continue }
  $tl = $s.GetTimelineProperties()
  $thumbB64 = $null
  if ($props.Thumbnail) {
    try {
      $st = Await ($props.Thumbnail.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
      if ($st -and $st.Size -gt 0) {
        $rd = [Windows.Storage.Streams.DataReader]::new($st.GetInputStreamAt(0))
        Await ($rd.LoadAsync($st.Size)) ([UInt32]) | Out-Null
        $bytes = New-Object Byte[] $st.Size
        $rd.ReadBytes($bytes)
        $thumbB64 = [Convert]::ToBase64String($bytes)
      }
    } catch {}
  }
  $items += [PSCustomObject]@{
    app_id = $s.SourceAppUserModelId
    status_code = [int]$info.PlaybackStatus
    title = $props.Title
    artist = $props.Artist
    album = $props.AlbumTitle
    position_sec = if ($tl) { $tl.Position.TotalSeconds } else { 0 }
    duration_sec = if ($tl) { [Math]::Max(0, $tl.EndTime.TotalSeconds - $tl.StartTime.TotalSeconds) } else { 0 }
    thumbnail_b64 = $thumbB64
  }
}
$items | ConvertTo-Json -Compress -Depth 3
"""
        raw = _run_ps(script, timeout=3.0)
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except Exception:
            return []
        if isinstance(parsed, dict):
            parsed = [parsed]
        if not isinstance(parsed, list):
            return []

        results: List[Dict[str, Any]] = []
        for item in parsed:
            if not isinstance(item, dict):
                continue
            art_url = ""
            if item.get("thumbnail_b64"):
                art_url = cache_base64_artwork(str(item["thumbnail_b64"]), cache_dir=ARTWORK_CACHE_DIR, prefix="win")
            results.append(
                {
                    "app_id": str(item.get("app_id") or ""),
                    "status_code": int(item.get("status_code") or 0),
                    "title": str(item.get("title") or "").strip(),
                    "artist": str(item.get("artist") or "").strip(),
                    "album": str(item.get("album") or "").strip(),
                    "position_sec": float(item.get("position_sec") or 0.0),
                    "duration_sec": float(item.get("duration_sec") or 0.0),
                    "art_url": art_url,
                    "can_seek": float(item.get("duration_sec") or 0.0) > 0,
                }
            )
        return results

    def build_player_state(self, session_dict: Dict[str, Any]) -> Optional[PlayerState]:
        """Convert a normalized Windows SMTC session dictionary into a PlayerState."""
        app_id = str(session_dict.get("app_id") or "")
        title = str(session_dict.get("title") or "").strip()
        album = str(session_dict.get("album") or "").strip()
        artist = str(session_dict.get("artist") or "").strip()

        source = self.identify_music_source(app_id=app_id, title=title, album=album)
        if not source:
            return None

        status_code = int(session_dict.get("status_code") or 0)
        # WinRT GlobalSystemMediaTransportControlsSessionPlaybackStatus: 4=Playing, 5=Paused
        if status_code == 4:
            status = "Playing"
        elif status_code == 5:
            status = "Paused"
        else:
            status = "Stopped"

        now = time.time()
        bus_name = f"windows:{app_id}"
        prev = self._known_players.get(bus_name)
        last_change = prev.last_status_change if prev else now
        if prev and prev.status != status:
            last_change = now

        meta = TrackMetadata(
            title=title or "No Track Playing",
            artist=artist or "Unknown Artist",
            album=album or "Single / Unknown Album",
            art_url=str(session_dict.get("art_url") or ""),
            track_id=f"{bus_name}:{title}:{artist}",
            length_sec=float(session_dict.get("duration_sec") or 0.0),
            source_name=source,
        )

        return PlayerState(
            bus_name=bus_name,
            source_name=source,
            pid=None,
            status=status,
            position_sec=float(session_dict.get("position_sec") or 0.0),
            last_position_update=now,
            metadata=meta,
            can_seek=bool(session_dict.get("can_seek", meta.length_sec > 0)),
            last_status_change=last_change,
        )

    def poll_players(self) -> Dict[str, PlayerState]:
        """Discover active Windows SMTC music players."""
        raw_sessions: List[Dict[str, Any]] = []
        if WinRTSessionManager is not None:
            try:
                raw_sessions = self._run_async(self._poll_winrt_sessions())
            except Exception as e:
                logger.debug("WinRT session poll failed: %s", e)
                raw_sessions = self._poll_powershell_sessions()
        else:
            raw_sessions = self._poll_powershell_sessions()

        active_found: Dict[str, PlayerState] = {}
        for item in raw_sessions:
            state = self.build_player_state(item)
            if state:
                active_found[state.bus_name] = state

        self._known_players = active_found
        return active_found

    def get_selected_player(self) -> Optional[PlayerState]:
        """Select active player using the same deterministic policy as Linux/macOS."""
        players = self.poll_players()
        if not players:
            self._active_bus = None
            return None

        playing = [p for p in players.values() if p.is_playing]
        if len(playing) == 1:
            self._active_bus = playing[0].bus_name
            return playing[0]

        if len(playing) > 1:
            playing.sort(key=lambda p: p.last_status_change, reverse=True)
            self._active_bus = playing[0].bus_name
            return playing[0]

        if self._active_bus and self._active_bus in players:
            return players[self._active_bus]

        all_players = sorted(players.values(), key=lambda p: p.last_status_change, reverse=True)
        if all_players:
            self._active_bus = all_players[0].bus_name
            return all_players[0]

        self._active_bus = None
        return None
