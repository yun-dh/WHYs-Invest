from datetime import date

import pytest

from tests.conftest import FakePrices
from whypoint.api.deps import get_price_source
from whypoint.holdings.service import record_buy, record_sell
from whypoint.main import app
from whypoint.models import SellRule, Stock
from whypoint.reasons.service import add_reason_version

D1 = date(2026, 1, 1)
D2 = date(2026, 1, 31)


@pytest.fixture(autouse=True)
def stocks(session):
    session.add_all(
        [
            Stock(code="005930", name="삼성전자", market="KOSPI"),
            Stock(code="000660", name="SK하이닉스", market="KOSPI"),
        ]
    )
    session.commit()


def use_prices(source) -> None:
    app.dependency_overrides[get_price_source] = lambda: source


class RaisingPrices:
    def latest_close(self, codes):
        raise RuntimeError("source exploded")


def test_list_open_with_prices(client, auth_as, session, user_id):
    auth_as(user_id)
    record_buy(session, user_id, "005930", D1, 1000, 10)
    record_buy(session, user_id, "005930", D2, 2000, 10)
    use_prices(FakePrices({"005930": 1650}))

    items = client.get("/positions").json()

    assert len(items) == 1
    item = items[0]
    assert item["stock_code"] == "005930"
    assert item["stock_name"] == "삼성전자"
    assert item["held_qty"] == 20
    assert item["avg_cost"] == 1500.0
    assert item["current_price"] == 1650
    assert item["return_pct"] == pytest.approx(10.0)


def test_list_missing_price_returns_nulls_not_error(client, auth_as, session, user_id):
    auth_as(user_id)
    record_buy(session, user_id, "005930", D1, 1000, 10)
    use_prices(FakePrices({}))

    response = client.get("/positions")

    assert response.status_code == 200
    assert response.json()[0]["current_price"] is None
    assert response.json()[0]["return_pct"] is None


def test_list_price_source_exception_returns_nulls(client, auth_as, session, user_id):
    auth_as(user_id)
    record_buy(session, user_id, "005930", D1, 1000, 10)
    use_prices(RaisingPrices())

    response = client.get("/positions")

    assert response.status_code == 200
    assert response.json()[0]["current_price"] is None
    assert response.json()[0]["avg_cost"] == 1000.0


def test_list_looks_up_all_prices_in_one_call(client, auth_as, session, user_id):
    auth_as(user_id)
    record_buy(session, user_id, "005930", D1, 1000, 10)
    record_buy(session, user_id, "000660", D1, 2000, 10)
    source = FakePrices({"005930": 1, "000660": 2})
    use_prices(source)

    client.get("/positions")

    assert len(source.calls) == 1
    assert sorted(source.calls[0]) == ["000660", "005930"]


def test_list_scopes_to_user(client, auth_as, session, user_id, other_user_id):
    record_buy(session, other_user_id, "005930", D1, 1000, 10)
    auth_as(user_id)
    assert client.get("/positions").json() == []


def test_list_closed_has_no_price_and_is_not_in_the_default_list(
    client, auth_as, session, user_id
):
    auth_as(user_id)
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    record_sell(session, user_id, position.id, D2, 1100, 10, "other")
    source = FakePrices({"005930": 5000})
    use_prices(source)

    assert client.get("/positions").json() == []
    closed = client.get("/positions?status=closed").json()

    assert len(closed) == 1
    assert closed[0]["status"] == "closed"
    assert closed[0]["held_qty"] == 0
    assert closed[0]["current_price"] is None
    assert closed[0]["return_pct"] is None
    assert source.calls == []


def test_list_without_reason_has_nulls(client, auth_as, session, user_id):
    auth_as(user_id)
    record_buy(session, user_id, "005930", D1, 1000, 10)
    item = client.get("/positions").json()[0]
    assert item["reason_types"] == []
    assert item["reason_memo"] is None
    assert item["reason_status"] is None
    assert item["has_sell_rule"] is False


def test_list_shows_latest_reason_and_rule_flag(client, auth_as, session, user_id):
    auth_as(user_id)
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    add_reason_version(session, user_id, position.id, ["earnings"], "처음", None)
    add_reason_version(session, user_id, position.id, ["theme", "chart"], "바뀜", None)
    session.add(SellRule(position_id=position.id, target_price=2000))
    session.commit()

    item = client.get("/positions").json()[0]

    assert item["reason_types"] == ["theme", "chart"]
    assert item["reason_memo"] == "바뀜"
    assert item["reason_status"] == "keep"
    assert item["has_sell_rule"] is True


def test_list_rejects_unknown_status(client, auth_as, user_id):
    auth_as(user_id)
    assert client.get("/positions?status=pending").status_code == 422


def test_list_requires_auth(client):
    assert client.get("/positions").status_code == 401


def test_detail_includes_current_price_and_return(client, auth_as, session, user_id):
    auth_as(user_id)
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    use_prices(FakePrices({"005930": 1100}))

    body = client.get(f"/positions/{position.id}").json()

    assert body["current_price"] == 1100
    assert body["return_pct"] == pytest.approx(10.0)


def test_detail_survives_a_failing_price_source(client, auth_as, session, user_id):
    auth_as(user_id)
    position = record_buy(session, user_id, "005930", D1, 1000, 10)
    use_prices(RaisingPrices())

    response = client.get(f"/positions/{position.id}")

    assert response.status_code == 200
    assert response.json()["current_price"] is None
