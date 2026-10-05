import array
import hashlib
from typing import Any

from redis import Redis, RedisError

from verity.embeddings.base import Embedder, EmbeddingResult
from verity.logs import get_logger

logger = get_logger(__name__)


class CachedQueryEmbedder:
    """Caches query vectors in Redis under a hash, so the question itself is never stored there.

    Meant for single queries. Documents are embedded once and need no cache.
    """

    def __init__(self, inner: Embedder, redis: Redis, ttl_seconds: int = 3600):
        self._inner = inner
        self._redis = redis
        self._ttl = ttl_seconds

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    def embed(self, texts: list[str]) -> EmbeddingResult:
        if len(texts) != 1:
            return self._inner.embed(texts)
        digest = hashlib.sha256(f"{self.model_id}\n{texts[0]}".encode()).hexdigest()
        key = f"embedding:{digest}"
        try:
            cached: Any = self._redis.get(key)
        except RedisError:
            logger.warning("embedding_cache_unavailable")
            return self._inner.embed(texts)
        if cached:
            return EmbeddingResult([array.array("f", cached).tolist()])
        result = self._inner.embed(texts)
        try:
            self._redis.set(key, array.array("f", result.vectors[0]).tobytes(), ex=self._ttl)
        except RedisError:
            logger.warning("embedding_cache_unavailable")
        return result
