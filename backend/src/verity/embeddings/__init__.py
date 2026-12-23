from functools import lru_cache

from verity.config import get_settings
from verity.embeddings.base import Embedder, EmbeddingError, EmbeddingResult


@lru_cache
def get_embedder() -> Embedder:
    settings = get_settings()
    if settings.embedding_provider == "openai":
        from verity.embeddings.openai import OpenAIEmbedder
        from verity.openai_client import create_openai_client

        return OpenAIEmbedder(
            create_openai_client(settings), settings.embedding_model, settings.embedding_batch_size
        )
    from verity.embeddings.local import LocalEmbedder

    return LocalEmbedder(
        settings.embedding_model, settings.embedding_model_path, settings.embedding_batch_size
    )


__all__ = ["Embedder", "EmbeddingError", "EmbeddingResult", "get_embedder"]
