from datetime import date

import httpx
import pytest

from whypoint.sources.dart import DartClient, DartError, Disclosure, parse_list_response

KEY = "SECRETKEY123"


def _row(rcept_no="20261203000123", name="유상증자결정", dt="20261203"):
    return {
        "corp_code": "00126380",
        "corp_name": "삼성전자",
        "stock_code": "005930",
        "report_nm": name,
        "rcept_no": rcept_no,
        "flr_nm": "삼성전자",
        "rcept_dt": dt,
        "rm": "",
    }


def test_parse_sorts_ascending_and_builds_url():
    payload = {
        "status": "000",
        "message": "정상",
        "list": [_row("20261203000123", "B", "20261203"), _row("20261201000001", "A", "20261201")],
    }
    result = parse_list_response(payload)
    assert result == [
        Disclosure(
            "20261201000001",
            "A",
            date(2026, 12, 1),
            "https://dart.fss.or.kr/dsp/viewer.do?rcpNo=20261201000001",
        ),
        Disclosure(
            "20261203000123",
            "B",
            date(2026, 12, 3),
            "https://dart.fss.or.kr/dsp/viewer.do?rcpNo=20261203000123",
        ),
    ]


def test_parse_no_data_is_empty():
    assert parse_list_response({"status": "013", "message": "조회된 데이타가 없습니다."}) == []


def test_parse_error_status_raises_without_key():
    with pytest.raises(DartError) as exc:
        parse_list_response({"status": "020", "message": "요청 제한을 초과하였습니다."})
    assert "020" in str(exc.value)
    assert "crtfc_key" not in str(exc.value)


def test_parse_skips_malformed_rows():
    payload = {
        "status": "000",
        "list": [
            _row(dt="2026-12-03"),
            _row(dt="20261399"),
            _row(rcept_no=""),
            _row(name=""),
            _row("20261202000009", "ok", "20261202"),
        ],
    }
    result = parse_list_response(payload)
    assert [d.rcept_no for d in result] == ["20261202000009"]


def _client(handler):
    return DartClient(KEY, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_client_sends_expected_query():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(dict(request.url.params))
        return httpx.Response(200, json={"status": "000", "list": [_row()]})

    result = _client(handler).disclosures("00126380", date(2026, 11, 29), date(2026, 12, 4))
    assert seen["corp_code"] == "00126380"
    assert seen["bgn_de"] == "20261129"
    assert seen["end_de"] == "20261204"
    assert seen["crtfc_key"] == KEY
    assert seen["page_count"] == "100"
    assert len(result) == 1


def test_client_timeout_becomes_dart_error_without_key():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(DartError) as exc:
        _client(handler).disclosures("00126380", date(2026, 11, 29), date(2026, 12, 4))
    assert KEY not in str(exc.value)
    assert exc.value.__cause__ is None
    assert exc.value.__suppress_context__


def test_client_http_500_becomes_dart_error_without_key():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    with pytest.raises(DartError) as exc:
        _client(handler).disclosures("00126380", date(2026, 11, 29), date(2026, 12, 4))
    assert KEY not in str(exc.value)
    assert exc.value.__cause__ is None


def test_client_non_json_body_becomes_dart_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>")

    with pytest.raises(DartError):
        _client(handler).disclosures("00126380", date(2026, 11, 29), date(2026, 12, 4))
