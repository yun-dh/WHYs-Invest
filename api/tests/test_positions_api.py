from datetime import date

import pytest

from whypoint.models import Alert, Position, Stock


@pytest.fixture(autouse=True)
def stocks(session):
    session.add(Stock(code="005930", name="삼성전자", market="KOSPI"))
    session.commit()


BUY = {"stock_code": "005930", "traded_at": "2026-01-01", "price": 1000, "qty": 10}
FULL_BUY = BUY | {
    "reason": {"types": ["earnings", "theme"], "memo": "실적 좋아짐", "source_title": None},
    "sell_rule": {"target_price": 1500, "stop_price": 800, "notify_on_weaken": True},
}


def buy(client, payload=BUY):
    response = client.post("/positions/buy", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_shadow_enrichment_is_not_exposed_by_the_api(client, auth_as, user_id, session):
    from tests.conftest import FakeLlm
    from whypoint.judge.service import enrich_pending

    auth_as(user_id)
    pid = buy(client, FULL_BUY)["id"]
    llm = FakeLlm([{"summary": "LLM요약", "keywords": ["k"], "weaken_conditions": "LLM조건"}])
    assert enrich_pending(session, llm, "m").enriched == 1
    session.commit()

    response = client.get(f"/positions/{pid}")
    assert response.status_code == 200
    reason = response.json()["reason"]
    for field in ("ai_summary", "keywords", "weaken_conditions"):
        assert field not in reason
    assert "LLM요약" not in response.text and "LLM조건" not in response.text


def test_buy_with_reason_and_rule_in_one_shot(client, auth_as, user_id):
    auth_as(user_id)
    body = buy(client, FULL_BUY)

    assert body["stock_name"] == "삼성전자"
    assert body["status"] == "open"
    assert body["held_qty"] == 10
    assert body["avg_cost"] == 1000.0
    assert body["reason"]["version"] == 1
    assert body["reason"]["types"] == ["earnings", "theme"]
    assert body["reason"]["memo"] == "실적 좋아짐"
    assert body["sell_rule"]["target_price"] == 1500
    assert body["sell_rule"]["stop_price"] == 800
    assert len(body["trades"]) == 1


def test_buy_without_reason_is_allowed(client, auth_as, user_id):
    auth_as(user_id)
    body = buy(client)
    assert body["reason"] is None
    assert body["sell_rule"] is None


def test_second_buy_with_reason_adds_a_version(client, auth_as, user_id):
    auth_as(user_id)
    first = buy(client, FULL_BUY)
    second = buy(client, FULL_BUY | {"traded_at": "2026-01-02", "price": 2000})
    assert second["id"] == first["id"]
    assert second["reason"]["version"] == 2
    assert second["held_qty"] == 20
    assert second["avg_cost"] == 1500.0


def test_buy_requires_auth(client):
    assert client.post("/positions/buy", json=BUY).status_code == 401


def test_buy_unknown_stock_is_404(client, auth_as, user_id):
    auth_as(user_id)
    assert client.post("/positions/buy", json=BUY | {"stock_code": "999999"}).status_code == 404


def test_other_users_position_is_404_on_every_route(client, auth_as, user_id, other_user_id):
    auth_as(user_id)
    pid = buy(client, FULL_BUY)["id"]

    auth_as(other_user_id)
    reason = {"types": ["theme"], "memo": None, "source_title": None}
    sale = {"traded_at": "2026-01-05", "price": 1100, "qty": 1, "sell_reason": "other"}
    responses = [
        client.get(f"/positions/{pid}"),
        client.put(f"/positions/{pid}/reason", json=reason),
        client.put(f"/positions/{pid}/sell-rule", json={"target_price": 2000}),
        client.post(f"/positions/{pid}/sell", json=sale),
        client.delete(f"/positions/{pid}"),
    ]
    assert [r.status_code for r in responses] == [404] * 5

    auth_as(user_id)
    assert client.get(f"/positions/{pid}").status_code == 200


@pytest.mark.parametrize(
    "payload",
    [
        BUY | {"reason": {"types": ["astrology"]}},
        BUY | {"reason": {"types": []}},
        BUY | {"sell_rule": {"chart_preset": "moon_phase"}},
        BUY | {"sell_rule": {"chart_preset": "drop_pct"}},
        BUY | {"price": 0},
        BUY | {"qty": -3},
    ],
)
def test_invalid_buy_payloads_are_422(client, auth_as, user_id, payload):
    auth_as(user_id)
    assert client.post("/positions/buy", json=payload).status_code == 422


def test_invalid_sell_reason_is_422(client, auth_as, user_id):
    auth_as(user_id)
    pid = buy(client)["id"]
    sale = {"traded_at": "2026-01-05", "price": 1100, "qty": 1, "sell_reason": "because"}
    assert client.post(f"/positions/{pid}/sell", json=sale).status_code == 422


def test_selling_more_than_held_is_400_and_changes_nothing(client, auth_as, user_id):
    auth_as(user_id)
    pid = buy(client)["id"]
    sale = {"traded_at": "2026-01-05", "price": 1100, "qty": 11, "sell_reason": "other"}
    assert client.post(f"/positions/{pid}/sell", json=sale).status_code == 400
    body = client.get(f"/positions/{pid}").json()
    assert body["held_qty"] == 10
    assert len(body["trades"]) == 1


def test_full_sell_closes_the_position(client, auth_as, user_id):
    auth_as(user_id)
    pid = buy(client, FULL_BUY)["id"]
    sale = {"traded_at": "2026-01-31", "price": 1500, "qty": 10, "sell_reason": "target_hit"}
    response = client.post(f"/positions/{pid}/sell", json=sale)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "closed"
    assert body["held_qty"] == 0
    assert body["avg_cost"] is None


def test_replacing_reason_and_rule(client, auth_as, user_id):
    auth_as(user_id)
    pid = buy(client, FULL_BUY)["id"]
    new_reason = {"types": ["dividend"], "memo": "배당", "source_title": None}
    body = client.put(f"/positions/{pid}/reason", json=new_reason).json()
    assert body["reason"]["version"] == 2
    assert body["reason"]["types"] == ["dividend"]
    body = client.put(
        f"/positions/{pid}/sell-rule",
        json={"chart_preset": "drop_pct", "chart_param": 10, "notify_on_weaken": False},
    ).json()
    assert body["sell_rule"]["chart_preset"] == "drop_pct"
    assert body["sell_rule"]["target_price"] is None
    assert body["sell_rule"]["notify_on_weaken"] is False


def test_delete_returns_204_then_404(client, auth_as, user_id):
    auth_as(user_id)
    pid = buy(client, FULL_BUY)["id"]
    assert client.delete(f"/positions/{pid}").status_code == 204
    assert client.get(f"/positions/{pid}").status_code == 404


def test_additional_buy_does_not_overwrite_an_existing_sell_rule(client, auth_as, user_id):
    auth_as(user_id)
    buy(client, FULL_BUY)
    second = buy(
        client,
        BUY | {"traded_at": "2026-01-02", "sell_rule": {"notify_on_weaken": False}},
    )
    assert second["sell_rule"]["target_price"] == 1500
    assert second["sell_rule"]["stop_price"] == 800
    assert second["sell_rule"]["notify_on_weaken"] is True


def test_additional_buy_sets_a_rule_when_the_position_has_none(client, auth_as, user_id):
    auth_as(user_id)
    buy(client)
    second = buy(
        client,
        BUY | {"traded_at": "2026-01-02", "sell_rule": {"target_price": 2000}},
    )
    assert second["sell_rule"]["target_price"] == 2000


def _weaken(session, pid, card_id):
    session.add(
        Alert(
            user_id=session.get(Position, pid).user_id,
            position_id=pid,
            kind="reason_weaken",
            basis="R1",
            trade_date=date(2026, 12, 10),
            payload={"reason_card_id": card_id},
        )
    )
    session.commit()


def _listed_status(client, pid):
    return next(p for p in client.get("/positions").json() if p["id"] == pid)["reason_status"]


def _weakened(client, session, user_id):
    auth_as_pid = buy(client, FULL_BUY)["id"]
    card = session.get(Position, auth_as_pid).reason_cards[-1]
    _weaken(session, auth_as_pid, card.id)
    return auth_as_pid


def test_position_list_reason_status_review_until_keep(client, auth_as, user_id, session):
    auth_as(user_id)
    pid = _weakened(client, session, user_id)
    assert _listed_status(client, pid) == "review"
    aid = session.query(Alert).filter_by(position_id=pid).one().id
    assert client.post(f"/alerts/{aid}/action", json={"action": "keep"}).status_code == 204
    assert _listed_status(client, pid) == "keep"


def test_detail_reason_status_review(client, auth_as, user_id, session):
    auth_as(user_id)
    pid = buy(client, FULL_BUY)["id"]
    assert client.get(f"/positions/{pid}").json()["reason"]["status"] == "keep"
    card = session.get(Position, pid).reason_cards[-1]
    _weaken(session, pid, card.id)
    assert client.get(f"/positions/{pid}").json()["reason"]["status"] == "review"


def test_saving_new_reason_records_edit_reason_and_clears_badge(client, auth_as, user_id, session):
    auth_as(user_id)
    pid = _weakened(client, session, user_id)
    new_reason = {"types": ["dividend"], "memo": "배당", "source_title": None}
    assert client.put(f"/positions/{pid}/reason", json=new_reason).status_code == 200
    session.expire_all()
    assert session.query(Alert).filter_by(position_id=pid).one().user_action == "edit_reason"
    assert _listed_status(client, pid) == "keep"


def test_invalid_reason_records_nothing(client, auth_as, user_id, session):
    auth_as(user_id)
    pid = _weakened(client, session, user_id)
    bad = {"types": [], "memo": None, "source_title": None}
    assert client.put(f"/positions/{pid}/reason", json=bad).status_code in (400, 422)
    session.expire_all()
    assert session.query(Alert).filter_by(position_id=pid).one().user_action is None


def test_saving_sell_rule_records_edit_rule(client, auth_as, user_id, session):
    auth_as(user_id)
    pid = _weakened(client, session, user_id)
    rule = {"stop_price": 700, "notify_on_weaken": True}
    assert client.put(f"/positions/{pid}/sell-rule", json=rule).status_code == 200
    session.expire_all()
    assert session.query(Alert).filter_by(position_id=pid).one().user_action == "edit_rule"
