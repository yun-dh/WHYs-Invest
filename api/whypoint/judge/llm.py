"""LLM seam for the reason judge: a tiny structured-JSON client protocol plus the Anthropic impl."""

import json
from dataclasses import dataclass
from typing import Any, Protocol

import anthropic


class LlmError(Exception):
    """Any LLM failure. Messages are key-free by construction."""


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
            api_key=api_key, timeout=timeout, max_retries=2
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
        except (anthropic.APIError, ValueError):
            raise LlmError("LLM request failed") from None
