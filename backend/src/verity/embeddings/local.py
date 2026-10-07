"""Local embeddings with an ONNX build of a Sentence Transformers model."""

import threading
from pathlib import Path
from typing import Any

from verity.config import EMBEDDING_DIMENSIONS
from verity.embeddings.base import EmbeddingResult
from verity.errors import ConfigurationError


class LocalEmbedder:
    def __init__(self, model: str, model_path: Path | None, batch_size: int):
        self._model_name = model
        self._model_path = model_path
        self._batch_size = batch_size
        self._model: Any = None
        self._lock = threading.Lock()

    @property
    def model_id(self) -> str:
        return f"local:{self._model_name}"

    def _load(self) -> Any:
        # Loaded on first use, because the API process only needs it once someone asks a question.
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding

                try:
                    self._model = TextEmbedding(
                        self._model_name,
                        specific_model_path=str(self._model_path) if self._model_path else None,
                    )
                except Exception as error:
                    raise ConfigurationError(
                        "The local embedding model could not be loaded. Allow a first download "
                        "from Hugging Face or set EMBEDDING_MODEL_PATH."
                    ) from error
            return self._model

    def embed(self, texts: list[str]) -> EmbeddingResult:
        vectors = [
            vector.tolist() for vector in self._load().embed(texts, batch_size=self._batch_size)
        ]
        if vectors and len(vectors[0]) != EMBEDDING_DIMENSIONS:
            raise ConfigurationError(
                f"{self._model_name} produces {len(vectors[0])} dimensions, but the database "
                f"stores {EMBEDDING_DIMENSIONS}."
            )
        return EmbeddingResult(vectors)
