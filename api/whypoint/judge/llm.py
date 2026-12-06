"""LLM seam for the reason judge: structured-JSON client protocol, Anthropic and OpenAI impls."""

import json
from dataclasses import dataclass
from typing import Any, Protocol

import anthropic
import openai


class LlmError(Exception):
    """Any LLM failure. Messages carry the exception type name and HTTP status only, never a key,
    request or response body. `status_code` is set for HTTP errors from the API."""

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code

    @property
    def is_auth(self) -> bool:
        return self.status_code in (401, 403)


@dataclass(frozen=True)
class LlmResult:
    data: dict
    input_tokens: int
    output_tokens: int


class LlmClient(Protocol):
    def complete_json(
        self, *, model: str, system: str, user: str, schema: dict, max_tokens: int = 1024
    ) -> LlmResult: ...


class AnthropicLlm:
    def __init__(self, api_key: str, *, client: Any | None = None, timeout: float = 30.0):
        self._client = client or anthropic.Anthropic(
            api_key=api_key, timeout=timeout, max_retries=1
        )

    def complete_json(
        self, *, model: str, system: str, user: str, schema: dict, max_tokens: int = 1024
    ) -> LlmResult:
        try:
            # Haiku 5.5: no temperature/top_p/top_k/thinking/prefill; effort + json_schema only.
            response = self._client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={
                    "effort": "low",
                    "format": {"type": "json_schema", "schema": schema},
                },
            )
            if response.stop_reason == "refusal":
                raise LlmError("LLM refused the request")
            text = next((b.text for b in response.content if b.type == "text"), None)
            if text is None:
                raise LlmError("LLM returned no text")
            data = json.loads(text)
            if not isinstance(data, dict):
                raise LlmError("LLM returned non-object JSON")
            return LlmResult(
                data=data,
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
            )
        except LlmError:
            raise
        except anthropic.APIStatusError as e:
            raise LlmError(
                f"LLM request failed: {type(e).__name__} status={e.status_code}",
                status_code=e.status_code,
            ) from None
        except Exception as e:
            # APIError (connection/timeout) and anything malformed in the response handling
            # (AttributeError, TypeError from json.loads, bad shapes): type name only.
            raise LlmError(f"LLM request or response failed: {type(e).__name__}") from None


# GPT-6 Luna is a reasoning model (default effort medium): reasoning tokens count against
# max_completion_tokens, so keep effort low and leave headroom above the JSON answer's budget.
_OPENAI_REASONING_EFFORT = "low"
_OPENAI_REASONING_HEADROOM = 2048


class OpenAiLlm:
    def __init__(self, api_key: str, *, client: Any | None = None, timeout: float = 30.0):
        self._client = client or openai.OpenAI(api_key=api_key, timeout=timeout, max_retries=1)

    def complete_json(
        self, *, model: str, system: str, user: str, schema: dict, max_tokens: int = 1024
    ) -> LlmResult:
        try:
            response = self._client.chat.completions.create(
                model=model,
                max_completion_tokens=max_tokens + _OPENAI_REASONING_HEADROOM,
                reasoning_effort=_OPENAI_REASONING_EFFORT,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "result", "schema": schema, "strict": True},
                },
            )
            choice = response.choices[0]
            if choice.finish_reason == "length":
                raise LlmError("LLM output truncated at the token limit")
            if getattr(choice.message, "refusal", None):
                raise LlmError("LLM refused the request")
            text = choice.message.content
            if not isinstance(text, str):
                raise LlmError("LLM returned no text")
            data = json.loads(text)
            if not isinstance(data, dict):
                raise LlmError("LLM returned non-object JSON")
            return LlmResult(
                data=data,
                input_tokens=response.usage.prompt_tokens,
                output_tokens=response.usage.completion_tokens,
            )
        except LlmError:
            raise
        except openai.APIStatusError as e:
            raise LlmError(
                f"LLM request failed: {type(e).__name__} status={e.status_code}",
                status_code=e.status_code,
            ) from None
        except Exception as e:
            raise LlmError(f"LLM request or response failed: {type(e).__name__}") from None


def make_llm(provider: str, anthropic_key: str | None, openai_key: str | None) -> LlmClient | None:
    """The client for the configured provider, or None when that provider has no key."""
    if provider == "openai":
        return OpenAiLlm(openai_key) if openai_key else None
    return AnthropicLlm(anthropic_key) if anthropic_key else None
