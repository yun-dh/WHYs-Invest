import io
import zipfile

import httpx
import pytest

from whypoint.models import Stock
from whypoint.sources import dart_corp_codes
from whypoint.sources.dart import DartError
from whypoint.sources.dart_corp_codes import (
    fetch_corp_code_map,
    load_corp_codes,
    main,
    parse_corp_code_xml,
)

KEY = "SECRETKEY123"

SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<result>
<list><corp_code>00126380</corp_code><corp_name>삼성전자</corp_name>
<stock_code>005930</stock_code><modify_date>20240101</modify_date></list>
<list><corp_code>00164779</corp_code><corp_name>SK하이닉스</corp_name>
<stock_code>000660</stock_code><modify_date>20240101</modify_date></list>
<list><corp_code>00999999</corp_code><corp_name>비상장회사</corp_name>
<stock_code> </stock_code><modify_date>20240101</modify_date></list>
</result>""".encode()


def _zip(content: bytes, name: str = "CORPCODE.xml") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(name, content)
    return buf.getvalue()


def _client(body: bytes, status: int = 200, seen: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_parse_drops_unlisted_companies():
    assert parse_corp_code_xml(SAMPLE_XML) == {"005930": "00126380", "000660": "00164779"}


def test_parse_drops_empty_stock_code_element():
    xml = (
        b"<result><list><corp_code>00000001</corp_code><stock_code/></list>"
        b"<list><corp_code>00000002</corp_code></list></result>"
    )
    assert parse_corp_code_xml(xml) == {}


def test_parse_rejects_malformed_xml():
    with pytest.raises(DartError):
        parse_corp_code_xml(b"<result><list>")


def test_fetch_unzips_and_parses():
    seen: list[httpx.Request] = []
    mapping = fetch_corp_code_map(KEY, client=_client(_zip(SAMPLE_XML), seen=seen))
    assert mapping == {"005930": "00126380", "000660": "00164779"}
    assert seen[0].url.params["crtfc_key"] == KEY


def test_fetch_non_zip_body_is_dart_error_without_key():
    body = b'{"status":"010","message":"unregistered key"}'
    with pytest.raises(DartError) as exc:
        fetch_corp_code_map(KEY, client=_client(body))
    assert KEY not in str(exc.value)


def test_fetch_http_error_hides_key():
    with pytest.raises(DartError) as exc:
        fetch_corp_code_map(KEY, client=_client(b"", status=500))
    assert KEY not in str(exc.value)
    assert exc.value.__cause__ is None
    assert exc.value.__suppress_context__


def test_fetch_network_error_hides_key():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("failed", request=request)

    client = httpx.Client(transport=httpx.MockTransport(boom))
    with pytest.raises(DartError) as exc:
        fetch_corp_code_map(KEY, client=client)
    assert KEY not in str(exc.value)
    assert exc.value.__cause__ is None


def test_fetch_rejects_oversized_decompressed_xml(monkeypatch):
    monkeypatch.setattr(dart_corp_codes, "_MAX_UNZIPPED_BYTES", 1000)
    big = b"<result>" + b"<!-- x -->" * 500 + b"</result>"
    with pytest.raises(DartError):
        fetch_corp_code_map(KEY, client=_client(_zip(big)))


def test_fetch_empty_zip_is_dart_error():
    buf = io.BytesIO()
    zipfile.ZipFile(buf, "w").close()
    with pytest.raises(DartError):
        fetch_corp_code_map(KEY, client=_client(buf.getvalue()))


def test_load_fills_only_known_stocks_and_is_idempotent(session):
    session.add_all(
        [
            Stock(code="005930", name="삼성전자", market="KOSPI"),
            Stock(code="035720", name="카카오", market="KOSPI"),
        ]
    )
    session.commit()
    mapping = {"005930": "00126380", "000660": "00164779"}

    assert load_corp_codes(session, mapping) == 1
    assert load_corp_codes(session, mapping) == 1

    assert session.get(Stock, "005930").dart_corp_code == "00126380"
    assert session.get(Stock, "035720").dart_corp_code is None
    assert session.get(Stock, "000660") is None


def test_load_updates_changed_corp_code(session):
    session.add(Stock(code="005930", name="삼성전자", market="KOSPI", dart_corp_code="00000000"))
    session.commit()
    assert load_corp_codes(session, {"005930": "00126380"}) == 1
    assert session.get(Stock, "005930").dart_corp_code == "00126380"


def test_main_without_key_returns_1(monkeypatch, capsys):
    class NoKey:
        dart_api_key = None
        database_url = "sqlite://"

    monkeypatch.setattr(dart_corp_codes, "get_settings", lambda: NoKey())
    assert main() == 1
    assert capsys.readouterr().out.strip()
