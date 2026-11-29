"""
Asynchronous synchronized lyrics retrieval, LRCLIB integration, disk caching, and real-time playback tracking.
"""

from __future__ import annotations
import concurrent.futures
from dataclasses import dataclass, field
import hashlib
import json
import logging
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple
import urllib.parse
import urllib.request

from termusic.config import LYRICS_CACHE_DIR

logger = logging.getLogger(__name__)


@dataclass
class LyricLine:
    timestamp: float
    text: str


@dataclass
class LyricsData:
    track_key: str
    title: str
    artist: str
    synced_lines: List[LyricLine] = field(default_factory=list)
    plain_lyrics: List[str] = field(default_factory=list)
    is_instrumental: bool = False
    is_loaded: bool = False
    error: Optional[str] = None


def clean_song_title(title: str) -> str:
    """Clean track title by removing video, remaster, and edition suffixes for high API hit rates."""
    cleaned = title
    # Remove text after dashes like "- Remastered 2011", "- Official Music Video"
    cleaned = re.sub(r"\s*-\s*(remaster|official|live|mono|stereo|bonus|deluxe|edit|acoustic|radio|club|\d{4}).*$", "", cleaned, flags=re.I)
    # Remove bracketed and parenthesized noise
    cleaned = re.sub(r"[\(\[][^\)\]]*(official|video|audio|lyric|visualizer|remaster|version|edition|deluxe|feat|ft\.|with\s)[^\)\]]*[\)\]]", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned if cleaned else title


def clean_artist_name(artist: str) -> str:
    """Clean artist string to extract primary performer."""
    cleaned = re.split(r"[,&/]|(feat|ft\.|with\s)", artist, flags=re.I)[0].strip()
    return cleaned if cleaned else artist


def parse_lrc(lrc_text: str) -> List[LyricLine]:
    """Parse standard LRC formatted lyrics into timestamped LyricLine objects."""
    if not lrc_text:
        return []

    lines: List[LyricLine] = []
    # Match [mm:ss.xx] or [mm:ss.xxx] or [mm:ss]
    pattern = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\](.*)")

    for raw_line in lrc_text.splitlines():
        raw_line = raw_line.strip()
        if not raw_line or raw_line.startswith(("[ti:", "[ar:", "[al:", "[by:", "[re:", "[ve:", "[offset:")):
            continue

        match = pattern.match(raw_line)
        if match:
            mins = int(match.group(1))
            secs = int(match.group(2))
            ms_str = match.group(3) or "0"
            ms = float(f"0.{ms_str}")
            total_sec = mins * 60.0 + secs + ms
            text = match.group(4).strip()
            if text:
                lines.append(LyricLine(timestamp=total_sec, text=text))

    lines.sort(key=lambda x: x.timestamp)
    return lines


class LyricsFetcher:
    """Asynchronously fetches and caches synchronized lyrics from open providers (LRCLIB)."""

    def __init__(self, cache_dir: Optional[Path] = None):
        self._cache_dir = cache_dir or LYRICS_CACHE_DIR
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="LyricsFetcher")
        self._loaded_lyrics: Dict[str, LyricsData] = {}
        self._pending_keys: set[str] = set()

    @staticmethod
    def get_track_key(title: str, artist: str) -> str:
        """Create a normalized key for track lookup."""
        norm_t = re.sub(r"[\W_]+", "", title.lower())
        norm_a = re.sub(r"[\W_]+", "", artist.lower())
        return f"{norm_a}_{norm_t}"

    def _cache_path(self, track_key: str) -> Path:
        h = hashlib.sha256(track_key.encode("utf-8")).hexdigest()[:24]
        return self._cache_dir / f"{h}.json"

    def _load_from_cache(self, track_key: str) -> Optional[LyricsData]:
        cp = self._cache_path(track_key)
        if not cp.exists():
            return None
        try:
            raw = json.loads(cp.read_text(encoding="utf-8"))
            synced = [LyricLine(timestamp=item["t"], text=item["text"]) for item in raw.get("synced", [])]
            return LyricsData(
                track_key=track_key,
                title=raw.get("title", ""),
                artist=raw.get("artist", ""),
                synced_lines=synced,
                plain_lyrics=raw.get("plain", []),
                is_instrumental=raw.get("instrumental", False),
                is_loaded=True,
            )
        except Exception as e:
            logger.debug("Failed to read cached lyrics %s: %s", cp, e)
            return None

    def _save_to_cache(self, data: LyricsData):
        cp = self._cache_path(data.track_key)
        try:
            payload = {
                "title": data.title,
                "artist": data.artist,
                "instrumental": data.is_instrumental,
                "synced": [{"t": l.timestamp, "text": l.text} for l in data.synced_lines],
                "plain": data.plain_lyrics,
            }
            cp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            logger.debug("Failed to save lyrics cache %s: %s", cp, e)

    def _fetch_sync(self, title: str, artist: str, album: str, duration_sec: float) -> LyricsData:
        key = self.get_track_key(title, artist)

        # 1. Check disk cache first
        cached = self._load_from_cache(key)
        if cached:
            return cached

        clean_title = clean_song_title(title)
        clean_artist = clean_artist_name(artist)

        def _try_get(params: Dict[str, str]) -> Optional[LyricsData]:
            url = f"https://lrclib.net/api/get?{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "terMusic/1.0 (https://github.com/bluspx/terMusic)",
                    "Accept": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=3.5) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    is_inst = bool(data.get("instrumental", False))
                    synced_raw = data.get("syncedLyrics") or ""
                    plain_raw = data.get("plainLyrics") or ""

                    synced_lines = parse_lrc(synced_raw)
                    plain_lines = [l.strip() for l in plain_raw.splitlines() if l.strip()]

                    if synced_lines or plain_lines or is_inst:
                        return LyricsData(
                            track_key=key,
                            title=title,
                            artist=artist,
                            synced_lines=synced_lines,
                            plain_lyrics=plain_lines,
                            is_instrumental=is_inst,
                            is_loaded=True,
                        )
            except Exception:
                pass
            return None

        # 1. Try direct get with duration
        if duration_sec > 10:
            res = _try_get({"track_name": clean_title, "artist_name": clean_artist, "duration": str(int(duration_sec))})
            if res and res.synced_lines:
                self._save_to_cache(res)
                return res

        # 2. Try direct get without duration
        res = _try_get({"track_name": clean_title, "artist_name": clean_artist})
        if res and res.synced_lines:
            self._save_to_cache(res)
            return res

        # 3. Fallback search endpoint with prioritized synced lyrics
        q_str = f"{clean_artist} {clean_title}"
        url_search = f"https://lrclib.net/api/search?{urllib.parse.urlencode({'q': q_str})}"
        req_search = urllib.request.Request(
            url_search,
            headers={
                "User-Agent": "terMusic/1.0 (https://github.com/bluspx/terMusic)",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req_search, timeout=3.5) as resp:
                results = json.loads(resp.read().decode("utf-8", errors="ignore"))
                best_synced: Optional[LyricsData] = None
                best_plain: Optional[LyricsData] = None

                for item in results:
                    synced_raw = item.get("syncedLyrics") or ""
                    plain_raw = item.get("plainLyrics") or ""
                    is_inst = bool(item.get("instrumental", False))

                    synced_lines = parse_lrc(synced_raw)
                    plain_lines = [l.strip() for l in plain_raw.splitlines() if l.strip()]

                    if synced_lines and not best_synced:
                        best_synced = LyricsData(
                            track_key=key,
                            title=title,
                            artist=artist,
                            synced_lines=synced_lines,
                            plain_lyrics=plain_lines,
                            is_instrumental=is_inst,
                            is_loaded=True,
                        )
                        break
                    elif (plain_lines or is_inst) and not best_plain:
                        best_plain = LyricsData(
                            track_key=key,
                            title=title,
                            artist=artist,
                            synced_lines=[],
                            plain_lyrics=plain_lines,
                            is_instrumental=is_inst,
                            is_loaded=True,
                        )

                selected = best_synced or best_plain
                if selected:
                    self._save_to_cache(selected)
                    return selected
        except Exception as e:
            logger.debug("LRCLIB search error for %s - %s: %s", artist, title, e)

        # Fallback empty result so we don't spam requests
        res = LyricsData(track_key=key, title=title, artist=artist, is_loaded=True, error="Lyrics not found")
        self._save_to_cache(res)
        return res

    def request_lyrics(self, title: str, artist: str, album: str = "", duration_sec: float = 0.0):
        """Asynchronously trigger lyrics lookup if not already loaded."""
        if not title or not artist or title == "No Track Playing":
            return

        key = self.get_track_key(title, artist)
        if key in self._loaded_lyrics or key in self._pending_keys:
            return

        # Check disk cache synchronously (very fast, <1ms)
        cached = self._load_from_cache(key)
        if cached:
            self._loaded_lyrics[key] = cached
            return

        self._pending_keys.add(key)

        def _worker():
            try:
                res = self._fetch_sync(title, artist, album, duration_sec)
                self._loaded_lyrics[key] = res
            finally:
                self._pending_keys.discard(key)

        self._executor.submit(_worker)

    def get_lyrics(self, title: str, artist: str) -> Optional[LyricsData]:
        """Return cached or loaded lyrics for a track, or None if pending."""
        key = self.get_track_key(title, artist)
        return self._loaded_lyrics.get(key)

    def get_active_lyrics(
        self,
        title: str,
        artist: str,
        position_sec: float,
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Returns (current_line_text, next_line_text) for the current playback position.
        """
        key = self.get_track_key(title, artist)
        if key in self._pending_keys and key not in self._loaded_lyrics:
            return ("· · · Loading synchronized lyrics · · ·", None)

        data = self._loaded_lyrics.get(key)
        if not data or not data.is_loaded:
            return ("· · · Synchronizing lyrics · · ·", None)

        if data.is_instrumental:
            return ("♪  Instrumental  ♪", None)

        if data.error:
            if data.plain_lyrics:
                return (data.plain_lyrics[0], None)
            return ("· · · No synchronized lyrics found · · ·", None)

        if not data.synced_lines:
            if data.plain_lyrics:
                return (data.plain_lyrics[0], None)
            return ("· · · No synchronized lyrics found · · ·", None)

        # Scan for active line where timestamp <= position_sec
        active_idx = None
        for i, line in enumerate(data.synced_lines):
            if line.timestamp <= position_sec:
                active_idx = i
            else:
                break

        if active_idx is None:
            # Intro before first lyric
            next_line = data.synced_lines[0].text if data.synced_lines else None
            return ("· · ·", next_line)

        current_line = data.synced_lines[active_idx].text
        next_line = (
            data.synced_lines[active_idx + 1].text
            if active_idx + 1 < len(data.synced_lines)
            else None
        )
        return (current_line, next_line)

    def shutdown(self):
        self._executor.shutdown(wait=False)
