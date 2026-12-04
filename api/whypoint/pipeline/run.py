"""Scheduled pipeline: record the latest daily bar and, in the morning, create price/chart alerts.

Usage: python -m whypoint.pipeline.run <morning|evening>
"""

import logging
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.alerts.rules import RuleSpec, evaluate
from whypoint.core.config import get_settings
from whypoint.core.db import make_engine
from whypoint.holdings.calc import avg_cost
from whypoint.holdings.service import trade_rows
from whypoint.models import Alert, Position, PriceSnapshot
from whypoint.sources.prices import Bar, BarSource, MarketBars

logger = logging.getLogger(__name__)

MODES = ("morning", "evening")
HISTORY_DAYS = 120  # calendar days; enough for a 60-trading-day moving average plus the day before
# Recent trading days re-judged each morning, so a skipped or failed run does not lose an alert.
# Already-recorded days are skipped, so re-judging never duplicates.
CATCH_UP_DAYS = 5


@dataclass
class RunResult:
    snapshots: int = 0
    alerts: int = 0
    failed_codes: list[str] = field(default_factory=list)


def _alerts_for(session: Session, position: Position, history: list[Bar], as_of: date) -> int:
    rule = position.sell_rule
    if rule is None:
        return 0
    spec = RuleSpec(rule.target_price, rule.stop_price, rule.chart_preset, rule.chart_param)
    triggers = evaluate(history, spec, avg_cost(trade_rows(position)), position.opened_at, as_of)
    if not triggers:
        return 0

    rows = session.execute(
        select(Alert.kind, Alert.basis).where(
            Alert.position_id == position.id, Alert.trade_date == as_of
        )
    )
    existing = {(kind, basis) for kind, basis in rows}
    created = 0
    for t in triggers:
        if (t.kind, t.basis) in existing:
            continue
        session.add(
            Alert(
                user_id=position.user_id,
                position_id=position.id,
                kind=t.kind,
                basis=t.basis,
                trade_date=t.trade_date,
                payload={
                    "threshold": t.threshold,
                    "observed": t.observed,
                    "close": t.close,
                    "preset": t.preset,
                },
            )
        )
        created += 1
    return created


def run_pipeline(session: Session, mode: str, bars: BarSource, today: date) -> RunResult:
    """Both modes snapshot each held stock's latest bar; morning also judges the last
    CATCH_UP_DAYS bars before `today` (today's bar may still be moving, so it is never judged)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")

    positions = session.scalars(select(Position).where(Position.status == "open")).all()
    by_code: dict[str, list[Position]] = defaultdict(list)
    for position in positions:
        by_code[position.stock_code].append(position)

    result = RunResult()
    start = today - timedelta(days=HISTORY_DAYS)
    for code in sorted(by_code):
        history = sorted(bars.daily_bars(code, start), key=lambda b: b.trade_date)
        if not history:
            result.failed_codes.append(code)
            continue

        latest = history[-1]
        session.add(
            PriceSnapshot(
                code=code,
                trade_date=latest.trade_date,
                open=latest.open,
                high=latest.high,
                low=latest.low,
                close=latest.close,
                run=mode,
            )
        )
        result.snapshots += 1

        if mode != "morning":
            continue
        past = [b for b in history if b.trade_date < today]
        for as_of in [b.trade_date for b in past[-CATCH_UP_DAYS:]]:
            for position in by_code[code]:
                result.alerts += _alerts_for(session, position, past, as_of)

    session.commit()
    return result


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] not in MODES:
        logger.error("usage: python -m whypoint.pipeline.run <%s>", "|".join(MODES))
        return 2

    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    engine = make_engine(get_settings().database_url)
    with Session(engine) as session:
        result = run_pipeline(session, args[0], MarketBars(), today)
    logger.info(
        "mode=%s today=%s snapshots=%d alerts=%d failed_codes=%s",
        args[0],
        today,
        result.snapshots,
        result.alerts,
        result.failed_codes,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
