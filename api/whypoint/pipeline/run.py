"""Scheduled pipeline: record the latest daily bar and, in the morning, create price/chart alerts.

Usage: python -m whypoint.pipeline.run <morning|evening>
"""

import logging
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.alerts.push import Sender, make_webpush_sender, send_pending_pushes
from whypoint.alerts.rules import RuleSpec, evaluate
from whypoint.alerts.weaken import create_weaken_alerts, parse_since
from whypoint.core.config import get_settings
from whypoint.core.db import make_engine
from whypoint.demo.users import cleanup_demo_users, not_demo_position
from whypoint.disclosures.rules import important_label
from whypoint.holdings.calc import avg_cost
from whypoint.holdings.service import trade_rows
from whypoint.judge.llm import LlmClient, make_llm
from whypoint.judge.service import (
    LLM_DEADLINE_S,
    MAX_LLM_CALLS,
    LlmBudget,
    enrich_pending,
    judge_pending,
)
from whypoint.models import Alert, NewsItem, Position, PriceSnapshot, Stock
from whypoint.sources.dart import DartClient, DartError, DartSource
from whypoint.sources.prices import Bar, BarSource, MarketBars

logger = logging.getLogger(__name__)

MODES = ("morning", "evening")
HISTORY_DAYS = 120  # calendar days; enough for a 60-trading-day moving average plus the day before
# Recent trading days re-judged each morning, so a skipped or failed run does not lose an alert.
# Already-recorded days are skipped, so re-judging never duplicates.
CATCH_UP_DAYS = 5
DART_DAYS = 5  # calendar days of disclosures re-read each run; dedup makes overlap harmless


@dataclass
class RunResult:
    snapshots: int = 0
    alerts: int = 0
    failed_codes: list[str] = field(default_factory=list)
    disclosures: int = 0
    disclosure_alerts: int = 0
    dart_skipped: list[str] = field(default_factory=list)
    dart_failed: list[str] = field(default_factory=list)
    enriched: int = 0
    judged: int = 0
    judge_candidates: int = 0
    judge_body_missing: int = 0
    enrich_failed: int = 0
    judge_failed: int = 0  # judging only; reason-structuring failures are enrich_failed
    llm_stopped: str | None = None  # why the LLM step stopped early (see LlmBudget), else None
    llm_skipped: bool = False
    weaken_alerts: int = 0
    pushes_sent: int = 0
    demo_cleaned: int = 0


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


def _collect_disclosures(
    session: Session,
    by_code: dict[str, list[Position]],
    dart: DartSource,
    today: date,
    result: RunResult,
) -> None:
    """Store each new disclosure once per rcept_no and alert every holder who held it on the
    receipt date, for important types only. Nothing here commits."""
    seen_hashes: set[str] = set()
    seen_alerts: set[tuple[str, str, date]] = set()
    for code in sorted(by_code):
        stock = session.get(Stock, code)
        corp_code = stock.dart_corp_code if stock else None
        if not corp_code:
            result.dart_skipped.append(code)
            continue
        try:
            found = dart.disclosures(corp_code, today - timedelta(days=DART_DAYS), today)
        except DartError as e:
            logger.warning("dart failed for %s: %s", code, e)
            result.dart_failed.append(code)
            continue

        hashes = {f"dart:{d.rcept_no}" for d in found}
        known = set(
            session.scalars(select(NewsItem.content_hash).where(NewsItem.content_hash.in_(hashes)))
        )
        position_ids = [p.id for p in by_code[code]]
        rows = session.execute(
            select(Alert.position_id, Alert.basis, Alert.trade_date).where(
                Alert.kind.in_(("disclosure", "reason_weaken")),
                Alert.position_id.in_(position_ids),
            )
        )
        seen_alerts.update((pid, basis, d) for pid, basis, d in rows)

        for d in found:
            content_hash = f"dart:{d.rcept_no}"
            if content_hash not in known and content_hash not in seen_hashes:
                session.add(
                    NewsItem(
                        source="dart",
                        stock_code=code,
                        title=d.report_nm,
                        url=d.url,
                        published_at=d.rcept_date,
                        content_hash=content_hash,
                    )
                )
                seen_hashes.add(content_hash)
                result.disclosures += 1

            label = important_label(d.report_nm)
            if label is None:
                continue
            for position in by_code[code]:
                key = (position.id, d.rcept_no, d.rcept_date)
                if d.rcept_date < position.opened_at or key in seen_alerts:
                    continue
                seen_alerts.add(key)
                session.add(
                    Alert(
                        user_id=position.user_id,
                        position_id=position.id,
                        kind="disclosure",
                        basis=d.rcept_no,
                        trade_date=d.rcept_date,
                        payload={"title": d.report_nm, "url": d.url, "label": label},
                    )
                )
                result.disclosure_alerts += 1


def _run_steps(
    session: Session,
    mode: str,
    bars: BarSource,
    today: date,
    dart: DartSource | None = None,
    llm: LlmClient | None = None,
    judge_model: str = "claude-haiku-5-5",
    doc_max_chars: int = 8000,
    llm_max_calls: int = MAX_LLM_CALLS,
    llm_deadline_s: float = LLM_DEADLINE_S,
    clock: Callable[[], float] = time.monotonic,
    weaken_since: datetime | None = None,
) -> RunResult:
    """Both modes snapshot each held stock's latest bar; morning also judges the last
    CATCH_UP_DAYS bars before `today` (today's bar may still be moving, so it is never judged)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")

    positions = session.scalars(
        select(Position).where(Position.status == "open", not_demo_position())
    ).all()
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

    # Price work is durable before the DART step starts, whatever that step does.
    session.commit()
    if dart is None:
        result.llm_skipped = True
        return result

    try:
        _collect_disclosures(session, by_code, dart, today, result)
        session.commit()
    except Exception as e:
        # Type name only: the message of an unknown exception could carry a URL with the key.
        session.rollback()
        logger.warning("dart step aborted: %s", type(e).__name__)
        result.disclosures = result.disclosure_alerts = 0
        result.dart_skipped = []
        result.dart_failed = sorted(by_code)

    # Shadow judging runs after the DART commit so a failure here cannot touch earlier work.
    if llm is None:
        result.llm_skipped = True
        return result
    try:
        budget = LlmBudget(max_calls=llm_max_calls, deadline_s=llm_deadline_s, clock=clock)
        enriched = enrich_pending(session, llm, judge_model, budget)
        judged = judge_pending(
            session, llm, judge_model, dart, today, DART_DAYS, doc_max_chars, budget
        )
        # One commit for the whole step, including after an early stop: what succeeded is kept.
        session.commit()
        result.enriched = enriched.enriched
        result.judged = judged.judged
        result.judge_candidates = judged.candidates
        result.judge_body_missing = judged.body_missing
        result.enrich_failed = enriched.failed
        result.judge_failed = judged.failed
        result.llm_stopped = budget.stop_reason
        if budget.stop_reason:
            logger.warning(
                "llm step stopped early: %s (calls=%d failures=%d first_error=%s)",
                budget.stop_reason,
                budget.calls,
                budget.failures,
                budget.first_error,
            )
    except Exception as e:
        # Type name only: an unmapped SDK error's message could carry key material.
        session.rollback()
        logger.warning("llm step aborted: %s", type(e).__name__)

    if weaken_since is not None:
        try:
            result.weaken_alerts = create_weaken_alerts(session, weaken_since)
            session.commit()
        except Exception as e:
            # Type name only: the message of an unknown exception could carry secrets.
            session.rollback()
            result.weaken_alerts = 0
            logger.warning("weaken alert step aborted: %s", type(e).__name__)
    return result


def run_pipeline(
    session: Session,
    mode: str,
    bars: BarSource,
    today: date,
    *args,
    push_sender: Sender | None = None,
    **kwargs,
) -> RunResult:
    """Run every step, then push: last, so no early return above can skip it."""
    result = _run_steps(session, mode, bars, today, *args, **kwargs)
    # No key: stamp the same targets without sending, so alerts made before the key
    # exists never burst out on the first keyed run.
    sender = push_sender or (lambda sub, payload: None)
    try:
        stats = send_pending_pushes(session, sender)
        session.commit()
        result.pushes_sent = stats.sent if push_sender else 0
        logger.info("push: sent=%d gone=%d failed=%d", stats.sent, stats.gone, stats.failed)
    except Exception as e:
        # Type name only: the message could carry a subscription endpoint.
        session.rollback()
        result.pushes_sent = 0
        logger.warning("push step aborted: %s", type(e).__name__)
    try:
        result.demo_cleaned = cleanup_demo_users(session, datetime.now(UTC))
        session.commit()
    except Exception as e:
        session.rollback()
        result.demo_cleaned = 0
        logger.warning("demo cleanup aborted: %s", type(e).__name__)
    return result


def _configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    # httpx logs every request URL at INFO, and the DART URL carries the API key.
    for name in (
        "httpx",
        "httpx2",
        "httpcore",
        "anthropic",
        "openai",
        "urllib3",
        "requests",
        "pywebpush",
    ):
        logging.getLogger(name).setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    _configure_logging()
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] not in MODES:
        logger.error("usage: python -m whypoint.pipeline.run <%s>", "|".join(MODES))
        return 2

    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    engine = make_engine(get_settings().database_url)
    api_key = get_settings().dart_api_key
    dart = DartClient(api_key) if api_key else None
    if dart is None:
        logger.info("dart: no key, skipped")
    settings = get_settings()
    llm = make_llm(settings.llm_provider, settings.anthropic_api_key, settings.openai_api_key)
    if llm is None:
        logger.info("llm: no key, skipped")
    push_sender = None
    if settings.vapid_private_key:
        push_sender = make_webpush_sender(settings.vapid_private_key, settings.vapid_subject)
    else:
        logger.info("push: no key, skipped")
    with Session(engine) as session:
        result = run_pipeline(
            session,
            args[0],
            MarketBars(),
            today,
            dart,
            llm=llm,
            judge_model=get_settings().judge_model,
            doc_max_chars=get_settings().doc_max_chars,
            weaken_since=parse_since(settings.weaken_alerts_since),
            push_sender=push_sender,
        )
    logger.info(
        "mode=%s today=%s snapshots=%d alerts=%d failed_codes=%s "
        "disclosures=%d disclosure_alerts=%d dart_skipped=%s dart_failed=%s "
        "enriched=%d enrich_failed=%d judged=%d judge_candidates=%d judge_body_missing=%d "
        "judge_failed=%d llm_stopped=%s llm_skipped=%s weaken_alerts=%d pushes_sent=%d "
        "demo_cleaned=%d",
        args[0],
        today,
        result.snapshots,
        result.alerts,
        result.failed_codes,
        result.disclosures,
        result.disclosure_alerts,
        result.dart_skipped,
        result.dart_failed,
        result.enriched,
        result.enrich_failed,
        result.judged,
        result.judge_candidates,
        result.judge_body_missing,
        result.judge_failed,
        result.llm_stopped,
        result.llm_skipped,
        result.weaken_alerts,
        result.pushes_sent,
        result.demo_cleaned,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
