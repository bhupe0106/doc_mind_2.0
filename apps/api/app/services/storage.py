"""Document storage: local filesystem and S3-compatible object storage."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import shutil
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger("docmind.storage")


class StorageBackend(ABC):
    @abstractmethod
    async def save(self, key: str, data: bytes) -> None: ...

    @abstractmethod
    async def read(self, key: str) -> bytes: ...

    @abstractmethod
    async def delete(self, key: str) -> None: ...

    @abstractmethod
    async def exists(self, key: str) -> bool: ...

    @abstractmethod
    def path_hint(self, key: str) -> str | None: ...


class LocalStorage(StorageBackend):
    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or settings.storage_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        safe_key = key.replace("\\", "/").lstrip("/")
        candidate = (self.root / safe_key).resolve()
        if not str(candidate).startswith(str(self.root)):
            raise ValueError("Path traversal attempt blocked")
        if ".." in Path(safe_key).parts:
            raise ValueError("Path traversal attempt blocked")
        return candidate

    async def save(self, key: str, data: bytes) -> None:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        await asyncio.to_thread(tmp.write_bytes, data)
        await asyncio.to_thread(tmp.replace, path)

    async def read(self, key: str) -> bytes:
        return await asyncio.to_thread(self._resolve(key).read_bytes)

    async def delete(self, key: str) -> None:
        path = self._resolve(key)
        if path.exists():
            await asyncio.to_thread(path.unlink)

    async def exists(self, key: str) -> bool:
        return self._resolve(key).exists()

    def path_hint(self, key: str) -> str | None:
        return str(self._resolve(key))

    def storage_usage_bytes(self) -> int:
        total = 0
        for path in self.root.rglob("*"):
            if path.is_file():
                total += path.stat().st_size
        return total


class S3Storage(StorageBackend):
    def __init__(self) -> None:
        try:
            import boto3
            from botocore.config import Config
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("boto3 is required for S3 storage (pip install boto3)") from exc
        self._bucket = settings.s3_bucket
        if not self._bucket:
            raise RuntimeError("S3_BUCKET is required when STORAGE_PROVIDER=s3")
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url or None,
            aws_access_key_id=settings.s3_access_key or None,
            aws_secret_access_key=settings.s3_secret_key or None,
            region_name=settings.s3_region,
            config=Config(signature_version="s3v4", retries={"max_attempts": 3, "mode": "standard"}),
        )

    async def save(self, key: str, data: bytes) -> None:
        def _put() -> None:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=data,
                ContentType="application/octet-stream",
            )

        await asyncio.to_thread(_put)

    async def read(self, key: str) -> bytes:
        def _get() -> bytes:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
            return response["Body"].read()

        return await asyncio.to_thread(_get)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=key)

    async def exists(self, key: str) -> bool:
        def _head() -> bool:
            try:
                self._client.head_object(Bucket=self._bucket, Key=key)
                return True
            except Exception:
                return False

        return await asyncio.to_thread(_head)

    def path_hint(self, key: str) -> str | None:
        return None

    def presigned_url(self, key: str, expires: int = 900) -> str:
        return self._client.generate_presigned_url(
            "get_object", Params={"Bucket": self._bucket, "Key": key}, ExpiresIn=expires
        )


_backend: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _backend
    if _backend is None:
        _backend = S3Storage() if settings.storage_provider == "s3" else LocalStorage()
    return _backend


def build_storage_key(workspace_id: uuid.UUID, document_id: uuid.UUID, extension: str) -> str:
    return f"workspaces/{workspace_id}/documents/{document_id}/original.{extension}"


def checksum_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def reset_storage_cache() -> None:
    global _backend
    _backend = None


async def copy_to_temp(key: str, temp_dir: Path | None = None) -> Path:
    """Materialise a stored object for parsers that need a filesystem path."""
    backend = get_storage()
    hint = backend.path_hint(key)
    if hint and Path(hint).exists():
        return Path(hint)
    data = await backend.read(key)
    target_dir = temp_dir or settings.storage_root / "tmp"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{uuid.uuid4().hex}{Path(key).suffix}"
    target.write_bytes(data)
    return target


def ensure_dir(path: Path) -> None:
    shutil.os.makedirs(path, exist_ok=True)
