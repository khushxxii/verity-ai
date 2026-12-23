from functools import lru_cache

from verity.config import get_settings
from verity.storage.base import FileStorage, LocalStorage


@lru_cache
def get_storage() -> FileStorage:
    settings = get_settings()
    if settings.storage_backend == "s3":
        from verity.storage.s3 import S3Storage

        assert settings.s3_bucket is not None  # checked by Settings
        return S3Storage(settings.s3_bucket, settings.s3_region, settings.s3_endpoint_url)
    return LocalStorage(settings.storage_local_path)


__all__ = ["FileStorage", "LocalStorage", "get_storage"]
