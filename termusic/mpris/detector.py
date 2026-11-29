"""
Automatic discovery and selection engine for Spotify and YouTube Music MPRIS players.
"""

from __future__ import annotations
import json
import logging
import subprocess
import time
from typing import Dict, List, Optional, Tuple

try:
    from jeepney import DBusAddress, new_method_call
    from jeepney.io.blocking import open_dbus_connection
except ImportError:  # pragma: no cover - non-Linux platforms (e.g. macOS)
    DBusAddress = None  # type: ignore[assignment]
    new_method_call = None  # type: ignore[assignment]
    open_dbus_connection = None  # type: ignore[assignment]

from termusic.mpris.player import MPRISController, PlayerState, TrackMetadata

logger = logging.getLogger(__name__)


class PlayerDetector:
    """Discovers and tracks Spotify and YouTube Music MPRIS sessions."""

    def __init__(self, controller: Optional[MPRISController] = None):
        self.controller = controller or MPRISController()
        self._known_players: Dict[str, PlayerState] = {}
        self._active_bus: Optional[str] = None
        self._last_poll = 0.0

    def list_mpris_bus_names(self) -> List[str]:
        """Query DBus daemon for all available MPRIS bus names."""
        if open_dbus_connection is None or DBusAddress is None or new_method_call is None:
            return []
        conn = None
        try:
            conn = open_dbus_connection(bus="SESSION")
            addr = DBusAddress("/org/freedesktop/DBus", bus_name="org.freedesktop.DBus", interface="org.freedesktop.DBus")
            msg = new_method_call(addr, "ListNames")
            reply = conn.send_and_get_reply(msg, timeout=1.0)
            if reply and reply.body:
                names = reply.body[0]
                return [n for n in names if n.startswith("org.mpris.MediaPlayer2.")]
        except Exception as e:
            logger.debug("Error listing bus names: %s", e)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
        return []

    def _is_youtube_music_in_hyprland(self, pid: Optional[int]) -> bool:
        """Inspect Hyprland client windows to verify if YouTube Music is running."""
        try:
            output = subprocess.check_output(["hyprctl", "clients", "-j"], stderr=subprocess.DEVNULL, timeout=0.5)
            clients = json.loads(output.decode("utf-8", errors="ignore"))
            for c in clients:
                title = (c.get("title") or "").lower()
                c_pid = c.get("pid")
                if "youtube music" in title or "music.youtube.com" in title:
                    if pid is None or c_pid == pid:
                        return True
        except Exception:
            pass
        return False

    def identify_music_source(self, bus_name: str, props: Dict, pid: Optional[int]) -> Optional[str]:
        """
        Classify whether bus_name is Spotify or verified YouTube Music.
        Returns 'Spotify', 'YouTube Music', or None (unsupported/general audio).
        """
        lower_bus = bus_name.lower()

        # 1. Spotify
        if "spotify" in lower_bus:
            return "Spotify"

        # 2. Dedicated YouTube Music desktop apps
        if "youtube-music" in lower_bus or "youtubemusic" in lower_bus:
            return "YouTube Music"

        # 3. Browser MPRIS sessions (Chromium, Brave, Firefox, Edge, etc.)
        browser_prefixes = ["chromium", "brave", "firefox", "chrome", "edge", "vivaldi"]
        if any(b in lower_bus for b in browser_prefixes):
            metadata = props.get("Metadata", {})
            if isinstance(metadata, tuple) and len(metadata) == 2:
                metadata = metadata[1]

            def unwrap(val):
                if isinstance(val, tuple) and len(val) == 2 and isinstance(val[0], str):
                    return unwrap(val[1])
                return val

            url = str(unwrap(metadata.get("xesam:url")) or "").lower()
            title = str(unwrap(metadata.get("xesam:title")) or "").lower()
            album = str(unwrap(metadata.get("xesam:album")) or "").strip()

            # Direct URL verification
            if "music.youtube.com" in url:
                return "YouTube Music"

            # Check Hyprland window information for this browser PID
            if self._is_youtube_music_in_hyprland(pid):
                # Verify that it looks like music (has track title, album, or reasonable duration)
                return "YouTube Music"

            # Check title cues (YouTube Music tabs usually end in " - YouTube Music")
            if "youtube music" in title:
                return "YouTube Music"

            # Reject plain YouTube videos or random browser audio
            return None

        return None

    def poll_players(self) -> Dict[str, PlayerState]:
        """Discover and refresh state for all supported active music players."""
        bus_names = self.list_mpris_bus_names()
        current_time = time.time()
        active_found: Dict[str, PlayerState] = {}

        for bus in bus_names:
            props = self.controller.get_player_properties(bus)
            if not props:
                continue

            pid = self.controller.get_player_pid(bus)
            source = self.identify_music_source(bus, props, pid)
            if not source:
                continue

            status = str(props.get("PlaybackStatus") or "Stopped")
            meta_raw = props.get("Metadata", {})
            if isinstance(meta_raw, tuple) and len(meta_raw) == 2:
                meta_raw = meta_raw[1]

            metadata = TrackMetadata.from_mpris_dict(meta_raw, source_name=source)
            pos = self.controller.get_position(bus)

            prev_state = self._known_players.get(bus)
            last_change = prev_state.last_status_change if prev_state else current_time
            if prev_state and prev_state.status != status:
                last_change = current_time

            can_go_next = bool(props.get("CanGoNext", True))
            can_go_prev = bool(props.get("CanGoPrevious", True))
            can_pause = bool(props.get("CanPause", True))
            can_play = bool(props.get("CanPlay", True))
            can_seek = bool(props.get("CanSeek", False))

            state = PlayerState(
                bus_name=bus,
                source_name=source,
                pid=pid,
                status=status,
                position_sec=pos,
                last_position_update=current_time,
                metadata=metadata,
                can_play=can_play,
                can_pause=can_pause,
                can_go_next=can_go_next,
                can_go_previous=can_go_prev,
                can_seek=can_seek,
                last_status_change=last_change,
            )
            active_found[bus] = state

        self._known_players = active_found
        return active_found

    def get_selected_player(self) -> Optional[PlayerState]:
        """
        Deterministic automatic player selection policy:
        1. If one supported player is playing, select it.
        2. If multiple are playing, select the one whose playback status changed to Playing most recently.
        3. If current selected player is still valid (e.g. paused), stick with it.
        4. If another player is paused and previous active is gone, pick most recent.
        5. Return None if no supported players are active.
        """
        players = self.poll_players()
        if not players:
            self._active_bus = None
            return None

        # Filter playing players
        playing = [p for p in players.values() if p.is_playing]

        if len(playing) == 1:
            self._active_bus = playing[0].bus_name
            return playing[0]

        if len(playing) > 1:
            # Deterministic policy: sort by most recent status change
            playing.sort(key=lambda p: p.last_status_change, reverse=True)
            self._active_bus = playing[0].bus_name
            return playing[0]

        # No player is actively playing. Check if our previously active player is still around
        if self._active_bus and self._active_bus in players:
            return players[self._active_bus]

        # Otherwise pick the most recently active player
        all_players = sorted(players.values(), key=lambda p: p.last_status_change, reverse=True)
        if all_players:
            self._active_bus = all_players[0].bus_name
            return all_players[0]

        self._active_bus = None
        return None
