import io
import zipfile

import httpx
import pytest

from whypoint.sources.dart import DartClient, DartError, extract_text

KEY = "SECRET-KEY-123"


def make_zip(members: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in members.items():
            z.writestr(name, data.encode("utf-8") if isinstance(data, str) else data)
    return buf.getvalue()


def test_extract_text_strips_tags_and_collapses_whitespace():
    z = make_zip({"a.xml": "<DOCUMENT><P>유상증자  결정</P><P>사유</P></DOCUMENT>"})
    assert "유상증자 결정 사유" in extract_text(z)


def test_extract_text_includes_every_text_member_and_skips_others():
    z = make_zip({"a.xml": "<P>첫째</P>", "b.html": "<p>둘째</p>", "img.png": b"\x89PNG"})
    text = extract_text(z)
    assert "첫째" in text and "둘째" in text and "PNG" not in text


def test_extract_text_falls_back_to_cp949():
    z = make_zip({"a.xml": "<P>유상증자</P>".encode("cp949")})
    assert "유상증자" in extract_text(z)


def test_extract_text_bad_zip_raises():
    with pytest.raises(DartError):
        extract_text(b"not a zip")


def test_extract_text_empty_result_raises():
    with pytest.raises(DartError):
        extract_text(make_zip({"a.xml": "<DOCUMENT>  </DOCUMENT>", "x.bin": b"abc"}))


def client_with(handler) -> DartClient:
    return DartClient(KEY, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_document_text_success_sends_key_and_rcept_no():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=make_zip({"a.xml": "<P>본문</P>"}))

    assert client_with(handler).document_text("2026120400001") == "본문"
    params = seen[0].url.params
    assert params["crtfc_key"] == KEY and params["rcept_no"] == "2026120400001"
    assert seen[0].url.path.endswith("/document.xml")


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500, text="boom"), httpx.Response(200, json={"status": "014"})],
)
def test_document_text_errors_are_key_free(response):
    with pytest.raises(DartError) as exc:
        client_with(lambda r: response).document_text("1")
    assert KEY not in str(exc.value)
    assert exc.value.__cause__ is None


def test_document_text_transport_error_is_key_free():
    def handler(request):
        raise httpx.ConnectError(f"cannot reach {request.url}")

    with pytest.raises(DartError) as exc:
        client_with(handler).document_text("1")
    assert KEY not in str(exc.value) and exc.value.__cause__ is None
