from collections.abc import Iterator
from typing import Any

from openai import (
    APIConnectionError,
    APIError,
    APIStatusError,
    AuthenticationError,
    NotFoundError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)

from verity.llm.base import AnswerRequest, LLMError, Turn, Usage
from verity.llm.prompts import answer_messages, rewrite_messages
from verity.logs import get_logger

logger = get_logger(__name__)


class OpenAIGenerator:
    """Uses Chat Completions, which Ollama, Groq and other compatible servers also offer."""

    def __init__(
        self,
        client: OpenAI,
        model: str,
        max_output_tokens: int,
        temperature: float | None = None,
        reasoning_effort: str | None = None,
        provider: str = "openai",
    ):
        self._provider = provider
        self._client = client
        self._model = model
        self._options: dict[str, Any] = {"max_completion_tokens": max_output_tokens}
        # Models differ in which of these they accept, so each is sent only when configured.
        if temperature is not None:
            self._options["temperature"] = temperature
        if reasoning_effort is not None:
            self._options["reasoning_effort"] = reasoning_effort

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def model(self) -> str:
        return self._model

    def stream(self, request: AnswerRequest, usage: Usage) -> Iterator[str]:
        finish_reason = None
        try:
            with self._client.chat.completions.create(  # type: ignore[call-overload]
                model=self._model,
                messages=answer_messages(request),
                stream=True,
                stream_options={"include_usage": True},
                **self._options,
            ) as stream:
                for event in stream:
                    if event.usage:
                        usage.add(Usage(event.usage.prompt_tokens, event.usage.completion_tokens))
                    for choice in event.choices:
                        finish_reason = choice.finish_reason or finish_reason
                        if choice.delta.content:
                            yield choice.delta.content
        except APIError as error:
            raise _to_llm_error(error) from error
        if finish_reason == "content_filter":
            raise LLMError("The model provider's content filter stopped this answer.")
        if finish_reason == "length":
            yield "\n\n*The answer was cut off at the length limit.*"

    def standalone_question(self, question: str, history: list[Turn], usage: Usage) -> str | None:
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=rewrite_messages(question, history),  # type: ignore[arg-type]
                **self._options,
            )
        except APIError as error:
            raise _to_llm_error(error) from error
        if response.usage:
            usage.add(Usage(response.usage.prompt_tokens, response.usage.completion_tokens))
        return (response.choices[0].message.content or "").strip()[:1000] or None


# Reported as rate limits, but waiting a minute does not help.
_SPENT = {
    "insufficient_quota",
    "project_spend_limit_exceeded",
    "organization_spend_limit_exceeded",
}


def _to_llm_error(error: APIError) -> LLMError:
    # The provider's own message can quote the prompt, so it is neither logged nor shown.
    status = error.status_code if isinstance(error, APIStatusError) else None
    logger.error("llm_request_failed", error_type=type(error).__name__, status=status)
    if error.code in _SPENT:
        return LLMError("The assistant has reached its usage limit with the model provider.")
    match error:
        case AuthenticationError() | PermissionDeniedError():
            return LLMError("The model provider rejected the API key. Ask an admin to check it.")
        case NotFoundError():
            return LLMError("The configured model was not found. Ask an admin to check LLM_MODEL.")
        case RateLimitError():
            return LLMError("The model provider is limiting requests. Try again in a minute.")
        case APIConnectionError():
            return LLMError("The model provider could not be reached. Try again shortly.")
        case _:
            return LLMError("The model provider returned an error. Try again shortly.")
