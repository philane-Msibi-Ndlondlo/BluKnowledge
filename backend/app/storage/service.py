from __future__ import annotations

import os
import hashlib
from pathlib import Path, PurePosixPath
from typing import Protocol


class StorageError(RuntimeError):
    """A sanitized storage failure safe to classify at the service boundary."""


class ObjectStorage(Protocol):
    provider_name: str

    def put_bytes(self, object_key: str, content: bytes, media_type: str) -> None: ...
    def read_bytes(self, object_key: str) -> bytes: ...
    def delete(self, object_key: str) -> None: ...
    def presign_download(self, object_key: str, expires_seconds: int) -> str | None: ...
    def list_keys(self, prefix: str = "") -> list[str]: ...


def _validated_key(object_key: str) -> PurePosixPath:
    key = PurePosixPath(object_key)
    if key.is_absolute() or not key.parts or any(part in {"", ".", ".."} for part in key.parts):
        raise StorageError("Invalid object key")
    return key


class LocalObjectStorage:
    provider_name = "local"

    def __init__(self, root: Path | str | None = None):
        configured = root or os.getenv("LOCAL_STORAGE_ROOT", "./data/private-objects")
        self.root = Path(configured).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _path(self, object_key: str) -> Path:
        key = _validated_key(object_key)
        target = self.root.joinpath(*key.parts).resolve()
        if self.root not in target.parents:
            raise StorageError("Invalid object key")
        return target

    def put_bytes(self, object_key: str, content: bytes, media_type: str) -> None:
        del media_type
        target = self._path(object_key)
        try:
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            temporary = target.with_suffix(f"{target.suffix}.uploading")
            temporary.write_bytes(content)
            temporary.chmod(0o600)
            temporary.replace(target)
        except OSError as exc:
            raise StorageError("Unable to store object") from exc

    def read_bytes(self, object_key: str) -> bytes:
        try:
            return self._path(object_key).read_bytes()
        except OSError as exc:
            raise StorageError("Unable to read object") from exc

    def delete(self, object_key: str) -> None:
        target = self._path(object_key)
        try:
            target.unlink(missing_ok=True)
            parent = target.parent
            while parent != self.root:
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent
        except OSError as exc:
            raise StorageError("Unable to delete object") from exc

    def presign_download(self, object_key: str, expires_seconds: int) -> str | None:
        del object_key, expires_seconds
        return None

    def list_keys(self, prefix: str = "") -> list[str]:
        if prefix:
            _validated_key(prefix)
        return sorted(
            str(path.relative_to(self.root)).replace(os.sep, "/")
            for path in self.root.rglob("*")
            if path.is_file() and not path.name.endswith(".uploading")
            and (not prefix or str(path.relative_to(self.root)).replace(os.sep, "/").startswith(prefix))
        )


class R2ObjectStorage:
    provider_name = "r2"

    def __init__(self):
        import boto3
        from botocore.config import Config

        required = {
            "R2_ENDPOINT_URL": os.getenv("R2_ENDPOINT_URL"),
            "R2_ACCESS_KEY_ID": os.getenv("R2_ACCESS_KEY_ID"),
            "R2_SECRET_ACCESS_KEY": os.getenv("R2_SECRET_ACCESS_KEY"),
            "R2_BUCKET": os.getenv("R2_BUCKET"),
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise StorageError(f"Missing R2 configuration: {', '.join(missing)}")
        self.bucket = required["R2_BUCKET"]
        self.client = boto3.client(
            "s3",
            endpoint_url=required["R2_ENDPOINT_URL"],
            aws_access_key_id=required["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=required["R2_SECRET_ACCESS_KEY"],
            region_name="auto",
            config=Config(connect_timeout=5, read_timeout=30, retries={"max_attempts": 3, "mode": "standard"}),
        )

    def put_bytes(self, object_key: str, content: bytes, media_type: str) -> None:
        _validated_key(object_key)
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=object_key,
                Body=content,
                ContentType=media_type,
                Metadata={"sha256": hashlib.sha256(content).hexdigest()},
            )
        except Exception as exc:
            raise StorageError("Unable to store object") from exc

    def read_bytes(self, object_key: str) -> bytes:
        _validated_key(object_key)
        try:
            return self.client.get_object(Bucket=self.bucket, Key=object_key)["Body"].read()
        except Exception as exc:
            raise StorageError("Unable to read object") from exc

    def delete(self, object_key: str) -> None:
        _validated_key(object_key)
        try:
            self.client.delete_object(Bucket=self.bucket, Key=object_key)
        except Exception as exc:
            raise StorageError("Unable to delete object") from exc

    def presign_download(self, object_key: str, expires_seconds: int) -> str | None:
        _validated_key(object_key)
        try:
            return self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": object_key},
                ExpiresIn=max(1, min(expires_seconds, 900)),
            )
        except Exception as exc:
            raise StorageError("Unable to create download URL") from exc

    def list_keys(self, prefix: str = "") -> list[str]:
        if prefix:
            _validated_key(prefix)
        try:
            keys: list[str] = []
            paginator = self.client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
                keys.extend(item["Key"] for item in page.get("Contents", []))
            return sorted(keys)
        except Exception as exc:
            raise StorageError("Unable to list private objects") from exc


def get_object_storage() -> ObjectStorage:
    provider = os.getenv("OBJECT_STORAGE_PROVIDER", "local").lower()
    if provider == "local":
        return LocalObjectStorage()
    if provider == "r2":
        return R2ObjectStorage()
    raise StorageError("Unsupported object storage provider")
