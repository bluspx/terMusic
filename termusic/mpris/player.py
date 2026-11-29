"""
MPRIS player state management, metadata parsing, and playback control.
"""

from __future__ import annotations
import time
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any

try:
    from jeepney import DBusAddress, new_method_call
    from jeepney.io.blocking import open_dbus_connection
except ImportError:  # pragma: no cover - non-Linux platforms (e.g. macOS)
    DBusAddress = None  # type: ignore[assignment]
    new_method_call = None  # type: ignore[assignment]
    open_dbus_connection = None  # type: ignore[assignment]


@dataclass
class TrackMetadata:
    title: str = "Unknown Title"
    artist: str = "Unknown Artist"
    album: str = "Unknown Album"
    art_url: str = ""
    track_id: str = ""
    length_sec: float = 0.0
    url: str = ""
    source_name: str = "Unknown"  # "Spotify" | "YouTube Music"

    @classmethod
    def from_mpris_dict(cls, data: Dict[str, Any], source_name: str) -> TrackMetadata:
        title = ""
        artist = ""
        album = ""
        art_url = ""
        track_id = ""
        length_sec = 0.0
        url = ""

        # Extract values (Jeepney returns ('type', value) tuples for variant types)
        def unwrap(val):
            if isinstance(val, tuple) and len(val) == 2 and isinstance(val[0], str):
                return unwrap(val[1])
            return val

        raw: Dict[str, Any] = {}
        for k, v in data.items():
            raw[k] = unwrap(v)

        title = str(raw.get("xesam:title") or "").strip()
        artists = raw.get("xesam:artist")
        if isinstance(artists, (list, tuple)) and artists:
            artist = ", ".join(str(a) for a in artists if a)
        elif artists:
            artist = str(artists)

        album = str(raw.get("xesam:album") or "").strip()
        art_url = str(raw.get("mpris:artUrl") or "").strip()
        track_id = str(raw.get("mpris:trackid") or "").strip()
        url = str(raw.get("xesam:url") or "").strip()

        length_val = raw.get("mpris:length")
        if length_val is not None:
            try:
                # mpris:length is in microseconds
                length_sec = float(length_val) / 1_000_000.0
            except (ValueError, TypeError):
                length_sec = 0.0

        if not title:
            title = "No Track Playing"
        if not artist:
            artist = "Unknown Artist"
        if not album:
            album = "Single / Unknown Album"

        return cls(
            title=title,
            artist=artist,
            album=album,
            art_url=art_url,
            track_id=track_id,
            length_sec=length_sec,
            url=url,
            source_name=source_name,
        )


@dataclass
class PlayerState:
    bus_name: str
    source_name: str  # "Spotify" | "YouTube Music"
    pid: Optional[int] = None
    status: str = "Stopped"  # "Playing" | "Paused" | "Stopped"
    position_sec: float = 0.0
    last_position_update: float = field(default_factory=time.time)
    metadata: TrackMetadata = field(default_factory=TrackMetadata)
    can_play: bool = True
    can_pause: bool = True
    can_go_next: bool = True
    can_go_previous: bool = True
    can_seek: bool = False
    last_status_change: float = field(default_factory=time.time)

    @property
    def is_playing(self) -> bool:
        return self.status.lower() == "playing"

    @property
    def is_paused(self) -> bool:
        return self.status.lower() == "paused"

    def estimated_position(self) -> float:
        """Estimate current playback position based on elapsed wall-clock time if playing."""
        if not self.is_playing:
            return self.position_sec
        elapsed = time.time() - self.last_position_update
        est = self.position_sec + elapsed
        if self.metadata.length_sec > 0:
            return min(est, self.metadata.length_sec)
        return est


class MPRISController:
    """Manages D-Bus connection for querying and controlling MPRIS players."""

    def __init__(self):
        self._conn = None
        self._init_conn()

    def _init_conn(self):
        if open_dbus_connection is None:
            self._conn = None
            return
        try:
            self._conn = open_dbus_connection(bus="SESSION")
        except Exception:
            self._conn = None

    def _call(self, bus_name: str, path: str, iface: str, method: str, signature: str = "", args: tuple = ()):
        if self._conn is None:
            self._init_conn()
        if self._conn is None or DBusAddress is None or new_method_call is None:
            return None

        addr = DBusAddress(path, bus_name=bus_name, interface=iface)
        msg = new_method_call(addr, method, signature, args)
        try:
            reply = self._conn.send_and_get_reply(msg, timeout=1.5)
            return reply.body
        except Exception:
            # Reconnect on broken connection
            self._init_conn()
            return None

    def get_player_pid(self, bus_name: str) -> Optional[int]:
        """Query org.freedesktop.DBus for the Unix PID of the process owning bus_name."""
        res = self._call(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "GetConnectionUnixProcessID",
            "s",
            (bus_name,),
        )
        if res and len(res) > 0 and isinstance(res[0], int):
            return res[0]
        return None

    def get_player_properties(self, bus_name: str) -> Optional[Dict[str, Any]]:
        """Retrieve all properties from org.mpris.MediaPlayer2.Player."""
        res = self._call(
            bus_name,
            "/org/mpris/MediaPlayer2",
            "org.freedesktop.DBus.Properties",
            "GetAll",
            "s",
            ("org.mpris.MediaPlayer2.Player",),
        )
        if res and len(res) > 0 and isinstance(res[0], dict):
            # Unwrap variant dict
            props = {}
            for k, v in res[0].items():
                if isinstance(v, tuple) and len(v) == 2:
                    props[k] = v[1]
                else:
                    props[k] = v
            return props
        return None

    def get_position(self, bus_name: str) -> float:
        """Query current playback position in seconds."""
        res = self._call(
            bus_name,
            "/org/mpris/MediaPlayer2",
            "org.freedesktop.DBus.Properties",
            "Get",
            "ss",
            ("org.mpris.MediaPlayer2.Player", "Position"),
        )
        if res and len(res) > 0:
            val = res[0]
            if isinstance(val, tuple) and len(val) == 2:
                val = val[1]
            try:
                return float(val) / 1_000_000.0
            except (ValueError, TypeError):
                pass
        return 0.0

    def play_pause(self, bus_name: str):
        self._call(
            bus_name,
            "/org/mpris/MediaPlayer2",
            "org.mpris.MediaPlayer2.Player",
            "PlayPause",
        )

    def next(self, bus_name: str):
        self._call(
            bus_name,
            "/org/mpris/MediaPlayer2",
            "org.mpris.MediaPlayer2.Player",
            "Next",
        )

    def previous(self, bus_name: str):
        self._call(
            bus_name,
            "/org/mpris/MediaPlayer2",
            "org.mpris.MediaPlayer2.Player",
            "Previous",
        )

    def seek(self, bus_name: str, offset_seconds: float):
        """Offset in seconds (+5, -5) converted to microseconds."""
        offset_us = int(offset_seconds * 1_000_000)
        self._call(
            bus_name,
            "/org/mpris/MediaPlayer2",
            "org.mpris.MediaPlayer2.Player",
            "Seek",
            "x",
            (offset_us,),
        )
