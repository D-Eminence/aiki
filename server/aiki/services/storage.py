"""File storage: local disk or any S3-compatible bucket."""
from __future__ import annotations

import io
import os
import re
from pathlib import Path
from typing import BinaryIO

from ..config import get_settings


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _p(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("bad key")
        return p

    def put(self, key: str, data: bytes):
        p = self._p(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def get(self, key: str) -> bytes:
        return self._p(key).read_bytes()

    def open(self, key: str) -> BinaryIO:
        return open(self._p(key), "rb")

    def delete(self, key: str):
        try:
            self._p(key).unlink()
        except FileNotFoundError:
            pass


class S3Storage:
    def __init__(self):
        import boto3
        s = get_settings()
        self.bucket = s.s3_bucket
        from botocore.config import Config
        # Supabase Storage (https://<project>.storage.supabase.co/storage/v1/s3), MinIO and most S3-compatible stores
        # need path-style URLs and Signature Version 4.
        cfg = Config(signature_version="s3v4", s3={"addressing_style": "path" if s.s3_force_path_style and s.s3_endpoint_url else "auto"},
                     retries={"max_attempts": 3, "mode": "standard"}, connect_timeout=10, read_timeout=60)
        self.c = boto3.client("s3", region_name=s.s3_region or None, endpoint_url=s.s3_endpoint_url or None,
                              aws_access_key_id=s.s3_access_key or None, aws_secret_access_key=s.s3_secret_key or None, config=cfg)

    def put(self, key: str, data: bytes):
        self.c.put_object(Bucket=self.bucket, Key=key, Body=data)

    def get(self, key: str) -> bytes:
        return self.c.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def open(self, key: str) -> BinaryIO:
        return io.BytesIO(self.get(key))

    def delete(self, key: str):
        self.c.delete_object(Bucket=self.bucket, Key=key)


_store = None


def get_storage():
    global _store
    if _store is None:
        s = get_settings()
        _store = S3Storage() if s.storage_backend == "s3" else LocalStorage(s.storage_dir)
    return _store


def reset_storage():
    global _store
    _store = None


def safe_name(name: str) -> str:
    name = os.path.basename(name or "file").strip().replace("\x00", "")
    name = re.sub(r"[\\/:*?\"<>|\r\n\t]", "_", name)
    return (name or "file")[:120]
