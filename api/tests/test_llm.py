import json
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from whypoint.core.config import Settings
from whypoint.judge.llm import AnthropicLlm, LlmError, LlmResult

KEY = "sk-ant-secret-123"
SCHEMA = {"type": "object", "properties": {"a": {"type": "integer"}}}


class StubClient:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.kwargs = None
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.kwargs = kw
        if self.error:
            raise self.error
        return self.response


def _resp(text='{"a": 1}', stop_reason="end_turn", content=None):
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=content if content is not None else [SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=11, output_tokens=7),
    )


def _call(client):
    llm = AnthropicLlm(KEY, client=client)
    return llm.complete_json(model="claude-haiku-5-5", system="sys", user="usr", schema=SCHEMA)


def test_sends_structured_output_request():
    client = StubClient(_resp())
    _call(client)
    kw = client.kwargs
    assert kw["model"] == "claude-haiku-5-5"
    assert kw["max_tokens"] == 1024
    assert kw["system"] == "sys"
    assert kw["messages"] == [{"role": "user", "content": "usr"}]
    assert kw["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert kw["output_config"]["effort"] == "low"
    for banned in ("temperature", "top_p", "top_k", "thinking"):
        assert banned not in kw


def test_parses_json_text_and_usage():
    assert _call(StubClient(_resp())) == LlmResult(data={"a": 1}, input_tokens=11, output_tokens=7)


def test_refusal_raises_llm_error():
    with pytest.raises(LlmError):
        _call(StubClient(_resp(text="{}", stop_reason="refusal")))


def test_invalid_json_raises_llm_error():
    with pytest.raises(LlmError):
        _call(StubClient(_resp(text="not json")))


def test_non_object_json_raises_llm_error():
    with pytest.raises(LlmError):
        _call(StubClient(_resp(text=json.dumps([1, 2]))))


def test_no_text_block_raises_llm_error():
    with pytest.raises(LlmError):
        _call(StubClient(_resp(content=[SimpleNamespace(type="thinking")])))


def test_api_error_raises_llm_error_without_key():
    err = anthropic.APIConnectionError(request=httpx.Request("POST", "https://x"))
    with pytest.raises(LlmError) as info:
        _call(StubClient(error=err))
    assert KEY not in str(info.value)
    assert info.value.__cause__ is None


def test_settings_defaults():
    s = Settings(_env_file=None)
    assert s.judge_model == "claude-haiku-5-5"
    assert s.doc_max_chars == 8000
    assert s.anthropic_api_key is None
