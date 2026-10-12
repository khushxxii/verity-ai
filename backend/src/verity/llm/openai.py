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
        fallback_model: str | None = None,
    ):
        self._provider = provider
        self._client = client
        self._model = model
        self._models = [model, fallback_model] if fallback_model else [model]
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
        messages = answer_messages(request)
        finish_reason = None
        for client, model, is_last in self._attempts():
            started = False
            try:
                with client.chat.completions.create(  # type: ignore[call-overload]
                    model=model,
                    messages=messages,
                    stream=True,
                    stream_options={"include_usage": True},
                    **self._options,
                ) as stream:
                    for event in stream:
                        if event.usage:
                            usage.add(
                                Usage(event.usage.prompt_tokens, event.usage.completion_tokens)
                            )
                        for choice in event.choices:
                            finish_reason = choice.finish_reason or finish_reason
                            if choice.delta.content:
                                started = True
                                yield choice.delta.content
                usage.model = model
                break
            except APIError as error:
                # Once text is on the screen, a second model cannot take over.
                if is_last or started:
                    raise _to_llm_error(error) from error
                _log_fallback(error)
        if finish_reason == "content_filter":
            raise LLMError("The model provider's content filter stopped this answer.")
        if finish_reason == "length":
            yield "\n\n*The answer was cut off at the length limit.*"

    def standalone_question(self, question: str, history: list[Turn], usage: Usage) -> str | None:
        for client, model, is_last in self._attempts():
            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=rewrite_messages(question, history),  # type: ignore[arg-type]
                    **self._options,
                )
            except APIError as error:
                if is_last:
                    raise _to_llm_error(error) from error
                _log_fallback(error)
                continue
            if response.usage:
                usage.add(Usage(response.usage.prompt_tokens, response.usage.completion_tokens))
            return (response.choices[0].message.content or "").strip()[:1000] or None
        return None

    def _attempts(self) -> Iterator[tuple[OpenAI, str, bool]]:
        """Each model to try. Only the last is worth waiting for, so only it is retried."""
        for model in self._models[:-1]:
            yield self._client.with_options(max_retries=0), model, False
        yield self._client, self._models[-1], True


def _log_fallback(error: APIError) -> None:
    status = error.status_code if isinstance(error, APIStatusError) else None
    logger.warning("llm_fallback", error_type=type(error).__name__, status=status)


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
