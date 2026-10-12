from functools import lru_cache

from verity.config import get_settings
from verity.embeddings import get_embedder
from verity.llm.base import AnswerGenerator


@lru_cache
def get_generator() -> AnswerGenerator:
    settings = get_settings()
    if settings.llm_provider == "extractive":
        from verity.llm.extractive import ExtractiveGenerator

        return ExtractiveGenerator(get_embedder())
    from verity.llm.openai import OpenAIGenerator
    from verity.openai_client import create_llm_client

    return OpenAIGenerator(
        create_llm_client(settings),
        settings.llm_model,
        settings.llm_max_output_tokens,
        settings.llm_temperature,
        settings.llm_reasoning_effort,
        settings.llm_provider,
        settings.llm_fallback_model,
    )


__all__ = ["AnswerGenerator", "get_generator"]
