import logging
from datetime import UTC, date, datetime

from whypoint.alerts.push import PushGone, PushStats, push_payload, send_pending_pushes
from whypoint.models import Alert, Position, PushSubscription, Stock

BODY = {
    "reason_weaken": "산 이유를 약하게 할 수 있는 공시가 있어요",
    "price_target": "정해 둔 목표가·손절가에 닿았어요",
    "price_stop": "정해 둔 목표가·손절가에 닿았어요",
    "chart": "정해 둔 차트 조건에 닿았어요 (종가 기준)",
}


class Fake:
    def __init__(self, gone=(), error=None):
        self.sent: list[tuple[str, dict]] = []
        self.gone = set(gone)
        self.error = error

    def __call__(self, sub, payload):
        if sub.endpoint in self.gone:
            raise PushGone()
        if self.error:
            raise self.error
        self.sent.append((sub.endpoint, payload))


def _position(session, user="user-1", status="open", code="005930", name="삼성전자"):
    if session.get(Stock, code) is None:
        session.add(Stock(code=code, name=name, market="KOSPI"))
    p = Position(user_id=user, stock_code=code, status=status, opened_at=date(2026, 11, 1))
    session.add(p)
    session.flush()
    return p


def _alert(session, p, kind="chart", read=False):
    a = Alert(
        user_id=p.user_id,
        position_id=p.id,
        kind=kind,
        basis="close",
        trade_date=date(2026, 12, 12),
        read_at=datetime.now(UTC) if read else None,
    )
    session.add(a)
    session.flush()
    return a


def _sub(session, endpoint="https://push/a", user="user-1"):
    session.add(PushSubscription(user_id=user, endpoint=endpoint, p256dh="k", auth="a"))
    session.flush()


def test_payload_copy():
    for kind, body in BODY.items():
        assert push_payload(kind, "삼성전자") == {
            "title": "삼성전자",
            "body": body,
            "url": "/alerts",
        }


def test_one_push_per_position_highest_priority(session):
    p = _position(session)
    _sub(session)
    alerts = [_alert(session, p, k) for k in ("chart", "price_stop", "reason_weaken")]
    fake = Fake()
    stats = send_pending_pushes(session, fake)
    assert len(fake.sent) == 1
    assert fake.sent[0][1]["body"] == BODY["reason_weaken"]
    assert all(a.pushed_at is not None for a in alerts)
    assert stats == PushStats(sent=1)


def test_two_positions_two_pushes(session):
    _sub(session)
    _alert(session, _position(session))
    _alert(session, _position(session, code="000660", name="SK하이닉스"))
    fake = Fake()
    send_pending_pushes(session, fake)
    assert sorted(pl["title"] for _, pl in fake.sent) == ["SK하이닉스", "삼성전자"]


def test_disclosure_untouched(session):
    p = _position(session)
    _sub(session)
    a = _alert(session, p, "disclosure")
    fake = Fake()
    send_pending_pushes(session, fake)
    assert fake.sent == []
    assert a.pushed_at is None


def test_read_alert_stamped_not_sent(session):
    p = _position(session)
    _sub(session)
    a = _alert(session, p, read=True)
    fake = Fake()
    send_pending_pushes(session, fake)
    assert fake.sent == []
    assert a.pushed_at is not None


def test_closed_position_not_sent(session):
    p = _position(session, status="closed")
    _sub(session)
    a = _alert(session, p)
    fake = Fake()
    send_pending_pushes(session, fake)
    assert fake.sent == []
    assert a.pushed_at is not None


def test_no_subscription_stamped(session):
    a = _alert(session, _position(session))
    fake = Fake()
    send_pending_pushes(session, fake)
    assert fake.sent == []
    assert a.pushed_at is not None


def test_other_users_subscription_not_used(session):
    _sub(session, "https://push/mine")
    _sub(session, "https://push/other", user="user-2")
    _alert(session, _position(session))
    fake = Fake()
    send_pending_pushes(session, fake)
    assert [e for e, _ in fake.sent] == ["https://push/mine"]


def test_gone_subscription_deleted_other_still_sent(session):
    _sub(session, "https://push/dead")
    _sub(session, "https://push/live")
    _alert(session, _position(session))
    fake = Fake(gone={"https://push/dead"})
    stats = send_pending_pushes(session, fake)
    assert [e for e, _ in fake.sent] == ["https://push/live"]
    assert [s.endpoint for s in session.query(PushSubscription)] == ["https://push/live"]
    assert stats.gone == 1 and stats.sent == 1


def test_send_error_logged_type_only(session, caplog):
    _sub(session)
    a = _alert(session, _position(session))
    caplog.set_level(logging.DEBUG)
    stats = send_pending_pushes(session, Fake(error=RuntimeError("secret-url")))
    assert a.pushed_at is not None
    assert stats.failed == 1 and stats.sent == 0
    assert "secret-url" not in caplog.text


def test_second_run_sends_nothing(session):
    _sub(session)
    _alert(session, _position(session))
    fake = Fake()
    send_pending_pushes(session, fake)
    send_pending_pushes(session, fake)
    assert len(fake.sent) == 1


def test_webpush_sender_passes_ttl_timeout_and_vapid(monkeypatch):
    import pywebpush

    from whypoint.alerts.push import make_webpush_sender

    calls = []
    monkeypatch.setattr(pywebpush, "webpush", lambda **kw: calls.append(kw))
    sub = PushSubscription(user_id="u", endpoint="https://push/x", p256dh="k", auth="a")
    make_webpush_sender("priv", "https://site")(sub, {"title": "t"})
    (kw,) = calls
    assert kw["ttl"] == 43200 and kw["timeout"] == 10
    assert kw["vapid_private_key"] == "priv" and kw["vapid_claims"] == {"sub": "https://site"}


def test_webpush_timeout_takes_failed_path(session, monkeypatch):
    import pywebpush
    import requests

    from whypoint.alerts.push import make_webpush_sender

    def boom(**kw):
        raise requests.Timeout("https://push/secret")

    monkeypatch.setattr(pywebpush, "webpush", boom)
    _sub(session)
    a = _alert(session, _position(session))
    stats = send_pending_pushes(session, make_webpush_sender("priv", "https://site"))
    assert stats.failed == 1 and stats.sent == 0 and a.pushed_at is not None
