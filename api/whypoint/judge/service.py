"""Shadow-mode services: enrich reason cards and judge DART disclosures against them.

Nothing here touches Alert or any API response, and neither service commits: the caller does.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.judge.core import JUDGE_PROMPT_VERSION, ReasonInput, enrich_reason, judge_text
from whypoint.judge.llm import LlmClient, LlmError
from whypoint.judge.verify import is_candidate
from whypoint.models import Judgment, NewsItem, Position, ReasonCard
from whypoint.reasons.service import latest_reason
from whypoint.sources.dart import DartError, DartSource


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
    return list(session.scalars(select(Position).where(Position.status == "open")))


def _reason_input(card: ReasonCard) -> ReasonInput:
    return ReasonInput(
        types=list(card.types),
        memo=card.memo,
        source_title=card.source_title,
        summary=card.ai_summary,
        keywords=tuple(card.keywords or ()),
        weaken_conditions=card.weaken_conditions,
    )


def enrich_pending(session: Session, llm: LlmClient, model: str) -> EnrichResult:
    result = EnrichResult()
    for position in _open_positions(session):
        card = latest_reason(session, position.id)
        if card is None or card.ai_summary is not None:
            continue
        try:
            enrichment = enrich_reason(llm, model, _reason_input(card))
        except LlmError:
            result.failed += 1
            continue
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
) -> JudgeResult:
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
            try:
                verdict = judge_text(llm, model, reason, item.title, body)
            except LlmError:
                result.failed += 1
                continue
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
