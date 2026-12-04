from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from whypoint.models import (
    Alert,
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
    position.trades.append(
        Trade(side="buy", traded_at=date(2026, 12, 1), price=1000, qty=10)
    )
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
