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


def test_settings_defaults(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    s = Settings(_env_file=None)
    assert s.judge_model == "claude-haiku-5-5"
    assert s.doc_max_chars == 8000
    assert s.anthropic_api_key is None


def _status_error(code):
    request = httpx.Request("POST", "https://x")
    response = httpx.Response(code, request=request, text="body with sk-ant-secret-123")
    cls = anthropic.AuthenticationError if code == 401 else anthropic.InternalServerError
    return cls("boom sk-ant-secret-123", response=response, body=None)


def test_error_message_has_type_and_status_but_no_key_or_body():
    with pytest.raises(LlmError) as info:
        _call(StubClient(error=_status_error(401)))
    msg = str(info.value)
    assert "AuthenticationError" in msg and "401" in msg
    assert info.value.status_code == 401
    assert KEY not in msg and "body" not in msg

    conn = anthropic.APIConnectionError(request=httpx.Request("POST", "https://x"))
    with pytest.raises(LlmError) as info:
        _call(StubClient(error=conn))
    assert "APIConnectionError" in str(info.value) and info.value.status_code is None


@pytest.mark.parametrize(
    "response",
    [
        None,
        SimpleNamespace(stop_reason="end_turn", content=None, usage=None),
        _resp(text=123),
        _resp(content=[SimpleNamespace(type="text", text=None)]),
        SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text='{"a": 1}')],
        ),  # no usage
        _resp(content=[object()]),
    ],
)
def test_malformed_response_shapes_become_llm_error(response):
    with pytest.raises(LlmError) as info:
        _call(StubClient(response))
    assert KEY not in str(info.value)


def test_unexpected_sdk_exception_becomes_llm_error():
    with pytest.raises(LlmError) as info:
        _call(StubClient(error=RuntimeError("sk-ant-secret-123")))
    assert "RuntimeError" in str(info.value) and KEY not in str(info.value)


def test_client_uses_single_retry():
    assert AnthropicLlm(KEY)._client.max_retries == 1
