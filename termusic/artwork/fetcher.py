"""
Asynchronous artwork retrieval, disk caching, background loading, and palette extraction.
Includes an iTunes Search API fallback when a player omits cover URLs/artworkData.
"""

from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import json
import logging
import platform
import urllib.parse
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image

from termusic.artwork.ascii_art import ASCIIArtworkConverter
from termusic.artwork.palette import AlbumPalette, PaletteExtractor
from termusic.config import ARTWORK_CACHE_DIR
from termusic.lyrics.fetcher import clean_artist_name, clean_song_title
from termusic.platform import http_get_bytes

logger = logging.getLogger(__name__)

_USER_AGENT = f"terMusic/2.0 ({platform.system() or 'Linux'}; ASCII Visualiser)"


def cache_artwork_bytes(raw: bytes, cache_dir: Optional[Path] = None, prefix: str = "art") -> str:
    """Validate raw image bytes with Pillow, persist to disk cache, and return a file:// URL."""
    if not raw or len(raw) < 32:
        return ""
    try:
        with Image.open(BytesIO(raw)) as img:
            img.verify()
        target_dir = cache_dir or ARTWORK_CACHE_DIR
        target_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(raw).hexdigest()[:24]
        out_path = target_dir / f"{prefix}_{digest}.bin"
        if not out_path.exists() or out_path.stat().st_size == 0:
            out_path.write_bytes(raw)
        return f"file://{out_path}"
    except Exception as e:
        logger.debug("Failed validating/caching artwork bytes: %s", e)
        return ""


def cache_base64_artwork(b64_data: str, cache_dir: Optional[Path] = None, prefix: str = "art") -> str:
    """Decode base64 (or data URI) artwork bytes, validate, cache, and return a file:// URL."""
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
        return cache_artwork_bytes(raw, cache_dir=cache_dir, prefix=prefix)
    except Exception as e:
        logger.debug("Failed decoding base64 artwork: %s", e)
        return ""


class ArtworkFetcher:
    """Retrieves album artwork from remote or local URLs with persistent caching and palette analysis."""

    def __init__(self, converter: Optional[ASCIIArtworkConverter] = None):
        self.converter = converter or ASCIIArtworkConverter()
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="ArtworkFetcher")
        self._cache_dir = ARTWORK_CACHE_DIR
        self._loaded_images: Dict[str, Image.Image] = {}
        self._extracted_palettes: Dict[str, AlbumPalette] = {}
        self._pending_urls: set[str] = set()
        self._failed_urls: set[str] = set()

    def _url_to_cache_path(self, url: str) -> Path:
        url_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
        return self._cache_dir / f"{url_hash}.bin"

    def _http_get_bytes(self, url: str, timeout: float = 5.0, max_bytes: int = 10 * 1024 * 1024) -> Optional[bytes]:
        """Fetch raw HTTP(S) bytes via shared platform helper."""
        return http_get_bytes(url, headers={"User-Agent": _USER_AGENT}, timeout=timeout, max_bytes=max_bytes)

    @staticmethod
    def _is_generic_artist(artist: str) -> bool:
        lower = (artist or "").strip().lower()
        return not lower or lower == "unknown artist" or lower.startswith("youtube music (")

    @classmethod
    def get_track_art_key(cls, title: str, artist: str = "", album: str = "") -> str:
        """Build a deterministic cache key for online cover lookup when art_url is missing."""
        clean_t = clean_song_title((title or "").strip())
        if not clean_t or clean_t == "No Track Playing":
            return ""
        clean_a = "" if cls._is_generic_artist(artist) else clean_artist_name(artist.strip())
        return f"trackart://{clean_a.lower()}|{clean_t.lower()}"

    def _lookup_itunes_cover(self, title: str, artist: str = "", album: str = "") -> Optional[Image.Image]:
        """Query the public iTunes Search API for album cover art and return a decoded PIL Image."""
        clean_t = clean_song_title((title or "").strip())
        if not clean_t or clean_t == "No Track Playing":
            return None

        clean_a = "" if self._is_generic_artist(artist) else clean_artist_name(artist.strip())
        queries = []
        if clean_a:
            queries.append(f"{clean_a} {clean_t}")
        queries.append(clean_t)

        for query in queries:
            api_url = (
                "https://itunes.apple.com/search?"
                + urllib.parse.urlencode({"term": query, "media": "music", "entity": "song", "limit": "5"})
            )
            payload = self._http_get_bytes(api_url, timeout=4.5, max_bytes=2 * 1024 * 1024)
            if not payload:
                continue
            try:
                parsed = json.loads(payload.decode("utf-8", errors="ignore"))
                results = parsed.get("results") or []
            except Exception:
                continue

            for item in results:
                art_url = str(item.get("artworkUrl100") or item.get("artworkUrl60") or "").strip()
                if not art_url:
                    continue
                hi_res_url = art_url.replace("100x100bb", "600x600bb").replace("60x60bb", "600x600bb")
                img_bytes = self._http_get_bytes(hi_res_url, timeout=5.0)
                if not img_bytes and hi_res_url != art_url:
                    img_bytes = self._http_get_bytes(art_url, timeout=5.0)
                if not img_bytes:
                    continue
                try:
                    img = Image.open(BytesIO(img_bytes))
                    img.load()
                    return img
                except Exception:
                    continue

        return None

    def _load_image_sync(
        self,
        url: str,
        title: str = "",
        artist: str = "",
        album: str = "",
    ) -> Optional[Image.Image]:
        cache_path = self._url_to_cache_path(url)

        # 1. Check disk cache
        if cache_path.exists():
            try:
                data = cache_path.read_bytes()
                img = Image.open(BytesIO(data))
                img.load()
                return img
            except Exception as e:
                logger.debug("Failed reading cached image %s: %s", cache_path, e)
                cache_path.unlink(missing_ok=True)

        # 2. Online fallback lookup for tracks without an explicit art_url
        if url.startswith("trackart://"):
            img = self._lookup_itunes_artwork_and_cache(cache_path, title, artist, album)
            return img

        # 3. Inline data URI (data:image/...;base64,...)
        if url.startswith("data:image/") and ";base64," in url:
            try:
                _, b64_payload = url.split(";base64,", 1)
                data = base64.b64decode(b64_payload)
                img = Image.open(BytesIO(data))
                img.load()
                return img
            except Exception as e:
                logger.debug("Failed decoding data URI artwork: %s", e)
                return None

        # 4. Local filesystem
        if url.startswith("file://") or url.startswith("/"):
            path_str = urllib.parse.unquote(url[7:] if url.startswith("file://") else url)
            p = Path(path_str)
            if p.exists():
                try:
                    img = Image.open(p)
                    img.load()
                    return img
                except Exception as e:
                    logger.debug("Failed loading local image %s: %s", p, e)
            return None

        # 5. HTTP / HTTPS
        if url.startswith("http://") or url.startswith("https://"):
            data = self._http_get_bytes(url, timeout=4.5)
            if not data:
                return None
            try:
                img = Image.open(BytesIO(data))
                img.load()
                try:
                    cache_path.write_bytes(data)
                except Exception:
                    pass
                return img
            except Exception as e:
                logger.debug("Failed decoding downloaded image %s: %s", url, e)
                return None

        return None

    def _lookup_itunes_artwork_and_cache(
        self,
        cache_path: Path,
        title: str,
        artist: str,
        album: str,
    ) -> Optional[Image.Image]:
        img = self._lookup_itunes_cover(title, artist, album)
        if img is not None:
            try:
                buf = BytesIO()
                img.convert("RGB").save(buf, format="JPEG", quality=90)
                cache_path.write_bytes(buf.getvalue())
            except Exception:
                pass
        return img

    def request_artwork(self, url: str, title: str = "", artist: str = "", album: str = ""):
        """Submit non-blocking background job to fetch artwork and extract palette."""
        if not url or url in self._loaded_images or url in self._pending_urls or url in self._failed_urls:
            return

        self._pending_urls.add(url)

        def _fetch_task(target_url: str):
            try:
                img = self._load_image_sync(target_url, title=title, artist=artist, album=album)
                if img:
                    self._loaded_images[target_url] = img
                    palette = PaletteExtractor.extract_from_image(img)
                    self._extracted_palettes[target_url] = palette
                else:
                    self._failed_urls.add(target_url)
            except Exception:
                self._failed_urls.add(target_url)
            finally:
                self._pending_urls.discard(target_url)

        self._executor.submit(_fetch_task, url)

    def has_image(self, url: str) -> bool:
        """Check if artwork image is already decoded and ready in memory."""
        return bool(url and url in self._loaded_images)

    def is_pending(self, url: str) -> bool:
        """Check if artwork download is actively in-flight."""
        return bool(url and url in self._pending_urls)

    def has_failed(self, url: str) -> bool:
        """Check if artwork download failed."""
        return bool(url and url in self._failed_urls)

    def get_palette(self, art_url: str) -> AlbumPalette:
        """Return the extracted palette if available, or default fallback palette."""
        if art_url in self._extracted_palettes:
            return self._extracted_palettes[art_url]
        return AlbumPalette.default_theme()

    def get_ascii_artwork(
        self,
        art_url: str,
        max_w: int,
        max_h: int,
        palette: Optional[AlbumPalette] = None,
        phase: float = 0.0,
    ) -> List[str]:
        """
        Get colored ASCII artwork for current track scaled to full available space.
        If ready, converts and returns TrueColor lines.
        If loading or missing, returns animated fallback artwork.
        """
        pal = palette or self.get_palette(art_url)
        img = self._loaded_images.get(art_url)

        if img is not None:
            return self.converter.convert_image(
                img=img,
                max_w=max_w,
                max_h=max_h,
                cache_key=art_url,
            )

        return self.converter.create_fallback_artwork(
            width=max_w,
            height=max_h,
            palette=pal,
            phase=phase,
        )

    def shutdown(self):
        """Clean up worker pool."""
        self._executor.shutdown(wait=False)
