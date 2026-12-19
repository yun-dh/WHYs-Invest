from datetime import UTC, date, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from whypoint.demo.users import ensure_demo_user
from whypoint.disclosures.rules import important_label
from whypoint.holdings.calc import (
    SellRuleRow,
    TradeRow,
    followed_rule,
    holding_days,
    realized_return_pct,
)
from whypoint.models import Alert, DemoUser, Position, ReasonCard, SellReview, SellRule, Trade

# A real disclosure; its body is eval/data/draft-B.jsonl `dev-B-001`.
DEMO_WEAKEN = {
    "stock_code": "373220",
    "rcept_no": "20251217800800",
    "title": "단일판매ㆍ공급계약해지",
    "url": "https://dart.fss.or.kr/dsp/viewer.do?rcpNo=20251217800800",
    "published": date(2025, 12, 17),
    "quote": (
        "거래 상대방의 일부 EV모델 생산 중단 결정 및 이에 따른 계약 해지 통보에 따른 사항입니다"
    ),
}


def _position(
    user_id: str,
    code: str,
    trades: list[TradeRow],
    types: list[str],
    memo: str,
    rule: SellRule,
    sell_reason: str | None = None,
) -> Position:
    closed = sell_reason is not None
    position = Position(
        user_id=user_id,
        stock_code=code,
        status="closed" if closed else "open",
        opened_at=trades[0].traded_at,
        closed_at=trades[-1].traded_at if closed else None,
        trades=[
            Trade(side=t.side, traded_at=t.traded_at, price=t.price, qty=t.qty) for t in trades
        ],
        reason_cards=[ReasonCard(version=1, types=types, memo=memo)],
        sell_rule=rule,
    )
    if closed:
        row = SellRuleRow(rule.target_price, rule.stop_price, rule.notify_on_weaken)
        position.sell_review = SellReview(
            sell_reason=sell_reason,
            followed_rule=followed_rule(sell_reason, trades[-1].price, row),
            return_pct=realized_return_pct(trades),
            holding_days=holding_days(trades),
        )
    return position


def seed_demo(session: Session, user_id: str, today: date) -> bool:
    """Insert one set of sample data. False if this user was already seeded."""
    ensure_demo_user(session, user_id)
    claimed = session.execute(
        update(DemoUser)
        .where(DemoUser.user_id == user_id, DemoUser.seeded.is_(False))
        .values(seeded=True)
    )
    if claimed.rowcount != 1:  # a concurrent or earlier call already seeded
        session.commit()
        return False

    now = datetime.now(UTC)
    w = DEMO_WEAKEN
    a = _position(
        user_id,
        w["stock_code"],
        [TradeRow("buy", date(2025, 11, 3), 400_000, 5)],
        ["contract"],
        "북미·유럽 완성차와 맺은 대형 장기 공급계약이 중장기 매출을 받쳐 줄 거라 보고 샀다.",
        SellRule(stop_price=340_000, notify_on_weaken=True),
    )
    b = _position(
        user_id,
        "005930",
        [TradeRow("buy", today - timedelta(days=20), 70_000, 10)],
        ["earnings"],
        "다음 분기 실적이 반도체 회복으로 좋아질 거라 보고 샀다.",
        SellRule(target_price=75_000, chart_preset="below_ma20", notify_on_weaken=True),
    )
    c = _position(
        user_id,
        "005380",
        [
            TradeRow("buy", today - timedelta(days=120), 200_000, 3),
            TradeRow("sell", today - timedelta(days=30), 240_000, 3),
        ],
        ["earnings"],
        "신차 판매 호조로 이익이 늘 거라 보고 샀다.",
        SellRule(target_price=235_000, notify_on_weaken=True),
        sell_reason="target_hit",
    )
    d = _position(
        user_id,
        "035420",
        [
            TradeRow("buy", today - timedelta(days=90), 220_000, 4),
            TradeRow("sell", today - timedelta(days=10), 190_000, 4),
        ],
        ["theme"],
        "AI 서비스 확대 기대로 샀다.",
        SellRule(notify_on_weaken=True),
        sell_reason="reason_weak",
    )
    session.add_all([a, b, c, d])
    session.flush()

    def alert(position, kind, basis, trade_date, payload, age_min, read=False):
        return Alert(
            user_id=user_id,
            position_id=position.id,
            kind=kind,
            basis=basis,
            trade_date=trade_date,
            payload=payload,
            created_at=now - timedelta(minutes=age_min),
            read_at=now if read else None,
            pushed_at=now,  # never push sample alerts
        )

    session.add_all(
        [
            alert(
                a,
                "reason_weaken",
                w["rcept_no"],
                w["published"],
                {
                    "title": w["title"],
                    "url": w["url"],
                    "label": important_label(w["title"]),
                    "quote": w["quote"],
                    "reason_card_id": a.reason_cards[-1].id,
                },
                1,
            ),
            alert(
                b,
                "chart",
                "close",
                today - timedelta(days=5),
                {"threshold": 69_000, "observed": 67_500, "close": 67_500, "preset": "below_ma20"},
                60 * 24 * 5,
                read=True,
            ),
            alert(
                b,
                "price_target",
                "touch",
                today - timedelta(days=1),
                {"threshold": 75_000, "observed": 75_200, "close": 74_800},
                60 * 24,
            ),
        ]
    )
    session.commit()
    return True
