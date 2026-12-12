from datetime import UTC, date, datetime, timedelta

import pytest

from whypoint.alerts.weaken import (
    WEAKEN_KIND,
    create_weaken_alerts,
    needs_review,
    parse_since,
    record_weaken_response,
)
from whypoint.models import Alert, Judgment, NewsItem, Position, ReasonCard, SellRule, Stock

SINCE = datetime(2026, 12, 12, tzinfo=UTC)
AFTER = SINCE + timedelta(hours=1)


def _stock(session):
    if session.get(Stock, "005930") is None:
        session.add(Stock(code="005930", name="삼성전자", market="KOSPI"))


def _position(session, user="user-1", status="open", versions=1):
    _stock(session)
    position = Position(
        user_id=user, stock_code="005930", status=status, opened_at=date(2026, 11, 1)
    )
    for v in range(1, versions + 1):
        position.reason_cards.append(
            ReasonCard(version=v, types=["earnings"], memo="HBM", keywords=[], status="keep")
        )
    session.add(position)
    session.flush()
    return position


def _news(session, rcept="R1"):
    news = session.query(NewsItem).filter_by(content_hash=f"dart:{rcept}").first()
    if news is None:
        news = NewsItem(
            source="dart",
            stock_code="005930",
            title="단일판매ㆍ공급계약체결",
            url=f"https://dart.example/{rcept}",
            published_at=date(2026, 12, 10),
            content_hash=f"dart:{rcept}",
        )
        session.add(news)
        session.flush()
    return news


def _judgment(session, card, news, label="weaken", verified=True, conf=0.9, at=AFTER, pv="v1"):
    j = Judgment(
        reason_card_id=card.id,
        news_item_id=news.id,
        label=label,
        quote="공급계약 해지",
        confidence=conf,
        quote_verified=verified,
        model="m",
        prompt_version=pv,
        rationale="r",
        raw_output="{}",
        created_at=at,
    )
    session.add(j)
    session.flush()
    return j


def _alerts(session):
    return session.query(Alert).all()


def test_creates_alert_for_candidate_without_disclosure_alert(session):
    p = _position(session)
    news = _news(session)
    j = _judgment(session, p.reason_cards[-1], news)
    assert create_weaken_alerts(session, SINCE) == 1
    (a,) = _alerts(session)
    assert a.kind == "reason_weaken"
    assert a.basis == "R1"
    assert a.trade_date == news.published_at
    assert a.judgment_id == j.id
    assert a.payload["quote"] == j.quote
    assert a.payload["reason_card_id"] == p.reason_cards[-1].id
    assert a.payload["title"] == news.title
    assert a.payload["url"] == news.url
    assert a.read_at is None
    assert a.user_id == p.user_id


def test_converts_existing_disclosure_alert_and_marks_unread(session):
    p = _position(session)
    news = _news(session)
    old = datetime(2026, 12, 11, tzinfo=UTC)
    existing = Alert(
        user_id=p.user_id,
        position_id=p.id,
        kind="disclosure",
        basis="R1",
        trade_date=news.published_at,
        payload={"title": "t", "url": "u", "label": "공급계약"},
        created_at=old,
        read_at=old,
    )
    session.add(existing)
    session.flush()
    j = _judgment(session, p.reason_cards[-1], news)
    assert create_weaken_alerts(session, SINCE) == 1
    (a,) = _alerts(session)
    assert a.id == existing.id
    assert a.kind == "reason_weaken"
    assert a.judgment_id == j.id
    assert a.read_at is None
    assert a.created_at.replace(tzinfo=UTC) > old
    assert a.payload["label"] == "공급계약"
    assert a.payload["quote"] == j.quote
    assert a.payload["reason_card_id"] == p.reason_cards[-1].id


def test_conversion_clears_pushed_at(session):
    p = _position(session)
    news = _news(session)
    old = datetime(2026, 12, 11, tzinfo=UTC)
    session.add(
        Alert(
            user_id=p.user_id,
            position_id=p.id,
            kind="disclosure",
            basis="R1",
            trade_date=news.published_at,
            payload={},
            created_at=old,
            pushed_at=old,
        )
    )
    session.flush()
    _judgment(session, p.reason_cards[-1], news)
    assert create_weaken_alerts(session, SINCE) == 1
    (a,) = _alerts(session)
    assert a.kind == "reason_weaken"
    assert a.pushed_at is None


def test_rerun_is_idempotent(session):
    p = _position(session)
    _judgment(session, p.reason_cards[-1], _news(session))
    assert create_weaken_alerts(session, SINCE) == 1
    assert create_weaken_alerts(session, SINCE) == 0
    assert len(_alerts(session)) == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"label": "support"},
        {"verified": False},
        {"conf": 0.69},
    ],
)
def test_skips_non_candidates(session, kwargs):
    p = _position(session)
    _judgment(session, p.reason_cards[-1], _news(session), **kwargs)
    assert create_weaken_alerts(session, SINCE) == 0


def test_skips_judgments_before_since(session):
    p = _position(session)
    _judgment(session, p.reason_cards[-1], _news(session), at=SINCE - timedelta(seconds=1))
    assert create_weaken_alerts(session, SINCE) == 0


def test_skips_older_reason_version(session):
    p = _position(session, versions=2)
    _judgment(session, p.reason_cards[0], _news(session))
    assert create_weaken_alerts(session, SINCE) == 0


def test_skips_closed_position_and_opt_out(session):
    closed = _position(session, user="u-closed", status="closed")
    _judgment(session, closed.reason_cards[-1], _news(session))
    assert create_weaken_alerts(session, SINCE) == 0

    opted = _position(session, user="u-opt")
    opted.sell_rule = SellRule(notify_on_weaken=False)
    _judgment(session, opted.reason_cards[-1], _news(session))
    assert create_weaken_alerts(session, SINCE) == 0


def test_no_sell_rule_means_notify(session):
    p = _position(session)
    assert p.sell_rule is None
    _judgment(session, p.reason_cards[-1], _news(session))
    assert create_weaken_alerts(session, SINCE) == 1


def test_same_disclosure_after_reason_edit_is_not_realerted(session):
    p = _position(session, versions=2)
    news = _news(session)
    session.add(
        Alert(
            user_id=p.user_id,
            position_id=p.id,
            kind=WEAKEN_KIND,
            basis="R1",
            trade_date=news.published_at,
            payload={"reason_card_id": p.reason_cards[0].id},
        )
    )
    _judgment(session, p.reason_cards[-1], news)
    assert create_weaken_alerts(session, SINCE) == 0
    assert len(_alerts(session)) == 1


def test_each_user_gets_own_alert(session):
    p1 = _position(session, user="user-1")
    p2 = _position(session, user="user-2")
    news = _news(session)
    _judgment(session, p1.reason_cards[-1], news)
    _judgment(session, p2.reason_cards[-1], news)
    assert create_weaken_alerts(session, SINCE) == 2
    assert {a.user_id for a in _alerts(session)} == {"user-1", "user-2"}


def _weaken(session, p, card, action=None):
    a = Alert(
        user_id=p.user_id,
        position_id=p.id,
        kind=WEAKEN_KIND,
        basis=f"R{len(p.alerts)}",
        trade_date=date(2026, 12, 10),
        payload={"reason_card_id": card.id},
        user_action=action,
    )
    session.add(a)
    session.flush()
    session.refresh(p)
    return a


def test_needs_review(session):
    p = _position(session, versions=2)
    old, latest = p.reason_cards
    assert needs_review(p) is False
    _weaken(session, p, old)
    assert needs_review(p) is False  # alert is about an older card
    a = _weaken(session, p, latest)
    assert needs_review(p) is True
    a.user_action = "keep"
    assert needs_review(p) is False
    assert needs_review(_position(session, user="u2", versions=0)) is False
    a.user_action = None
    p.status = "closed"
    assert needs_review(p) is False  # sold: nothing left to edit


def test_record_response_sets_only_unresponded(session):
    p = _position(session)
    card = p.reason_cards[-1]
    pending = _weaken(session, p, card)
    done = _weaken(session, p, card, action="keep")
    price = Alert(
        user_id=p.user_id,
        position_id=p.id,
        kind="price_stop",
        basis="close",
        trade_date=date(2026, 12, 9),
        payload={},
    )
    session.add(price)
    session.flush()
    already_read = datetime(2026, 12, 1, tzinfo=UTC)
    done.read_at = already_read
    session.flush()
    assert record_weaken_response(session, p.id, "edit_rule") == 1
    session.refresh(pending)
    session.refresh(done)
    assert pending.user_action == "edit_rule"
    assert pending.read_at is not None
    assert done.read_at.replace(tzinfo=UTC) == already_read
    assert done.user_action == "keep"
    assert price.user_action is None


@pytest.mark.parametrize("raw", [None, "", "  ", "not-a-date", "2026-12-12T00:00:00"])
def test_parse_since_off(raw):
    assert parse_since(raw) is None


def test_parse_since_aware():
    assert parse_since("2026-12-12T00:00:00+09:00") == datetime(2026, 12, 11, 15, tzinfo=UTC)
