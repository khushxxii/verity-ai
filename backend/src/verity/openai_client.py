from openai import OpenAI

from verity.config import Settings
from verity.errors import ConfigurationError


def create_openai_client(settings: Settings) -> OpenAI:
    if settings.openai_api_key is None:
        raise ConfigurationError(
            "OPENAI_API_KEY is not set. Add it to the environment, or set LLM_PROVIDER=extractive "
            "to try the application without a language model."
        )
    return OpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        base_url=settings.openai_base_url,
        timeout=settings.llm_timeout_seconds,
        max_retries=2,
    )
