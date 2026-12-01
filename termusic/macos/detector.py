"""
Automatic discovery engine for Spotify, Apple Music, and YouTube Music on macOS.
Works on both Intel (x86_64) and Apple Silicon (arm64 / M-series) Macs.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import subprocess
import time
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from termusic.config import ARTWORK_CACHE_DIR
from termusic.macos.player import MacOSController, run_osascript
from termusic.mpris.player import PlayerState, TrackMetadata
from termusic.platform import find_binary

logger = logging.getLogger(__name__)

_BROWSER_BUNDLES = (
    "chrome",
    "brave",
    "safari",
    "firefox",
    "thebrowser",  # Arc
    "edgemac",
    "edge",
    "vivaldi",
    "opera",
    "zen",
)

_CHROMIUM_APPLESCRIPT_APPS = (
    "Google Chrome",
    "Brave Browser",
    "Arc",
    "Microsoft Edge",
    "Vivaldi",
)


def _parse_iso_timestamp(ts: Optional[str]) -> Optional[float]:
    """Parse an ISO-8601 timestamp string into Unix epoch seconds."""
    if not ts or not isinstance(ts, str):
        return None
    try:
        cleaned = ts.strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def _cache_base64_artwork(b64_data: str) -> str:
    """Decode base64 artwork bytes into ARTWORK_CACHE_DIR and return a file:// URL."""
    if not b64_data or not isinstance(b64_data, str):
        return ""
    try:
        cleaned = b64_data.strip()
        if cleaned.startswith("data:") and ";base64," in cleaned:
            cleaned = cleaned.split(";base64,", 1)[1]
        cleaned = "".join(cleaned.split())
        if not cleaned:
            return ""
        cleaned += "=" * (-len(cleaned) % 4)
        raw = base64.b64decode(cleaned)
        if not raw or len(raw) < 32:
            return ""
        # Validate image bytes before caching so corrupt payloads never block fallback
        with Image.open(BytesIO(raw)) as img:
            img.verify()
        digest = hashlib.sha256(raw).hexdigest()[:24]
        out_path = ARTWORK_CACHE_DIR / f"macos_{digest}.bin"
        if not out_path.exists() or out_path.stat().st_size == 0:
            out_path.write_bytes(raw)
        return f"file://{out_path}"
    except Exception as e:
        logger.debug("Failed decoding macOS artworkData: %s", e)
        return ""


class MacOSPlayerDetector:
    """Discovers and tracks Spotify, Apple Music, and YouTube Music sessions on macOS."""

    def __init__(self, controller: Optional[MacOSController] = None):
        self.controller = controller or MacOSController()
        self._known_players: Dict[str, PlayerState] = {}
        self._active_bus: Optional[str] = None
        self._media_control_bin = find_binary("media-control")
        self._nowplaying_bin = find_binary("nowplaying-cli")
        self._last_music_art_key: Optional[str] = None
        self._last_music_art_url: str = ""

    def _list_running_processes(self) -> Dict[str, int]:
        """Return mapping of executable basename -> PID via `ps` (never launches apps)."""
        procs: Dict[str, int] = {}
        try:
            out = subprocess.check_output(
                ["ps", "-Ao", "pid=,comm="],
                stderr=subprocess.DEVNULL,
                timeout=1.0,
            ).decode("utf-8", errors="ignore")
            for line in out.splitlines():
                parts = line.strip().split(None, 1)
                if len(parts) != 2:
                    continue
                try:
                    pid = int(parts[0])
                except ValueError:
                    continue
                exe = os.path.basename(parts[1].strip())
                if exe and exe not in procs:
                    procs[exe] = pid
        except Exception:
            pass
        return procs

    def _find_youtube_music_tab(self, running_procs: Dict[str, int]) -> Optional[Tuple[str, str, Optional[int]]]:
        """
        Inspect already-running macOS browsers for a music.youtube.com tab.
        Returns (browser_name, tab_title, pid) or None.
        """
        for app_name in _CHROMIUM_APPLESCRIPT_APPS:
            if app_name not in running_procs:
                continue
            script = (
                f'tell application "{app_name}"\n'
                f'  repeat with w in windows\n'
                f'    repeat with t in tabs of w\n'
                f'      if (URL of t) contains "music.youtube.com" then\n'
                f'        return (title of t)\n'
                f'      end if\n'
                f'    end repeat\n'
                f'  end repeat\n'
                f'end tell\n'
                f'return ""'
            )
            title = run_osascript(script, timeout=1.0)
            if title is not None and title != "":
                return app_name, title, running_procs.get(app_name)

        if "Safari" in running_procs:
            script = (
                'tell application "Safari"\n'
                '  repeat with w in windows\n'
                '    repeat with t in tabs of w\n'
                '      if (URL of t) contains "music.youtube.com" then\n'
                '        return (name of t)\n'
                '      end if\n'
                '    end repeat\n'
                '  end repeat\n'
                'end tell\n'
                'return ""'
            )
            title = run_osascript(script, timeout=1.0)
            if title is not None and title != "":
                return "Safari", title, running_procs.get("Safari")

        return None

    def identify_music_source(
        self,
        bundle_id: str,
        title: str = "",
        has_ytm_browser_tab: bool = False,
        album: str = "",
    ) -> Optional[str]:
        """
        Classify a macOS Now Playing bundleIdentifier into:
        'Spotify', 'Apple Music', 'YouTube Music', or None.
        """
        lower_id = (bundle_id or "").lower()
        lower_title = (title or "").lower()

        if "spotify" in lower_id:
            return "Spotify"

        if "apple.music" in lower_id or "itunes" in lower_id:
            return "Apple Music"

        if "youtube-music" in lower_id or "youtubemusic" in lower_id or "ytmdesktop" in lower_id:
            return "YouTube Music"

        if any(b in lower_id for b in _BROWSER_BUNDLES):
            if (
                has_ytm_browser_tab
                or "youtube music" in lower_title
                or "music.youtube.com" in lower_title
                or bool((album or "").strip())
            ):
                return "YouTube Music"
            return None

        return None

    def _poll_media_control(self, running_procs: Dict[str, int]) -> Optional[PlayerState]:
        """Query `media-control get` JSON if installed."""
        if not self._media_control_bin:
            return None
        try:
            out = subprocess.check_output(
                [self._media_control_bin, "get"],
                stderr=subprocess.DEVNULL,
                timeout=1.5,
            ).decode("utf-8", errors="ignore").strip()
            if not out or out == "null":
                return None
            data = json.loads(out)
        except Exception as e:
            logger.debug("media-control get failed: %s", e)
            return None

        if not isinstance(data, dict):
            return None

        bundle_id = str(data.get("bundleIdentifier") or "")
        title = str(data.get("title") or "").strip()
        album = str(data.get("album") or "").strip()
        is_browser = any(b in bundle_id.lower() for b in _BROWSER_BUNDLES)
        ytm_tab = self._find_youtube_music_tab(running_procs) if is_browser else None

        source = self.identify_music_source(
            bundle_id=bundle_id,
            title=title,
            has_ytm_browser_tab=ytm_tab is not None,
            album=album,
        )
        if not source:
            return None

        return self.parse_media_control_dict(data, source_name=source, ytm_tab=ytm_tab, running_procs=running_procs)

    def _poll_nowplaying_cli(self, running_procs: Dict[str, int]) -> Optional[PlayerState]:
        """Fallback Now Playing query via `nowplaying-cli` when `media-control` is unavailable."""
        if not self._nowplaying_bin:
            return None
        ytm_tab = self._find_youtube_music_tab(running_procs)
        has_firefox = "firefox" in running_procs or "zen" in running_procs
        if not ytm_tab and not has_firefox:
            return None
        try:
            out = subprocess.check_output(
                [self._nowplaying_bin, "get", "title", "artist", "album", "duration", "elapsedTime", "playbackRate"],
                stderr=subprocess.DEVNULL,
                timeout=1.5,
            ).decode("utf-8", errors="ignore")
        except Exception as e:
            logger.debug("nowplaying-cli get failed: %s", e)
            return None

        lines = [line.strip() for line in out.splitlines()]
        if len(lines) < 6:
            return None

        def _clean(val: str) -> str:
            return "" if val in ("null", "(null)", "nil", "") else val

        title = _clean(lines[0])
        artist = _clean(lines[1])
        album = _clean(lines[2])
        if not title:
            return None

        if not ytm_tab and not album and "youtube music" not in title.lower():
            return None

        data: Dict[str, Any] = {
            "bundleIdentifier": "org.mozilla.firefox" if has_firefox else "browser",
            "title": title,
            "artist": artist,
            "album": album,
            "duration": _clean(lines[3]) or 0.0,
            "elapsedTime": _clean(lines[4]) or 0.0,
            "playbackRate": _clean(lines[5]) or 0.0,
        }
        return self.parse_media_control_dict(data, source_name="YouTube Music", ytm_tab=ytm_tab, running_procs=running_procs)

    def parse_media_control_dict(
        self,
        data: Dict[str, Any],
        source_name: str,
        ytm_tab: Optional[Tuple[str, str, Optional[int]]] = None,
        running_procs: Optional[Dict[str, int]] = None,
    ) -> PlayerState:
        """Convert a `media-control get` JSON payload into a PlayerState."""
        now = time.time()
        bundle_id = str(data.get("bundleIdentifier") or source_name.lower())
        title = str(data.get("title") or "").strip() or "No Track Playing"
        artist = str(data.get("artist") or "").strip() or "Unknown Artist"
        album = str(data.get("album") or "").strip() or "Single / Unknown Album"

        try:
            duration = float(data.get("duration") or 0.0)
        except (TypeError, ValueError):
            duration = 0.0

        try:
            elapsed = float(data.get("elapsedTime") or 0.0)
        except (TypeError, ValueError):
            elapsed = 0.0

        playing_flag = data.get("playing")
        rate = data.get("playbackRate")
        if playing_flag is not None:
            is_playing = bool(playing_flag)
        elif rate is not None:
            try:
                is_playing = float(rate) > 0.0
            except (TypeError, ValueError):
                is_playing = False
        else:
            is_playing = False

        status = "Playing" if is_playing else "Paused"

        # Compensate elapsedTime by timestamp delta when actively playing
        ts = _parse_iso_timestamp(data.get("timestamp"))
        if is_playing and ts is not None and now >= ts:
            elapsed = elapsed + (now - ts)
            if duration > 0:
                elapsed = min(elapsed, duration)

        art_url = ""
        if data.get("artworkData"):
            art_url = _cache_base64_artwork(str(data["artworkData"]))

        pid = data.get("processIdentifier")
        if isinstance(pid, str) and pid.isdigit():
            pid = int(pid)
        elif not isinstance(pid, int):
            pid = ytm_tab[2] if ytm_tab else None
            if pid is None and running_procs:
                if source_name == "Spotify":
                    pid = running_procs.get("Spotify")
                elif source_name == "Apple Music":
                    pid = running_procs.get("Music")

        if source_name == "Spotify":
            bus_name = "macos:spotify"
        elif source_name == "Apple Music":
            bus_name = "macos:music"
        else:
            bus_name = f"macos:mediaremote:{bundle_id}"

        track_id = f"{bus_name}:{title}:{artist}"
        meta = TrackMetadata(
            title=title,
            artist=artist,
            album=album,
            art_url=art_url,
            track_id=track_id,
            length_sec=duration,
            source_name=source_name,
        )

        prev = self._known_players.get(bus_name)
        last_change = prev.last_status_change if prev else now
        if prev and prev.status != status:
            last_change = now

        return PlayerState(
            bus_name=bus_name,
            source_name=source_name,
            pid=pid,
            status=status,
            position_sec=elapsed,
            last_position_update=now,
            metadata=meta,
            can_seek=duration > 0,
            last_status_change=last_change,
        )

    def _poll_spotify_applescript(self, pid: Optional[int]) -> Optional[PlayerState]:
        """Query Spotify.app directly via AppleScript (zero external deps)."""
        script = """
if application "Spotify" is running then
  tell application "Spotify"
    set st to (player state as string)
    if st is "stopped" then return ""
    set trName to name of current track
    set trArtist to artist of current track
    set trAlbum to album of current track
    set trArt to artwork url of current track
    set trDur to duration of current track
    set trPos to player position
    set trId to id of current track
    return st & tab & trName & tab & trArtist & tab & trAlbum & tab & trArt & tab & trDur & tab & trPos & tab & trId
  end tell
end if
return ""
"""
        raw = run_osascript(script, timeout=1.5)
        if not raw:
            return None

        parts = raw.split("\t")
        if len(parts) < 8:
            return None

        st_raw, title, artist, album, art_url, dur_ms_s, pos_s, track_id = parts[:8]
        status = "Playing" if st_raw.strip().lower() == "playing" else "Paused"
        try:
            # Spotify macOS AppleScript returns track duration in milliseconds
            length_sec = float(dur_ms_s) / 1000.0
        except ValueError:
            length_sec = 0.0
        try:
            pos_sec = float(pos_s)
        except ValueError:
            pos_sec = 0.0

        now = time.time()
        bus_name = "macos:spotify"
        prev = self._known_players.get(bus_name)
        last_change = prev.last_status_change if prev else now
        if prev and prev.status != status:
            last_change = now

        meta = TrackMetadata(
            title=title.strip() or "No Track Playing",
            artist=artist.strip() or "Unknown Artist",
            album=album.strip() or "Single / Unknown Album",
            art_url=art_url.strip(),
            track_id=track_id.strip() or f"{bus_name}:{title}:{artist}",
            length_sec=length_sec,
            source_name="Spotify",
        )
        return PlayerState(
            bus_name=bus_name,
            source_name="Spotify",
            pid=pid,
            status=status,
            position_sec=pos_sec,
            last_position_update=now,
            metadata=meta,
            can_seek=True,
            last_status_change=last_change,
        )

    def _extract_music_app_artwork(self, track_key: str) -> str:
        """Write Apple Music's embedded artwork bytes to cache once per track."""
        if track_key == self._last_music_art_key and self._last_music_art_url:
            return self._last_music_art_url

        out_hash = hashlib.sha256(track_key.encode("utf-8")).hexdigest()[:24]
        out_path = ARTWORK_CACHE_DIR / f"macos_music_{out_hash}.bin"
        if out_path.exists() and out_path.stat().st_size > 32:
            try:
                with Image.open(out_path) as img:
                    img.verify()
                self._last_music_art_key = track_key
                self._last_music_art_url = f"file://{out_path}"
                return self._last_music_art_url
            except Exception:
                out_path.unlink(missing_ok=True)

        posix_out = str(out_path).replace('"', '\\"')
        script = f"""
if application "Music" is running then
  tell application "Music"
    if (count of artworks of current track) > 0 then
      set artData to raw data of artwork 1 of current track
      set fh to missing value
      try
        set fh to open for access (POSIX file "{posix_out}") with write permission
        set eof of fh to 0
        write artData to fh
        close access fh
        return "ok"
      on error
        if fh is not missing value then
          try
            close access fh
          end try
        end if
      end try
    end if
  end tell
end if
return ""
"""
        res = run_osascript(script, timeout=2.0)
        if res == "ok" and out_path.exists() and out_path.stat().st_size > 32:
            try:
                with Image.open(out_path) as img:
                    img.verify()
                self._last_music_art_key = track_key
                self._last_music_art_url = f"file://{out_path}"
                return self._last_music_art_url
            except Exception:
                out_path.unlink(missing_ok=True)

        self._last_music_art_key = track_key
        self._last_music_art_url = ""
        return ""

    def _poll_music_applescript(self, pid: Optional[int], skip_art: bool = False) -> Optional[PlayerState]:
        """Query Music.app (Apple Music) directly via AppleScript."""
        script = """
if application "Music" is running then
  tell application "Music"
    set st to (player state as string)
    if st is "stopped" then return ""
    set trName to name of current track
    set trArtist to artist of current track
    set trAlbum to album of current track
    set trDur to duration of current track
    set trPos to player position
    set trId to database ID of current track
    return st & tab & trName & tab & trArtist & tab & trAlbum & tab & trDur & tab & trPos & tab & trId
  end tell
end if
return ""
"""
        raw = run_osascript(script, timeout=1.5)
        if not raw:
            return None

        parts = raw.split("\t")
        if len(parts) < 7:
            return None

        st_raw, title, artist, album, dur_s, pos_s, track_id = parts[:7]
        status = "Playing" if st_raw.strip().lower() == "playing" else "Paused"
        try:
            length_sec = float(dur_s)
        except ValueError:
            length_sec = 0.0
        try:
            pos_sec = float(pos_s)
        except ValueError:
            pos_sec = 0.0

        track_key = f"music:{track_id.strip()}:{title.strip()}:{artist.strip()}"
        art_url = "" if skip_art else self._extract_music_app_artwork(track_key)

        now = time.time()
        bus_name = "macos:music"
        prev = self._known_players.get(bus_name)
        last_change = prev.last_status_change if prev else now
        if prev and prev.status != status:
            last_change = now

        meta = TrackMetadata(
            title=title.strip() or "No Track Playing",
            artist=artist.strip() or "Unknown Artist",
            album=album.strip() or "Single / Unknown Album",
            art_url=art_url,
            track_id=track_key,
            length_sec=length_sec,
            source_name="Apple Music",
        )
        return PlayerState(
            bus_name=bus_name,
            source_name="Apple Music",
            pid=pid,
            status=status,
            position_sec=pos_sec,
            last_position_update=now,
            metadata=meta,
            can_seek=True,
            last_status_change=last_change,
        )

    def poll_players(self) -> Dict[str, PlayerState]:
        """Discover active macOS music players."""
        running_procs = self._list_running_processes()
        active_found: Dict[str, PlayerState] = {}

        # 1. MediaRemote via media-control (handles Spotify, Apple Music, and browser YouTube Music)
        mr_state = self._poll_media_control(running_procs)
        if mr_state:
            active_found[mr_state.bus_name] = mr_state

        # 2. Direct AppleScript for Spotify (zero-dependency + reliable artwork URL & seek)
        if "Spotify" in running_procs:
            sp_state = self._poll_spotify_applescript(running_procs.get("Spotify"))
            if sp_state:
                existing = active_found.get("macos:spotify")
                if existing and not sp_state.metadata.art_url:
                    sp_state.metadata.art_url = existing.metadata.art_url
                active_found["macos:spotify"] = sp_state

        # 3. Direct AppleScript for Apple Music
        if "Music" in running_procs:
            existing_music = active_found.get("macos:music")
            skip_art = bool(existing_music and existing_music.metadata.art_url)
            am_state = self._poll_music_applescript(running_procs.get("Music"), skip_art=skip_art)
            if am_state:
                if existing_music and existing_music.metadata.art_url and not am_state.metadata.art_url:
                    am_state.metadata.art_url = existing_music.metadata.art_url
                active_found["macos:music"] = am_state

        # 4. Fallback `nowplaying-cli` for browser YouTube Music if no active player is playing
        if not any(p.is_playing for p in active_found.values()) and not any(
            p.source_name == "YouTube Music" for p in active_found.values()
        ):
            np_state = self._poll_nowplaying_cli(running_procs)
            if np_state:
                active_found[np_state.bus_name] = np_state

        # 4. Fallback browser YouTube Music tab detection if media-control isn't installed
        if not any(p.source_name == "YouTube Music" for p in active_found.values()):
            ytm_tab = self._find_youtube_music_tab(running_procs)
            if ytm_tab:
                browser_name, tab_title, pid = ytm_tab
                clean_title = tab_title.replace(" - YouTube Music", "").strip()
                if clean_title and clean_title.lower() != "youtube music":
                    now = time.time()
                    bus_name = f"macos:ytm:{browser_name.lower().replace(' ', '_')}"
                    prev = self._known_players.get(bus_name)
                    active_found[bus_name] = PlayerState(
                        bus_name=bus_name,
                        source_name="YouTube Music",
                        pid=pid,
                        status="Playing",
                        position_sec=0.0,
                        last_position_update=now,
                        metadata=TrackMetadata(
                            title=clean_title,
                            artist=f"YouTube Music ({browser_name})",
                            album="Browser Playback",
                            track_id=f"{bus_name}:{clean_title}",
                            source_name="YouTube Music",
                        ),
                        can_seek=False,
                        last_status_change=prev.last_status_change if prev else now,
                    )

        self._known_players = active_found
        return active_found

    def get_selected_player(self) -> Optional[PlayerState]:
        """Select active player using the same deterministic policy as Linux MPRIS."""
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
