from datetime import UTC, date, datetime

import pytest

from whypoint.models import Alert, Position, ReasonCard, Stock


def _position(session, user, reason=None):
    position = Position(
        user_id=user, stock_code="005930", status="open", opened_at=date(2026, 11, 1)
    )
    if reason:
        position.reason_cards.append(
            ReasonCard(version=1, types=reason[0], memo=reason[1], keywords=[], status="keep")
        )
    session.add(position)
    session.flush()
    return position


def _alert(session, position, trade_date, created_at, kind="price_stop"):
    alert = Alert(
        user_id=position.user_id,
        position_id=position.id,
        kind=kind,
        basis="close",
        trade_date=trade_date,
        payload={"threshold": 96, "observed": 95, "close": 95, "preset": None},
        created_at=created_at,
    )
    session.add(alert)
    session.flush()
    return alert


@pytest.fixture
def data(session):
    session.add(Stock(code="005930", name="삼성전자", market="KOSPI"))
    mine = _position(session, "user-1", reason=(["earnings"], "HBM"))
    older = _alert(session, mine, date(2026, 12, 2), datetime(2026, 12, 3, tzinfo=UTC))
    newer = _alert(session, mine, date(2026, 12, 3), datetime(2026, 12, 4, tzinfo=UTC), "chart")
    theirs = _position(session, "user-2")
    other = _alert(session, theirs, date(2026, 12, 3), datetime(2026, 12, 4, tzinfo=UTC))
    session.commit()
    return {"older": older.id, "newer": newer.id, "other": other.id}


def test_lists_own_alerts_newest_first_with_stock_and_reason(client, auth_as, data):
    auth_as("user-1")
    body = client.get("/alerts").json()
    assert [a["id"] for a in body] == [data["newer"], data["older"]]
    first = body[0]
    assert first["stock_name"] == "삼성전자"
    assert first["stock_code"] == "005930"
    assert first["kind"] == "chart"
    assert first["trade_date"] == "2026-12-03"
    assert (first["threshold"], first["observed"], first["close"]) == (96, 95, 95)
    assert first["reason_types"] == ["earnings"]
    assert first["reason_memo"] == "HBM"
    assert first["read_at"] is None


def test_other_users_alerts_are_invisible(client, auth_as, data):
    auth_as("user-3")
    assert client.get("/alerts").json() == []
    assert client.get("/alerts/unread-count").json() == {"count": 0}


def test_mark_read_reduces_unread_count(client, auth_as, data):
    auth_as("user-1")
    assert client.get("/alerts/unread-count").json() == {"count": 2}
    assert client.post(f"/alerts/{data['older']}/read").status_code == 204
    assert client.get("/alerts/unread-count").json() == {"count": 1}
    read = next(a for a in client.get("/alerts").json() if a["id"] == data["older"])
    assert read["read_at"] is not None


def test_marking_read_twice_keeps_first_read_time(client, auth_as, data):
    auth_as("user-1")
    client.post(f"/alerts/{data['older']}/read")
    first = next(a for a in client.get("/alerts").json() if a["id"] == data["older"])["read_at"]
    assert client.post(f"/alerts/{data['older']}/read").status_code == 204
    again = next(a for a in client.get("/alerts").json() if a["id"] == data["older"])["read_at"]
    assert again == first


def test_cannot_mark_other_users_alert_read(client, auth_as, data):
    auth_as("user-1")
    assert client.post(f"/alerts/{data['other']}/read").status_code == 404


def test_unknown_alert_is_404(client, auth_as, data):
    auth_as("user-1")
    assert client.post("/alerts/nope/read").status_code == 404


def test_alerts_require_auth(client):
    assert client.get("/alerts").status_code == 401


def _disclosure(session, position, created_at):
    alert = Alert(
        user_id=position.user_id,
        position_id=position.id,
        kind="disclosure",
        basis="20261203000123",
        trade_date=date(2026, 12, 3),
        payload={"title": "주요사항보고서", "url": "https://dart.example/1", "label": "주요 공시"},
        created_at=created_at,
    )
    session.add(alert)
    session.flush()
    return alert


def test_disclosure_alert_has_disclosure_fields_and_null_price_fields(
    client, auth_as, session, data
):
    position = session.query(Position).filter_by(user_id="user-1").one()
    disclosure = _disclosure(session, position, datetime(2026, 12, 5, tzinfo=UTC))
    session.commit()
    auth_as("user-1")
    response = client.get("/alerts")
    assert response.status_code == 200
    item = next(a for a in response.json() if a["id"] == disclosure.id)
    assert item["kind"] == "disclosure"
    assert item["basis"] == "20261203000123"
    assert item["title"] == "주요사항보고서"
    assert item["url"] == "https://dart.example/1"
    assert item["label"] == "주요 공시"
    assert item["threshold"] is None
    assert item["observed"] is None
    assert item["close"] is None
    assert item["preset"] is None


def test_price_alert_keeps_fields_and_new_fields_are_null(client, auth_as, data):
    auth_as("user-1")
    item = next(a for a in client.get("/alerts").json() if a["id"] == data["older"])
    assert (item["threshold"], item["observed"], item["close"]) == (96, 95, 95)
    assert item["basis"] == "close"
    assert item["title"] is None
    assert item["url"] is None
    assert item["label"] is None


def test_unread_count_includes_disclosure_alerts(client, auth_as, session, data):
    position = session.query(Position).filter_by(user_id="user-1").one()
    _disclosure(session, position, datetime(2026, 12, 5, tzinfo=UTC))
    session.commit()
    auth_as("user-1")
    assert client.get("/alerts/unread-count").json() == {"count": 3}


def test_position_list_counts_only_own_unread_alerts(client, auth_as, data, session):
    auth_as("user-1")
    assert client.get("/positions").json()[0]["unread_alerts"] == 2
    session.get(Alert, data["older"]).read_at = datetime(2026, 12, 5, tzinfo=UTC)
    session.commit()
    assert client.get("/positions").json()[0]["unread_alerts"] == 1
