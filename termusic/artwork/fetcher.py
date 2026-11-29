"""
Asynchronous artwork retrieval, disk caching, background loading, and palette extraction.
"""

from __future__ import annotations
import base64
import concurrent.futures
import hashlib
import logging
import platform
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional
import urllib.parse
import urllib.request
from PIL import Image

from termusic.config import ARTWORK_CACHE_DIR
from termusic.artwork.ascii_art import ASCIIArtworkConverter
from termusic.artwork.palette import AlbumPalette, PaletteExtractor

logger = logging.getLogger(__name__)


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

    def _load_image_sync(self, url: str) -> Optional[Image.Image]:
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

        # 2. Inline data URI (data:image/...;base64,...)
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

        # 3. Local filesystem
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

        # 4. HTTP / HTTPS
        if url.startswith("http://") or url.startswith("https://"):
            try:
                os_label = platform.system() or "Linux"
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": f"terMusic/2.0 ({os_label}; ASCII Visualiser)"},
                )
                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    data = resp.read(10 * 1024 * 1024)
                img = Image.open(BytesIO(data))
                img.load()

                try:
                    cache_path.write_bytes(data)
                except Exception:
                    pass

                return img
            except Exception as e:
                logger.debug("Failed downloading image %s: %s", url, e)
                return None

        return None

    def request_artwork(self, url: str):
        """Submit non-blocking background job to fetch artwork and extract palette."""
        if not url or url in self._loaded_images or url in self._pending_urls or url in self._failed_urls:
            return

        self._pending_urls.add(url)

        def _fetch_task(target_url: str):
            try:
                img = self._load_image_sync(target_url)
                if img:
                    self._loaded_images[target_url] = img
                    # Extract adaptive palette in worker thread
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

        if not art_url:
            return self.converter.create_fallback_artwork(max_w, max_h, pal, phase=phase)

        if art_url in self._loaded_images:
            img = self._loaded_images[art_url]
            cache_key = hashlib.sha256(art_url.encode("utf-8")).hexdigest()[:16]
            return self.converter.convert_image(img, max_w, max_h, cache_key=cache_key)

        # Trigger background fetch if not pending
        self.request_artwork(art_url)
        return self.converter.create_fallback_artwork(max_w, max_h, pal, phase=phase)

    def shutdown(self):
        self._executor.shutdown(wait=False)
