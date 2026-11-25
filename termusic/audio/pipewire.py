"""
PipeWire graph inspection and per-application stream resolution.
Strictly isolates target player audio (Spotify / YouTube Music) without system-wide fallback.
"""

from __future__ import annotations
import json
import logging
import subprocess
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Any

logger = logging.getLogger(__name__)


@dataclass
class PipeWireStream:
    node_id: int
    object_serial: int
    node_name: str
    application_name: str
    media_name: str
    client_id: Optional[int]
    pid: Optional[int]
    state: str  # "running" | "idle" | "suspended"


class PipeWireResolver:
    """Inspects PipeWire graph to resolve isolated per-application audio streams."""

    def __init__(self):
        self._last_dump_time = 0.0
        self._cached_dump = None

    def dump_graph(self) -> List[Dict[str, Any]]:
        """Run pw-dump and return parsed JSON."""
        try:
            out = subprocess.check_output(["pw-dump"], stderr=subprocess.DEVNULL, timeout=1.5)
            return json.loads(out.decode("utf-8", errors="ignore"))
        except Exception as e:
            logger.warning("Failed to dump PipeWire graph: %s", e)
            return []

    def get_all_playback_streams(self) -> List[PipeWireStream]:
        """Query all active audio playback output streams in PipeWire."""
        items = self.dump_graph()
        clients: Dict[int, Dict[str, Any]] = {}
        node_items: List[Dict[str, Any]] = []

        for item in items:
            itype = item.get("type")
            if itype == "PipeWire:Interface:Client":
                cid = item.get("id")
                props = item.get("info", {}).get("props", {})
                clients[cid] = props
            elif itype == "PipeWire:Interface:Node":
                node_items.append(item)

        streams: List[PipeWireStream] = []
        for n in node_items:
            info = n.get("info", {})
            props = info.get("props", {})
            media_class = props.get("media.class", "")

            if media_class == "Stream/Output/Audio":
                nid = n.get("id")
                serial = props.get("object.serial")
                node_name = props.get("node.name", "")
                app_name = props.get("application.name", "")
                med_name = props.get("media.name", "")
                state = info.get("state", "unknown")
                client_id = props.get("client.id")

                # Resolve client PID if available
                pid = None
                if client_id and client_id in clients:
                    cprops = clients[client_id]
                    pid_val = cprops.get("pipewire.sec.pid") or cprops.get("application.process.id")
                    if pid_val:
                        try:
                            pid = int(pid_val)
                        except (ValueError, TypeError):
                            pass

                if serial is not None:
                    streams.append(
                        PipeWireStream(
                            node_id=nid,
                            object_serial=int(serial),
                            node_name=node_name,
                            application_name=app_name,
                            media_name=med_name,
                            client_id=client_id,
                            pid=pid,
                            state=state,
                        )
                    )

        return streams

    def resolve_stream_for_player(
        self,
        player_source: str,
        player_pid: Optional[int],
        bus_name: str,
    ) -> Tuple[Optional[PipeWireStream], Optional[str]]:
        """
        Locates the exact PipeWire audio stream for the given player.
        Returns: (PipeWireStream, None) on success
                 (None, diagnostic_reason) on failure
        NEVER silently falls back to system-wide capture.
        """
        streams = self.get_all_playback_streams()
        if not streams:
            return None, "No active audio streams detected in PipeWire."

        # 1. Match by exact PID if available
        if player_pid:
            for s in streams:
                if s.pid == player_pid:
                    return s, None

        # 2. Match by player identity
        source_lower = player_source.lower()
        if "spotify" in source_lower or "spotify" in bus_name.lower():
            for s in streams:
                if "spotify" in s.node_name.lower() or "spotify" in s.application_name.lower():
                    return s, None

        if "youtube" in source_lower or "browser" in source_lower or any(b in bus_name.lower() for b in ["brave", "chromium", "firefox", "chrome"]):
            # Browser stream: match browser process
            browser_names = ["brave", "chromium", "firefox", "chrome", "edge", "vivaldi", "youtube-music"]
            matching_browser_streams = []
            for s in streams:
                if any(b in s.node_name.lower() or b in s.application_name.lower() for b in browser_names):
                    matching_browser_streams.append(s)

            if len(matching_browser_streams) == 1:
                return matching_browser_streams[0], None
            elif len(matching_browser_streams) > 1:
                # If multiple browser streams, find one in 'running' state or with 'YouTube' in media_name
                running = [s for s in matching_browser_streams if s.state == "running"]
                if len(running) == 1:
                    return running[0], None
                for s in matching_browser_streams:
                    if "youtube" in s.media_name.lower() or "music" in s.media_name.lower():
                        return s, None
                return matching_browser_streams[0], None

        return None, f"Isolated PipeWire stream for '{player_source}' (PID: {player_pid}) not found."
