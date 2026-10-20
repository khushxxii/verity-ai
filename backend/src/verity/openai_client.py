"""Clients for OpenAI and for the servers that speak its protocol."""

from openai import OpenAI
from pydantic import SecretStr

from verity.config import Settings
from verity.errors import ConfigurationError


def create_openai_client(settings: Settings) -> OpenAI:
    return _client(settings, "OPENAI_API_KEY", settings.openai_api_key, settings.openai_base_url)


def create_llm_client(settings: Settings) -> OpenAI:
    """The client of the provider that writes answers. Embeddings may use another one."""
    match settings.llm_provider:
        case "ollama":
            # Ollama ignores the key, but the client insists on one.
            return _client(settings, "", SecretStr("ollama"), settings.ollama_base_url)
        case "groq":
            return _client(settings, "GROQ_API_KEY", settings.groq_api_key, settings.groq_base_url)
        case _:
            return create_openai_client(settings)


def _client(
    settings: Settings, key_name: str, key: SecretStr | None, base_url: str | None
) -> OpenAI:
    if key is None:
        raise ConfigurationError(
            f"{key_name} is not set. Add it to the environment, or set LLM_PROVIDER=ollama to use "
            "a free model on your own machine."
        )
    return OpenAI(
        api_key=key.get_secret_value(),
        base_url=base_url,
        timeout=settings.llm_timeout_seconds,
        max_retries=2,
    )
