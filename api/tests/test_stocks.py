import pytest
from sqlalchemy import func, select

from whypoint.models import Stock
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
