import logging
from datetime import date, timedelta

import pytest
from sqlalchemy.orm import Session

from tests.conftest import FakeDart, FakeLlm
from whypoint.judge.core import JUDGE_PROMPT_VERSION
from whypoint.judge.llm import LlmError
from whypoint.judge.service import LlmBudget, enrich_pending, judge_pending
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


def run_judge(session, llm, dart, days=7, max_chars=8000, budget=None):
    return judge_pending(session, llm, "m", dart, TODAY, days, max_chars, budget)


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


# ---- budget: circuit breaker, auth stop, call cap, deadline ----


def many_positions(session, n):
    for i in range(n):
        make_position(session, f"{i:06d}")


def test_breaker_trips_after_three_consecutive_failures(session: Session):
    many_positions(session, 6)
    llm = FakeLlm(lambda c: LlmError("boom"))
    budget = LlmBudget()
    result = enrich_pending(session, llm, "m", budget)
    assert len(llm.calls) == 3 and result.failed == 3
    assert budget.stop_reason == "consecutive_failures"


def test_success_resets_failure_streak(session: Session):
    many_positions(session, 5)
    llm = FakeLlm([LlmError("x"), LlmError("x"), ENRICH, LlmError("x"), LlmError("x")])
    budget = LlmBudget()
    result = enrich_pending(session, llm, "m", budget)
    assert len(llm.calls) == 5 and (result.enriched, result.failed) == (1, 4)
    assert budget.stop_reason is None


def test_breaker_counts_across_enrich_and_judge(session: Session):
    make_position(session, "000001")
    make_position(session, "000002", summary="s")
    add_item(session, "1", code="000002", body=BODY)
    add_item(session, "2", code="000002", body=BODY)
    llm = FakeLlm(lambda c: LlmError("boom"))
    budget = LlmBudget()
    enrich_pending(session, llm, "m", budget)  # 1 failure
    result = run_judge(session, llm, FakeDart(), budget=budget)  # 2 more -> trip
    assert len(llm.calls) == 3 and result.failed == 2
    assert budget.stop_reason == "consecutive_failures"
    after = run_judge(session, llm, FakeDart(), budget=budget)
    assert len(llm.calls) == 3 and after.failed == 0  # stopped: no further calls


@pytest.mark.parametrize("status", [401, 403])
def test_auth_error_stops_immediately(session: Session, status):
    many_positions(session, 4)
    llm = FakeLlm(lambda c: LlmError("auth", status_code=status))
    budget = LlmBudget()
    enrich_pending(session, llm, "m", budget)
    assert len(llm.calls) == 1 and budget.stop_reason == "auth"


def test_non_auth_status_error_does_not_stop_immediately(session: Session):
    many_positions(session, 2)
    llm = FakeLlm(lambda c: LlmError("5xx", status_code=500))
    budget = LlmBudget()
    enrich_pending(session, llm, "m", budget)
    assert len(llm.calls) == 2 and budget.stop_reason is None


def test_call_cap_stops_the_step(session: Session):
    many_positions(session, 5)
    llm = FakeLlm(lambda c: ENRICH)
    budget = LlmBudget(max_calls=2)
    result = enrich_pending(session, llm, "m", budget)
    assert len(llm.calls) == 2 and result.enriched == 2
    assert budget.stop_reason == "call_cap"


def test_deadline_stops_new_calls(session: Session):
    many_positions(session, 5)
    now = [0.0]

    def respond(call):
        now[0] += 400.0  # each call "takes" 400s
        return ENRICH

    llm = FakeLlm(respond)
    budget = LlmBudget(deadline_s=500.0, clock=lambda: now[0])
    result = enrich_pending(session, llm, "m", budget)
    assert len(llm.calls) == 2 and result.enriched == 2  # t=0 ok, t=400 ok, t=800 stop
    assert budget.stop_reason == "deadline"


def test_first_failure_logged_with_type_and_status(session: Session, caplog):
    many_positions(session, 3)
    caplog.set_level(logging.WARNING)
    err = LlmError("LLM request failed: APIStatusError status=529", status_code=529)
    enrich_pending(session, FakeLlm(lambda c: err), "m", LlmBudget())
    lines = [r.getMessage() for r in caplog.records if "llm call failed" in r.getMessage()]
    assert len(lines) == 1 and "status=529" in lines[0]
