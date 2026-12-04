from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from tests.conftest import FakeDart
from whypoint.api.deps import get_dart_source
from whypoint.main import app
from whypoint.models import Stock
from whypoint.sources.dart import DartError, Disclosure
from whypoint.sources.stock_master import StockRow, load_stock_master, parse_kind_html


@pytest.fixture
def seeded(session):
    session.add_all(
        [
            Stock(code="005930", name="삼성전자", market="KOSPI"),
            Stock(code="006400", name="삼성SDI", market="KOSPI"),
            Stock(code="000660", name="SK하이닉스", market="KOSPI"),
            Stock(code="0175C0", name="유캐스트", market="KOSDAQ"),
        ]
    )
    session.commit()


def names(client, q: str) -> list[str]:
    response = client.get("/stocks/search", params={"q": q})
    assert response.status_code == 200
    return [s["name"] for s in response.json()]


def test_search_by_name_substring(client, auth_as, seeded, user_id):
    auth_as(user_id)
    assert sorted(names(client, "삼성")) == ["삼성SDI", "삼성전자"]
    assert names(client, "전자") == ["삼성전자"]


def test_search_is_case_insensitive_and_trims(client, auth_as, seeded, user_id):
    auth_as(user_id)
    assert names(client, "  sk하이 ") == ["SK하이닉스"]


def test_search_by_code_prefix_including_alphanumeric_codes(client, auth_as, seeded, user_id):
    auth_as(user_id)
    assert names(client, "0059") == ["삼성전자"]
    assert names(client, "0175c") == ["유캐스트"]


def test_search_result_shape(client, auth_as, seeded, user_id):
    auth_as(user_id)
    result = client.get("/stocks/search", params={"q": "005930"}).json()
    assert result == [{"code": "005930", "name": "삼성전자", "market": "KOSPI"}]


def test_search_caps_results_at_ten(client, auth_as, session, user_id):
    auth_as(user_id)
    session.add_all(
        Stock(code=f"9000{i:02d}", name=f"테스트{i}", market="KOSDAQ") for i in range(12)
    )
    session.commit()
    assert len(names(client, "테스트")) == 10


@pytest.mark.parametrize("q", ["", "   "])
def test_search_empty_query_returns_empty(client, auth_as, seeded, user_id, q):
    auth_as(user_id)
    assert names(client, q) == []


@pytest.mark.parametrize("q", ["%", "_", "%%"])
def test_search_escapes_like_wildcards(client, auth_as, seeded, user_id, q):
    auth_as(user_id)
    assert names(client, q) == []


def test_search_requires_auth(client):
    assert client.get("/stocks/search", params={"q": "삼성"}).status_code == 401


def test_load_stock_master_upserts_idempotently(session):
    rows = [StockRow("005930", "삼성전자", "KOSPI"), StockRow("0175C0", "유캐스트", "KOSDAQ")]
    assert load_stock_master(session, rows) == 2
    assert load_stock_master(session, rows) == 2
    assert session.scalar(select(func.count()).select_from(Stock)) == 2

    load_stock_master(session, [StockRow("005930", "삼성전자(주)", "KOSPI")])
    session.expire_all()
    assert session.get(Stock, "005930").name == "삼성전자(주)"


KIND_HTML = """
<html><body><table>
<tr><th>회사명</th><th>시장구분</th><th>종목코드</th><th>업종</th></tr>
<tr>
  <td>삼성전자</td>
  <td>
      유가
  </td>
  <td style="mso-number-format:'@';text-align:center;">005930</td>
  <td>통신 및 방송 장비 제조업</td>
</tr>
<tr><td>유캐스트</td><td>
   코스닥
</td><td style="text-align:center;">0175C0</td><td>x</td></tr>
<tr><td>에이치스틸</td><td>코넥스</td><td>0061P0</td><td>x</td></tr>
<tr><td>엑셀이 앞자리 0을 먹은 회사</td><td>유가</td><td>5930</td><td>x</td></tr>
<tr><td>알 수 없는 시장</td><td>기타</td><td>123456</td><td>x</td></tr>
</table></body></html>
"""


def test_parse_kind_html_maps_markets_and_keeps_alphanumeric_codes():
    rows = parse_kind_html(KIND_HTML)
    assert rows == [
        StockRow("005930", "삼성전자", "KOSPI"),
        StockRow("0175C0", "유캐스트", "KOSDAQ"),
        StockRow("0061P0", "에이치스틸", "KONEX"),
        StockRow("005930", "엑셀이 앞자리 0을 먹은 회사", "KOSPI"),
    ]


# --- GET /stocks/{code}/disclosures -------------------------------------------------


def _disc(rcept_no: str, title: str, day: int) -> Disclosure:
    return Disclosure(
        rcept_no=rcept_no,
        report_nm=title,
        rcept_date=date(2026, 12, day),
        url=f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}",
    )


@pytest.fixture
def with_corp(session):
    session.add_all(
        [
            Stock(code="005930", name="삼성전자", market="KOSPI", dart_corp_code="00126380"),
            Stock(code="006400", name="삼성SDI", market="KOSPI"),
        ]
    )
    session.commit()


def use_dart(source) -> None:
    app.dependency_overrides[get_dart_source] = lambda: source


def test_disclosures_newest_first_capped_at_three(client, auth_as, with_corp, user_id):
    auth_as(user_id)
    use_dart(
        FakeDart(
            {
                "00126380": [
                    _disc("1", "주요사항보고서", 1),
                    _disc("2", "분기보고서", 3),
                    _disc("3", "단일판매ㆍ공급계약체결", 4),
                    _disc("4", "기업설명회(IR)개최", 2),
                ]
            }
        )
    )
    response = client.get("/stocks/005930/disclosures")
    assert response.status_code == 200
    assert response.json() == [
        {
            "title": "단일판매ㆍ공급계약체결",
            "date": "2026-12-04",
            "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=3",
        },
        {
            "title": "분기보고서",
            "date": "2026-12-03",
            "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=2",
        },
        {
            "title": "기업설명회(IR)개최",
            "date": "2026-12-02",
            "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=4",
        },
    ]


def test_disclosures_use_seven_day_kst_window(client, auth_as, with_corp, user_id):
    auth_as(user_id)
    fake = FakeDart({})
    use_dart(fake)
    client.get("/stocks/005930/disclosures")
    ((corp, start, end),) = fake.calls
    assert corp == "00126380"
    assert end == datetime.now(ZoneInfo("Asia/Seoul")).date()
    assert (end - start).days == 7


def test_disclosures_empty_without_dart_key(client, auth_as, with_corp, user_id):
    auth_as(user_id)
    use_dart(None)
    response = client.get("/stocks/005930/disclosures")
    assert response.status_code == 200
    assert response.json() == []


def test_disclosures_empty_without_corp_code(client, auth_as, with_corp, user_id):
    auth_as(user_id)
    fake = FakeDart({"00126380": [_disc("1", "x", 1)]})
    use_dart(fake)
    assert client.get("/stocks/006400/disclosures").json() == []
    assert fake.calls == []


def test_disclosures_empty_for_unknown_or_malformed_code(client, auth_as, with_corp, user_id):
    auth_as(user_id)
    use_dart(FakeDart({}))
    for code in ("999999", "abc%20def", "x" * 200):
        response = client.get(f"/stocks/{code}/disclosures")
        assert response.status_code == 200
        assert response.json() == []


def test_disclosures_dart_error_is_swallowed_and_logged_safely(
    client, auth_as, with_corp, user_id, caplog
):
    auth_as(user_id)
    use_dart(FakeDart({"00126380": DartError("DART request failed")}))
    with caplog.at_level("WARNING"):
        response = client.get("/stocks/005930/disclosures")
    assert response.status_code == 200
    assert response.json() == []
    assert "DART request failed" in caplog.text


def test_disclosures_unexpected_exception_is_swallowed_without_leaking_text(
    client, auth_as, with_corp, user_id, caplog
):
    class Boom:
        def disclosures(self, corp_code, start, end):
            raise RuntimeError("https://opendart.fss.or.kr/x?crtfc_key=SECRETKEY")

    auth_as(user_id)
    use_dart(Boom())
    with caplog.at_level("WARNING"):
        response = client.get("/stocks/005930/disclosures")
    assert response.status_code == 200
    assert response.json() == []
    assert "RuntimeError" in caplog.text
    assert "SECRETKEY" not in caplog.text


def test_disclosures_include_non_important_titles(client, auth_as, with_corp, user_id):
    auth_as(user_id)
    use_dart(FakeDart({"00126380": [_disc("1", "임원ㆍ주요주주특정증권등소유상황보고서", 1)]}))
    titles = [d["title"] for d in client.get("/stocks/005930/disclosures").json()]
    assert titles == ["임원ㆍ주요주주특정증권등소유상황보고서"]


def test_disclosures_require_auth(client):
    assert client.get("/stocks/005930/disclosures").status_code == 401


def test_get_dart_source_none_without_key_and_cached_with_key(monkeypatch):
    from types import SimpleNamespace

    from whypoint.api import deps

    monkeypatch.setattr(deps, "get_settings", lambda: SimpleNamespace(dart_api_key=""))
    assert deps.get_dart_source() is None
    monkeypatch.setattr(deps, "get_settings", lambda: SimpleNamespace(dart_api_key="k"))
    first = deps.get_dart_source()
    assert first is not None and deps.get_dart_source() is first
    deps._dart_client.cache_clear()
