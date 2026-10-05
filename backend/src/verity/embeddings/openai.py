from openai import APIError, APIStatusError, OpenAI

from verity.config import EMBEDDING_DIMENSIONS
from verity.embeddings.base import EmbeddingError, EmbeddingResult
from verity.errors import ConfigurationError


class OpenAIEmbedder:
    def __init__(self, client: OpenAI, model: str, batch_size: int):
        self._client = client
        self._model = model
        self._batch_size = batch_size

    @property
    def model_id(self) -> str:
        return f"openai:{self._model}:{EMBEDDING_DIMENSIONS}"

    def embed(self, texts: list[str]) -> EmbeddingResult:
        vectors: list[list[float]] = []
        tokens = 0
        for start in range(0, len(texts), self._batch_size):
            try:
                response = self._client.embeddings.create(
                    model=self._model,
                    input=texts[start : start + self._batch_size],
                    # The v3 models can shorten their vectors, which lets both providers share
                    # one column and one index.
                    dimensions=EMBEDDING_DIMENSIONS,
                )
            except APIStatusError as error:
                if error.status_code in (400, 401, 403, 404):
                    raise ConfigurationError(
                        "The embedding provider rejected the request. Check OPENAI_API_KEY and "
                        "EMBEDDING_MODEL."
                    ) from error
                raise EmbeddingError(f"status {error.status_code}") from error
            except APIError as error:
                raise EmbeddingError(type(error).__name__) from error
            vectors.extend(
                item.embedding for item in sorted(response.data, key=lambda item: item.index)
            )
            tokens += response.usage.total_tokens
        return EmbeddingResult(vectors, tokens)
