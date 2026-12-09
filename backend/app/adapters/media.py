import asyncio
import hashlib
import logging
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Protocol

import httpx

from app.engine import ContentType, EngineConfig, NormalizedContent, Platform

logger = logging.getLogger(__name__)


class StorageBackend(Protocol):
    async def save(
        self, relative_path: str, data: bytes, content_type: str = "image/jpeg"
    ) -> str: ...


class LocalStorageBackend:
    # Windows prohibits simultaneous replacement of a destination. Only the
    # publication step needs serialization, not the disk writes or downloads.
    _publish_lock = Lock()

    def __init__(self, directory: str | Path, url_prefix: str = "/media"):
        self.directory = Path(directory).resolve()
        self.url_prefix = url_prefix.rstrip("/")

    def _write(self, relative_path: str, data: bytes):
        path = (self.directory / relative_path).resolve()
        if not path.is_relative_to(self.directory) or path == self.directory:
            raise ValueError("Storage path is outside the media directory")
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as staging:
            tmp = Path(staging) / "image"
            tmp.write_bytes(data)
            with self._publish_lock:
                os.replace(tmp, path)

    async def save(
        self, relative_path: str, data: bytes, content_type: str = "image/jpeg"
    ) -> str:
        await asyncio.to_thread(self._write, relative_path, data)
        return f"{self.url_prefix}/{relative_path}"


class _BucketStorage:
    def __init__(self, upload: Callable[[str, bytes, str], Awaitable[str]]):
        self.upload = upload

    async def save(
        self, relative_path: str, data: bytes, content_type: str = "image/jpeg"
    ) -> str:
        return await self.upload(relative_path, data, content_type)


class OSSStorageBackend(_BucketStorage):
    """Inject an OSS uploader returning the object's public or CDN URL."""


class R2StorageBackend(_BucketStorage):
    """Inject an R2 uploader returning the object's public or CDN URL."""


class MediaArchiver:
    def __init__(self, storage: StorageBackend, client: httpx.AsyncClient):
        self.storage = storage
        self.client = client

    @classmethod
    def from_config(cls, config: EngineConfig, client: httpx.AsyncClient):
        return cls(
            LocalStorageBackend(config.media_storage_dir, config.media_url_prefix),
            client,
        )

    async def _save(self, url: str) -> str | None:
        try:
            response = await self.client.get(url, follow_redirects=True)
            response.raise_for_status()
            mime = (
                response.headers.get("content-type", "image/jpeg")
                .split(";")[0]
                .strip()
                .lower()
            )
            extensions = {
                "image/jpeg": "jpg",
                "image/png": "png",
                "image/webp": "webp",
                "image/gif": "gif",
                "image/avif": "avif",
                "image/bmp": "bmp",
            }
            if not response.content or mime not in extensions:
                raise ValueError("Unsupported image response")
            digest = hashlib.sha256(response.content).hexdigest()
            return await self.storage.save(
                f"{digest}.{extensions[mime]}", response.content, mime
            )
        except Exception as exc:  # noqa: BLE001 - third-party storage failures are isolated per image
            logger.warning("Image archival failed (%s)", type(exc).__name__)
            return None

    async def archive(self, item: NormalizedContent) -> NormalizedContent:
        pictures = (
            item.media_urls[:4]
            if item.platform == Platform.XIAOHONGSHU
            and item.content_type == ContentType.IMAGE_POST
            else []
        )
        urls = list(dict.fromkeys(url for url in [item.cover_url, *pictures] if url))
        # Keep source-to-object correspondence if a middle picture failed last time.
        previous = item.raw_extra.get("archived_images", {})
        saved = {url: previous[url] for url in urls if previous.get(url)}
        pending = [url for url in urls if url not in saved]
        results = await asyncio.gather(*(self._save(url) for url in pending))
        saved.update(
            {
                url: result
                for url, result in zip(pending, results, strict=True)
                if result
            }
        )
        return item.model_copy(
            update={
                "cover_oss_url": saved.get(item.cover_url) or item.cover_oss_url,
                "raw_extra": {**item.raw_extra, "archived_images": saved},
                "media_oss_urls": [saved[url] for url in pictures if saved.get(url)]
                or item.media_oss_urls,
            }
        )
