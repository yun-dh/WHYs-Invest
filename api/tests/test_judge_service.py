from datetime import date, timedelta

from sqlalchemy.orm import Session

from tests.conftest import FakeDart, FakeLlm
from whypoint.judge.core import JUDGE_PROMPT_VERSION
from whypoint.judge.llm import LlmError
from whypoint.judge.service import enrich_pending, judge_pending
from whypoint.models import Alert, Judgment, NewsItem, Position, ReasonCard, Stock
from whypoint.sources.dart import DartError

TODAY = date(2026, 12, 4)
OPENED = date(2026, 11, 1)
ENRICH = {"summary": "요약", "keywords": ["a", "b"], "weaken_conditions": "조건"}
BODY = "회사는 유상증자를 결정하였다. 신주 발행 규모는 크다."


def verdict(label="unrelated", quote="", conf=0.5):
    return {"label": label, "quote": quote, "confidence": conf, "rationale": "r"}


def make_position(session, code="005930", status="open", memo="메모", summary=None, user="u1"):
    if session.get(Stock, code) is None:
        session.add(Stock(code=code, name=f"종목{code}", market="KOSPI"))
    p = Position(user_id=user, stock_code=code, status=status, opened_at=OPENED)
    card = ReasonCard(
        version=1, types=["growth"], memo=memo, keywords=[], status="keep", ai_summary=summary
    )
    p.reason_cards.append(card)
    session.add(p)
    session.commit()
    return p, card


def add_item(session, rcept="1", code="005930", d=date(2026, 12, 3), body=None):
    item = NewsItem(
        source="dart",
        stock_code=code,
        title=f"공시{rcept}",
        url="u",
        published_at=d,
        body_text=body,
        content_hash=f"dart:{rcept}",
    )
    session.add(item)
    session.commit()
    return item


def run_judge(session, llm, dart, days=7, max_chars=8000):
    return judge_pending(session, llm, "m", dart, TODAY, days, max_chars)


# ---- enrich ----


def test_enrich_fills_fields_and_skips_done_and_closed(session: Session):
    _, card = make_position(session, "000001")
    _, done = make_position(session, "000002", summary="이미")
    _, closed = make_position(session, "000003", status="closed")
    llm = FakeLlm([ENRICH])
    result = enrich_pending(session, llm, "m")
    assert (result.enriched, result.failed) == (1, 0)
    assert len(llm.calls) == 1
    assert (card.ai_summary, card.keywords, card.weaken_conditions) == ("요약", ["a", "b"], "조건")
    assert done.ai_summary == "이미" and closed.ai_summary is None


def test_enrich_failure_leaves_card_untouched(session: Session):
    _, card = make_position(session)
    result = enrich_pending(session, FakeLlm([LlmError("x")]), "m")
    assert (result.enriched, result.failed) == (0, 1)
    assert card.ai_summary is None and card.keywords == []


def test_enrich_handles_memo_none(session: Session):
    _, card = make_position(session, memo=None)
    assert enrich_pending(session, FakeLlm([ENRICH]), "m").enriched == 1


# ---- judge ----


def test_judge_stores_one_judgment_with_verified_quote(session: Session):
    _, card = make_position(session, summary="s")
    item = add_item(session, body=BODY)
    llm = FakeLlm([verdict("support", "유상증자를 결정", 0.9)])
    result = run_judge(session, llm, FakeDart())
    session.commit()
    j = session.query(Judgment).one()
    assert (j.reason_card_id, j.news_item_id) == (card.id, item.id)
    assert j.quote_verified is True and j.prompt_version == JUDGE_PROMPT_VERSION == "judge_v1"
    assert (j.model, j.label, j.rationale) == ("m", "support", "r")
    assert '"label": "support"' in j.raw_output
    assert (result.judged, result.candidates) == (1, 0)


def test_second_call_adds_nothing(session: Session):
    make_position(session, summary="s")
    add_item(session, body=BODY)
    llm = FakeLlm(lambda c: verdict())
    run_judge(session, llm, FakeDart())
    session.commit()
    again = run_judge(session, llm, FakeDart())
    session.commit()
    assert again.judged == 0 and session.query(Judgment).count() == 1
    assert len(llm.calls) == 1


def test_two_open_positions_same_stock_each_judged_once(session: Session):
    make_position(session, summary="s")
    make_position(session, summary="s", user="u2")  # another user's position, own card
    add_item(session, body=BODY)
    llm = FakeLlm(lambda c: verdict())
    result = run_judge(session, llm, FakeDart())
    session.commit()
    assert result.judged == 2 and session.query(Judgment).count() == 2


def test_items_before_opened_at_or_outside_days_not_judged(session: Session):
    make_position(session, summary="s")
    add_item(session, "1", d=OPENED - timedelta(days=1), body=BODY)  # before opened_at
    add_item(session, "2", d=TODAY - timedelta(days=10), body=BODY)  # outside days window
    llm = FakeLlm(lambda c: verdict())
    assert run_judge(session, llm, FakeDart(), days=5).judged == 0
    assert llm.calls == []


def test_days_window_keeps_recent_item(session: Session):
    make_position(session, summary="s")
    add_item(session, "1", d=TODAY - timedelta(days=10), body=BODY)
    add_item(session, "2", d=TODAY - timedelta(days=3), body=BODY)
    llm = FakeLlm(lambda c: verdict())
    assert run_judge(session, llm, FakeDart(), days=5).judged == 1


def test_body_fetch_error_skips_without_llm(session: Session):
    make_position(session, summary="s")
    add_item(session)
    llm = FakeLlm(lambda c: verdict())
    result = run_judge(session, llm, FakeDart(documents={"1": DartError("x")}))
    assert (result.body_missing, result.judged) == (1, 0)
    assert llm.calls == [] and session.query(Judgment).count() == 0


def test_empty_body_counts_missing(session: Session):
    make_position(session, summary="s")
    add_item(session)
    llm = FakeLlm(lambda c: verdict())
    result = run_judge(session, llm, FakeDart(documents={"1": "   "}))
    assert result.body_missing == 1 and llm.calls == []


def test_long_body_stored_and_sent_truncated(session: Session):
    make_position(session, summary="s")
    item = add_item(session)
    llm = FakeLlm(lambda c: verdict())
    run_judge(session, llm, FakeDart(documents={"1": "가" * 50 + "나" * 50}), max_chars=50)
    assert item.body_text == "가" * 50
    assert "가" * 50 in llm.calls[0]["user"] and "나" not in llm.calls[0]["user"]


def test_stored_body_not_refetched(session: Session):
    make_position(session, summary="s")
    add_item(session, body=BODY)
    dart = FakeDart()
    run_judge(session, FakeLlm(lambda c: verdict()), dart)
    assert dart.document_calls == []


def test_fetched_body_is_stored(session: Session):
    make_position(session, summary="s")
    item = add_item(session)
    run_judge(session, FakeLlm(lambda c: verdict()), FakeDart(documents={"1": BODY}))
    assert item.body_text == BODY


def test_llm_error_skips_only_that_pair(session: Session):
    make_position(session, summary="s")
    add_item(session, "1", body=BODY)
    add_item(session, "2", body=BODY)
    llm = FakeLlm([LlmError("x"), verdict()])
    result = run_judge(session, llm, FakeDart())
    assert (result.failed, result.judged) == (1, 1) and len(llm.calls) == 2


def test_candidate_requires_verified_quote(session: Session):
    make_position(session, summary="s")
    add_item(session, "1", body=BODY)
    add_item(session, "2", body=BODY)
    llm = FakeLlm([verdict("weaken", "유상증자를 결정", 0.8), verdict("weaken", "없는 문장", 0.8)])
    result = run_judge(session, llm, FakeDart())
    assert (result.judged, result.candidates) == (2, 1)


def test_memo_none_is_judged(session: Session):
    make_position(session, memo=None, summary="s")
    add_item(session, body=BODY)
    assert run_judge(session, FakeLlm([verdict()]), FakeDart()).judged == 1


def test_unenriched_card_and_closed_position_not_judged(session: Session):
    make_position(session, "000001", summary=None)
    make_position(session, "000002", status="closed", summary="s")
    add_item(session, "1", code="000001", body=BODY)
    add_item(session, "2", code="000002", body=BODY)
    llm = FakeLlm(lambda c: verdict())
    assert run_judge(session, llm, FakeDart()).judged == 0 and llm.calls == []


def test_services_do_not_touch_alerts(session: Session):
    make_position(session, summary="s")
    add_item(session, body=BODY)
    run_judge(session, FakeLlm([verdict("weaken", "유상증자를 결정", 0.9)]), FakeDart())
    assert session.query(Alert).count() == 0
