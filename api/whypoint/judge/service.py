"""Shadow-mode services: enrich reason cards and judge DART disclosures against them.

Nothing here touches Alert or any API response, and neither service commits: the caller does.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.demo.users import not_demo_position
from whypoint.judge.core import JUDGE_PROMPT_VERSION, ReasonInput, enrich_reason, judge_text
from whypoint.judge.llm import LlmClient, LlmError
from whypoint.judge.verify import is_candidate
from whypoint.models import Judgment, NewsItem, Position, ReasonCard
from whypoint.reasons.service import latest_reason
from whypoint.sources.dart import DartError, DartSource

logger = logging.getLogger(__name__)

MAX_LLM_CALLS = 200  # per run, enrich + judge together
LLM_DEADLINE_S = 8 * 60.0  # no new call may start this long after the LLM step began
MAX_CONSECUTIVE_FAILURES = 3


@dataclass
class LlmBudget:
    """Bounds one run's LLM step: stops on a failure streak, an auth error, a call cap or a
    wall-clock deadline. Shared by enrich and judge so the limits cover the whole step.
    `stop_reason` is None while running, else one of auth / consecutive_failures / call_cap /
    deadline. Construct it when the step starts: the deadline counts from then."""

    max_calls: int = MAX_LLM_CALLS
    deadline_s: float = LLM_DEADLINE_S
    max_consecutive_failures: int = MAX_CONSECUTIVE_FAILURES
    clock: Callable[[], float] = time.monotonic
    calls: int = 0
    failures: int = 0
    consecutive_failures: int = 0
    stop_reason: str | None = None
    first_error: str | None = None
    _deadline_at: float = field(init=False)

    def __post_init__(self) -> None:
        self._deadline_at = self.clock() + self.deadline_s

    def allow(self) -> bool:
        """True if one more call may start; counts it."""
        if self.stop_reason is None:
            if self.calls >= self.max_calls:
                self.stop_reason = "call_cap"
            elif self.clock() >= self._deadline_at:
                self.stop_reason = "deadline"
        if self.stop_reason is not None:
            return False
        self.calls += 1
        return True

    def success(self) -> None:
        self.consecutive_failures = 0

    def failure(self, error: LlmError) -> None:
        self.failures += 1
        self.consecutive_failures += 1
        if self.first_error is None:
            self.first_error = str(error)
            logger.warning("llm call failed (first failure of this run): %s", error)
        if error.is_auth:
            self.stop_reason = "auth"
        elif self.consecutive_failures >= self.max_consecutive_failures:
            self.stop_reason = "consecutive_failures"


@dataclass
class EnrichResult:
    enriched: int = 0
    failed: int = 0


@dataclass
class JudgeResult:
    judged: int = 0
    candidates: int = 0
    body_missing: int = 0
    failed: int = 0


def _open_positions(session: Session) -> list[Position]:
    return list(
        session.scalars(select(Position).where(Position.status == "open", not_demo_position()))
    )


def _reason_input(card: ReasonCard) -> ReasonInput:
    return ReasonInput(
        types=list(card.types),
        memo=card.memo,
        source_title=card.source_title,
        summary=card.ai_summary,
        keywords=tuple(card.keywords or ()),
        weaken_conditions=card.weaken_conditions,
    )


def enrich_pending(
    session: Session, llm: LlmClient, model: str, budget: LlmBudget | None = None
) -> EnrichResult:
    budget = budget or LlmBudget()
    result = EnrichResult()
    for position in _open_positions(session):
        card = latest_reason(session, position.id)
        if card is None or card.ai_summary is not None:
            continue
        if not budget.allow():
            break
        try:
            enrichment = enrich_reason(llm, model, _reason_input(card))
        except LlmError as e:
            result.failed += 1
            budget.failure(e)
            continue
        budget.success()
        card.ai_summary = enrichment.summary
        card.keywords = enrichment.keywords
        card.weaken_conditions = enrichment.weaken_conditions
        result.enriched += 1
    return result


def judge_pending(
    session: Session,
    llm: LlmClient,
    model: str,
    dart: DartSource,
    today: date,
    days: int,
    max_chars: int,
    budget: LlmBudget | None = None,
) -> JudgeResult:
    budget = budget or LlmBudget()
    result = JudgeResult()
    seen: set[tuple[str, str]] = set()  # (card id, item id) judged or stored in this run
    for position in _open_positions(session):
        card = latest_reason(session, position.id)
        if card is None or card.ai_summary is None:
            continue
        since = max(today - timedelta(days=days), position.opened_at)
        items = session.scalars(
            select(NewsItem)
            .where(NewsItem.stock_code == position.stock_code, NewsItem.published_at >= since)
            .order_by(NewsItem.published_at, NewsItem.id)
        ).all()
        done = set(
            session.scalars(
                select(Judgment.news_item_id).where(
                    Judgment.reason_card_id == card.id,
                    Judgment.prompt_version == JUDGE_PROMPT_VERSION,
                )
            )
        )
        reason = _reason_input(card)
        for item in items:
            key = (card.id, item.id)
            if item.id in done or key in seen:
                continue
            if budget.stop_reason is not None:
                return result
            if not item.body_text:
                try:
                    text = dart.document_text(item.content_hash.removeprefix("dart:"))
                except DartError:
                    text = ""
                text = text[:max_chars]
                if not text.strip():
                    result.body_missing += 1
                    continue
                item.body_text = text
            seen.add(key)
            body = item.body_text[:max_chars]
            if not budget.allow():
                return result
            try:
                verdict = judge_text(llm, model, reason, item.title, body)
            except LlmError as e:
                result.failed += 1
                budget.failure(e)
                continue
            budget.success()
            session.add(
                Judgment(
                    reason_card_id=card.id,
                    news_item_id=item.id,
                    label=verdict.label,
                    quote=verdict.quote,
                    confidence=verdict.confidence,
                    quote_verified=verdict.quote_verified,
                    model=model,
                    prompt_version=JUDGE_PROMPT_VERSION,
                    rationale=verdict.rationale,
                    raw_output=verdict.raw_output,
                )
            )
            result.judged += 1
            if is_candidate(verdict.label, verdict.confidence, verdict.quote_verified):
                result.candidates += 1
    return result
