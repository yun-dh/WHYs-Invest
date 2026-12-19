from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from whypoint.models import (
    Alert,
    DemoUser,
    Judgment,
    NewsItem,
    Position,
    PriceSnapshot,
    ReasonCard,
    Stock,
    Trade,
)


def _stock(session, code="005930"):
    stock = Stock(code=code, name="삼성전자", market="KOSPI")
    session.add(stock)
    session.flush()
    return stock


def _position(user_id, code="005930", status="open"):
    return Position(user_id=user_id, stock_code=code, status=status, opened_at=date(2026, 12, 1))


def test_position_with_trades_and_reason_roundtrip(session, user_id):
    _stock(session)
    position = _position(user_id)
    position.trades.append(Trade(side="buy", traded_at=date(2026, 12, 1), price=1000, qty=10))
    position.reason_cards.append(
        ReasonCard(version=1, types=["earnings"], keywords=[], status="keep")
    )
    session.add(position)
    session.commit()
    session.expire_all()

    loaded = session.get(Position, position.id)
    assert loaded.trades[0].price == 1000
    assert loaded.reason_cards[0].types == ["earnings"]
    assert loaded.reason_cards[0].status == "keep"


def test_second_open_position_for_same_user_and_stock_is_rejected(session, user_id):
    _stock(session)
    session.add(_position(user_id))
    session.commit()
    session.add(_position(user_id))
    with pytest.raises(IntegrityError):
        session.commit()


def test_closed_position_does_not_block_a_new_open_one(session, user_id):
    _stock(session)
    session.add(_position(user_id, status="closed"))
    session.add(_position(user_id, status="open"))
    session.commit()


def test_same_stock_open_for_different_users_is_allowed(session, user_id, other_user_id):
    _stock(session)
    session.add(_position(user_id))
    session.add(_position(other_user_id))
    session.commit()


def test_duplicate_reason_card_version_is_rejected(session, user_id):
    _stock(session)
    position = _position(user_id)
    position.reason_cards.append(ReasonCard(version=1, types=["theme"], keywords=[], status="keep"))
    position.reason_cards.append(ReasonCard(version=1, types=["other"], keywords=[], status="keep"))
    session.add(position)
    with pytest.raises(IntegrityError):
        session.commit()


def test_duplicate_alert_for_same_condition_and_day_is_rejected(session, user_id):
    _stock(session)
    position = _position(user_id)
    session.add(position)
    session.flush()
    for _ in range(2):
        session.add(
            Alert(
                user_id=user_id,
                position_id=position.id,
                kind="price_stop",
                basis="close",
                trade_date=date(2026, 12, 3),
                payload={},
            )
        )
    with pytest.raises(IntegrityError):
        session.flush()


def test_deleting_position_deletes_its_alerts(session, user_id):
    _stock(session)
    position = _position(user_id)
    position.alerts.append(
        Alert(
            user_id=user_id,
            kind="chart",
            basis="close",
            trade_date=date(2026, 12, 3),
            payload={"preset": "below_ma20"},
        )
    )
    session.add(position)
    session.commit()
    session.delete(position)
    session.commit()
    assert session.query(Alert).count() == 0


def test_price_snapshot_roundtrip(session):
    session.add(
        PriceSnapshot(
            code="005930",
            trade_date=date(2026, 12, 3),
            open=195500,
            high=202000,
            low=194500,
            close=200000,
            run="evening",
        )
    )
    session.commit()
    row = session.query(PriceSnapshot).one()
    assert (row.close, row.run) == (200000, "evening")
    assert row.fetched_at is not None


def _news(content_hash="dart:20261203000001"):
    return NewsItem(
        source="dart",
        stock_code="005930",
        title="주요사항보고서",
        url="https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261203000001",
        published_at=date(2026, 12, 3),
        content_hash=content_hash,
    )


def test_news_item_roundtrip_defaults(session):
    session.add(_news())
    session.commit()
    row = session.query(NewsItem).one()
    assert row.body_text is None
    assert row.published_at == date(2026, 12, 3)
    assert row.fetched_at is not None


def test_news_item_content_hash_is_unique(session):
    session.add(_news())
    session.flush()
    session.add(_news())
    with pytest.raises(IntegrityError):
        session.flush()


def test_news_items_with_different_hashes_are_stored(session):
    session.add_all([_news("dart:1"), _news("dart:2")])
    session.commit()
    assert session.query(NewsItem).count() == 2


def _card_and_news(session, user_id):
    _stock(session)
    position = _position(user_id)
    card = ReasonCard(version=1, types=["earnings"], keywords=[], status="keep")
    position.reason_cards.append(card)
    news = _news()
    session.add_all([position, news])
    session.flush()
    return card, news


def _judgment(card, news, prompt_version="v1"):
    return Judgment(
        reason_card_id=card.id,
        news_item_id=news.id,
        label="weaken",
        quote="영업이익 감소",
        confidence=0.82,
        quote_verified=True,
        model="claude-test",
        prompt_version=prompt_version,
        rationale="실적 근거가 약해짐",
        raw_output='{"label": "weaken"}',
    )


def test_judgment_roundtrip(session, user_id):
    card, news = _card_and_news(session, user_id)
    session.add(_judgment(card, news))
    session.commit()
    session.expire_all()
    row = session.query(Judgment).one()
    assert row.id
    assert row.reason_card_id == card.id
    assert row.news_item_id == news.id
    assert row.label == "weaken"
    assert row.quote == "영업이익 감소"
    assert row.confidence == 0.82
    assert row.quote_verified is True
    assert row.model == "claude-test"
    assert row.prompt_version == "v1"
    assert row.rationale == "실적 근거가 약해짐"
    assert row.raw_output == '{"label": "weaken"}'
    assert row.created_at is not None


def test_judgment_unique_per_card_item_prompt(session, user_id):
    card, news = _card_and_news(session, user_id)
    session.add(_judgment(card, news, "v1"))
    session.flush()
    session.add(_judgment(card, news, "v2"))
    session.flush()
    session.add(_judgment(card, news, "v1"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_deleting_position_deletes_judgments_of_its_reason_cards(session, user_id):
    card, news = _card_and_news(session, user_id)
    session.add(_judgment(card, news))
    session.commit()
    position = session.get(Position, card.position_id)

    session.delete(position)
    session.commit()

    assert session.query(Judgment).count() == 0
    assert session.query(NewsItem).count() == 1


def test_demo_user_defaults(session):
    session.add(DemoUser(user_id="u"))
    session.commit()
    session.expire_all()
    row = session.get(DemoUser, "u")
    assert row.seeded is False
    assert row.created_at is not None
