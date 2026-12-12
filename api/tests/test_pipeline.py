import logging
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from tests.conftest import FakeDart, FakeLlm
from whypoint.judge.llm import AnthropicLlm, LlmError
from whypoint.models import (
    Alert,
    Base,
    Judgment,
    NewsItem,
    Position,
    PriceSnapshot,
    PushSubscription,
    ReasonCard,
    SellRule,
    Stock,
    Trade,
)
from whypoint.pipeline import run as run_module
from whypoint.pipeline.run import DART_DAYS, _configure_logging, run_pipeline
from whypoint.sources.dart import DartClient, DartError, Disclosure
from whypoint.sources.prices import Bar

TODAY = date(2026, 12, 4)
Y = date(2026, 12, 3)
BEFORE = Y - timedelta(days=1)


class FakeBars:
    def __init__(self, by_code):
        self.by_code = by_code
        self.calls = []

    def daily_bars(self, code, start):
        self.calls.append(code)
        return self.by_code.get(code, [])


def bar(d, close, low=None, high=None):
    high = close if high is None else high
    low = close if low is None else low
    return Bar(d, close, high, low, close)


def open_position(session, user, code, stop=None, target=None, status="open", corp_code=None):
    if session.get(Stock, code) is None:
        session.add(Stock(code=code, name=f"종목{code}", market="KOSPI", dart_corp_code=corp_code))
    position = Position(user_id=user, stock_code=code, status=status, opened_at=date(2026, 11, 1))
    position.trades.append(Trade(side="buy", traded_at=date(2026, 11, 1), price=100, qty=1))
    position.sell_rule = SellRule(target_price=target, stop_price=stop, notify_on_weaken=True)
    session.add(position)
    session.commit()
    return position


def test_morning_creates_alert_for_yesterdays_bar(session):
    p = open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    alert = session.query(Alert).one()
    assert (alert.position_id, alert.user_id, alert.kind, alert.basis, alert.trade_date) == (
        p.id,
        "u1",
        "price_stop",
        "close",
        Y,
    )
    assert alert.payload == {"threshold": 96, "observed": 95, "close": 95, "preset": None}
    assert result.alerts == 1


def test_morning_ignores_todays_bar(session):
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 100), bar(TODAY, 90)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0


def test_rerun_does_not_duplicate_alerts(session):
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    run_pipeline(session, "morning", fake, TODAY)
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0
    assert session.query(Alert).count() == 1


def test_one_failed_code_does_not_stop_others(session):
    open_position(session, "u1", "000660", stop=96)
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    assert result.failed_codes == ["000660"]
    assert result.alerts == 1


def test_closed_positions_are_ignored(session):
    open_position(session, "u1", "005930", stop=96, status="closed")
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0
    assert fake.calls == []


def test_evening_records_snapshot_including_today_and_makes_no_alerts(session):
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(Y, 100), bar(TODAY, 90)]})
    result = run_pipeline(session, "evening", fake, TODAY)
    snap = session.query(PriceSnapshot).one()
    assert (snap.trade_date, snap.close, snap.run) == (TODAY, 90, "evening")
    assert result.alerts == 0
    assert session.query(Alert).count() == 0


def test_same_stock_held_by_two_users_is_fetched_once(session):
    open_position(session, "u1", "005930", stop=96)
    open_position(session, "u2", "005930", stop=96)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    assert fake.calls == ["005930"]
    assert result.alerts == 2
    assert session.query(PriceSnapshot).count() == 1


def test_position_without_sell_rule_gets_no_alert(session):
    p = open_position(session, "u1", "005930", stop=96)
    session.delete(p.sell_rule)
    session.commit()
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0


def test_missed_morning_run_is_caught_up(session):
    # Stop first broken on 12/2; the 12/3 morning run never happened. 12/4 must still alert 12/2.
    open_position(session, "u1", "005930", stop=96)
    d1, d2 = date(2026, 12, 2), date(2026, 12, 3)
    fake = FakeBars({"005930": [bar(d1 - timedelta(days=1), 100), bar(d1, 95), bar(d2, 94)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    assert [a.trade_date for a in session.query(Alert).all()] == [d1]
    assert result.alerts == 1


def test_catch_up_is_bounded_to_recent_trading_days(session):
    # A break 6 trading days back, still holding since, is outside the window: no alert.
    open_position(session, "u1", "005930", stop=96)
    start = date(2026, 11, 20)
    closes = [100, 95, 95, 95, 95, 95, 95, 95]
    fake = FakeBars({"005930": [bar(start + timedelta(days=i), c) for i, c in enumerate(closes)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0


def test_unknown_mode_is_rejected(session):
    with pytest.raises(ValueError):
        run_pipeline(session, "noon", FakeBars({}), TODAY)


CORP = "00126380"


def disc(rcept_no, title, d=Y):
    return Disclosure(rcept_no, title, d, f"https://dart.example/{rcept_no}")


IMPORTANT = "유상증자결정"
ROUTINE = "분기보고서"


def test_important_disclosure_is_stored_and_alerted(session):
    p = open_position(session, "u1", "005930", corp_code=CORP)
    dart = FakeDart({CORP: [disc("1", IMPORTANT), disc("2", ROUTINE)]})
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, dart)
    assert session.query(NewsItem).count() == 2
    alert = session.query(Alert).one()
    assert (alert.position_id, alert.kind, alert.basis, alert.trade_date) == (
        p.id,
        "disclosure",
        "1",
        Y,
    )
    assert alert.payload == {
        "title": IMPORTANT,
        "url": "https://dart.example/1",
        "label": "유상증자",
    }
    assert (result.disclosures, result.disclosure_alerts) == (2, 1)
    assert dart.calls == [(CORP, TODAY - timedelta(days=DART_DAYS), TODAY)]
    item = session.query(NewsItem).filter_by(content_hash="dart:1").one()
    assert (item.source, item.stock_code, item.published_at) == ("dart", "005930", Y)


def test_rerun_does_not_duplicate_disclosures_or_alerts(session):
    open_position(session, "u1", "005930", corp_code=CORP)
    dart = FakeDart({CORP: [disc("1", IMPORTANT), disc("2", ROUTINE)]})
    run_pipeline(session, "morning", FakeBars({}), TODAY, dart)
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, dart)
    assert (result.disclosures, result.disclosure_alerts) == (0, 0)
    assert session.query(NewsItem).count() == 2
    assert session.query(Alert).count() == 1


def test_same_rcept_no_twice_in_one_run_is_stored_once(session):
    open_position(session, "u1", "005930", corp_code=CORP)
    dart = FakeDart({CORP: [disc("1", IMPORTANT), disc("1", IMPORTANT)]})
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, dart)
    assert result.disclosures == 1
    assert session.query(NewsItem).count() == 1
    assert session.query(Alert).count() == 1


def test_two_holders_each_get_an_alert_but_one_news_item(session):
    open_position(session, "u1", "005930", corp_code=CORP)
    open_position(session, "u2", "005930", corp_code=CORP)
    dart = FakeDart({CORP: [disc("1", IMPORTANT)]})
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, dart)
    assert sorted(a.user_id for a in session.query(Alert).all()) == ["u1", "u2"]
    assert session.query(NewsItem).count() == 1
    assert len(dart.calls) == 1
    assert result.disclosure_alerts == 2


def test_disclosure_before_opened_at_is_stored_without_alert(session):
    open_position(session, "u1", "005930", corp_code=CORP)  # opened 2026-11-01
    dart = FakeDart({CORP: [disc("1", IMPORTANT, d=date(2026, 10, 31))]})
    run_pipeline(session, "morning", FakeBars({}), TODAY, dart)
    assert session.query(NewsItem).count() == 1
    assert session.query(Alert).count() == 0


def test_stock_without_corp_code_is_skipped(session):
    open_position(session, "u1", "005930")
    dart = FakeDart({})
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, dart)
    assert result.dart_skipped == ["005930"]
    assert dart.calls == []


def test_dart_error_fails_only_that_stock_and_prices_still_run(session):
    open_position(session, "u1", "005930", stop=96, corp_code=CORP)
    open_position(session, "u1", "000660", corp_code="00164779")
    dart = FakeDart({CORP: DartError("boom"), "00164779": [disc("9", IMPORTANT)]})
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY, dart)
    assert result.dart_failed == ["005930"]
    assert session.query(PriceSnapshot).count() == 1
    assert [a.kind for a in session.query(Alert).filter_by(user_id="u1").all()].count(
        "price_stop"
    ) == 1
    assert result.disclosures == 1


def test_no_dart_source_skips_disclosure_step(session):
    open_position(session, "u1", "005930", corp_code=CORP)
    result = run_pipeline(session, "morning", FakeBars({}), TODAY)
    assert (result.disclosures, result.disclosure_alerts) == (0, 0)
    assert (result.dart_skipped, result.dart_failed) == ([], [])
    assert session.query(NewsItem).count() == 0


@pytest.mark.parametrize("mode", ["morning", "evening"])
def test_both_modes_collect_disclosures(session, mode):
    open_position(session, "u1", "005930", corp_code=CORP)
    dart = FakeDart({CORP: [disc("1", IMPORTANT)]})
    result = run_pipeline(session, mode, FakeBars({}), TODAY, dart)
    assert (result.disclosures, result.disclosure_alerts) == (1, 1)


def test_two_same_type_disclosures_with_different_numbers_alert_twice(session):
    open_position(session, "u1", "005930", corp_code=CORP)
    dart = FakeDart({CORP: [disc("1", IMPORTANT), disc("2", IMPORTANT)]})
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, dart)
    assert result.disclosure_alerts == 2
    assert session.query(Alert).count() == 2


class ExplodingDart:
    def disclosures(self, corp_code, start, end):
        raise RuntimeError("https://dart.example/list?crtfc_key=SECRET")


def test_unexpected_dart_error_keeps_price_results(session, engine, caplog):
    open_position(session, "u1", "005930", stop=96, corp_code=CORP)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY, ExplodingDart())
    assert result.dart_failed == ["005930"]
    assert (result.disclosures, result.disclosure_alerts) == (0, 0)
    assert "SECRET" not in caplog.text
    assert "RuntimeError" in caplog.text
    with Session(engine) as fresh:
        assert fresh.query(PriceSnapshot).count() == 1
        assert [a.kind for a in fresh.query(Alert).all()] == ["price_stop"]


def test_pipeline_logging_never_prints_the_dart_key(caplog):
    httpx_logger, httpcore_logger = logging.getLogger("httpx"), logging.getLogger("httpcore")
    saved = httpx_logger.level, httpcore_logger.level
    try:
        caplog.set_level(logging.INFO)
        _configure_logging()
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"status": "013"}))
        dart = DartClient("SECRETKEY123", client=httpx.Client(transport=transport))
        assert dart.disclosures(CORP, TODAY, TODAY) == []
        assert "SECRETKEY123" not in caplog.text
    finally:
        httpx_logger.setLevel(saved[0])
        httpcore_logger.setLevel(saved[1])


# ---- shadow LLM judging step ----

ENRICH = {"summary": "요약", "keywords": ["a"], "weaken_conditions": "조건"}
VERDICT = {"label": "weaken", "quote": "유상증자를 결정", "confidence": 0.9, "rationale": "r"}
BODY = "회사는 유상증자를 결정하였다."


def llm_responses():
    return FakeLlm([ENRICH, VERDICT])


def holder_with_reason(session):
    p = open_position(session, "u1", "005930", corp_code=CORP)
    p.reason_cards.append(ReasonCard(version=1, types=["growth"], memo="m", keywords=[]))
    session.commit()
    return p


def judge_dart():
    return FakeDart({CORP: [disc("1", IMPORTANT)]}, documents={"1": BODY})


def test_llm_step_judges_and_stores(session):
    holder_with_reason(session)
    llm = llm_responses()
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, judge_dart(), llm=llm)
    assert session.query(Judgment).count() == 1
    assert (result.enriched, result.judged, result.llm_skipped) == (1, 1, False)
    assert len(llm.calls) == 2

    # Shadow only: a run without llm on an identical setup creates the same alerts.
    other = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(other)
    with Session(other) as s2:
        holder_with_reason(s2)
        run_pipeline(s2, "morning", FakeBars({}), TODAY, judge_dart())
        assert s2.query(Judgment).count() == 0
        assert s2.query(Alert).count() == session.query(Alert).count() == 1
    other.dispose()


def test_llm_step_skipped_without_llm_or_dart(session):
    holder_with_reason(session)
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, judge_dart())
    assert result.llm_skipped is True
    llm = llm_responses()
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, None, llm=llm)
    assert result.llm_skipped is True
    assert llm.calls == [] and session.query(Judgment).count() == 0


def test_llm_failure_keeps_earlier_work(session, engine, caplog):
    holder_with_reason(session)
    llm = FakeLlm(lambda call: RuntimeError("sk-ant-SECRET"))
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY, judge_dart(), llm=llm)
    assert (result.enriched, result.judged, result.judge_candidates) == (0, 0, 0)
    assert (result.judge_body_missing, result.judge_failed, result.enrich_failed) == (0, 0, 0)
    assert "SECRET" not in caplog.text
    assert "llm step aborted: RuntimeError" in caplog.text
    with Session(engine) as fresh:
        assert fresh.query(PriceSnapshot).count() == 1
        assert fresh.query(NewsItem).count() == 1
        assert fresh.query(Judgment).count() == 0
        assert fresh.query(Alert).count() == 1  # the DART step's disclosure alert


FAKE_KEY = "sk-ant-FAKEKEY-9999"


def test_enrich_and_judge_failures_are_counted_separately(session, caplog):
    holder_with_reason(session)
    caplog.set_level(logging.INFO)

    def create(**kw):
        request = httpx.Request("POST", "https://api.anthropic.com")
        response = httpx.Response(500, request=request, text=f"echo {FAKE_KEY}")
        raise anthropic.InternalServerError(f"boom {FAKE_KEY}", response=response, body=None)

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    llm = AnthropicLlm(FAKE_KEY, client=client)  # real error mapping, fake SDK client
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, judge_dart(), llm=llm)
    assert (result.enrich_failed, result.judge_failed, result.llm_stopped) == (1, 0, None)
    assert "InternalServerError" in caplog.text and "status=500" in caplog.text
    assert FAKE_KEY not in caplog.text


def test_partial_success_is_committed_when_breaker_trips(session, engine, caplog):
    p = holder_with_reason(session)
    caplog.set_level(logging.INFO)
    docs = {str(i): BODY for i in range(1, 6)}
    dart = FakeDart({CORP: [disc(str(i), IMPORTANT) for i in range(1, 6)]}, documents=docs)
    err = LlmError("LLM request failed: APIConnectionError")
    llm = FakeLlm([ENRICH, VERDICT, err, err, err, err, err])
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, dart, llm=llm)
    assert (result.enriched, result.judged, result.judge_failed) == (1, 1, 3)
    assert result.enrich_failed == 0
    assert result.llm_stopped == "consecutive_failures"
    assert len(llm.calls) == 5  # enrich, 1 ok judge, 3 failing judges, then stop
    assert FAKE_KEY not in caplog.text
    with Session(engine) as fresh:
        assert fresh.query(Judgment).count() == 1
        assert fresh.get(ReasonCard, p.reason_cards[0].id).ai_summary == "요약"


def test_auth_error_stops_run_and_reports_reason(session):
    holder_with_reason(session)
    err = LlmError("LLM request failed: AuthenticationError status=401", status_code=401)
    llm = FakeLlm(lambda c: err)
    result = run_pipeline(session, "morning", FakeBars({}), TODAY, judge_dart(), llm=llm)
    assert result.llm_stopped == "auth" and len(llm.calls) == 1


def test_call_cap_and_deadline_are_injectable(session):
    holder_with_reason(session)
    llm = llm_responses()
    result = run_pipeline(
        session, "morning", FakeBars({}), TODAY, judge_dart(), llm=llm, llm_max_calls=1
    )
    assert result.llm_stopped == "call_cap" and len(llm.calls) == 1 and result.enriched == 1

    llm2 = FakeLlm(lambda c: ENRICH)
    result = run_pipeline(
        session,
        "morning",
        FakeBars({}),
        TODAY,
        judge_dart(),
        llm=llm2,
        llm_deadline_s=0.0,
        clock=lambda: 5.0,
    )
    assert result.llm_stopped == "deadline" and llm2.calls == []


def test_rerun_does_not_duplicate_judgments(session, caplog):
    holder_with_reason(session)
    llm = FakeLlm(
        lambda call: ENRICH if "summary" in call["schema"].get("properties", {}) else VERDICT
    )
    run_pipeline(session, "morning", FakeBars({}), TODAY, judge_dart(), llm=llm)
    assert len(llm.calls) == 2
    caplog.clear()
    caplog.set_level(logging.WARNING)
    r2 = run_pipeline(session, "morning", FakeBars({}), TODAY, judge_dart(), llm=llm)
    # Dedupe must prevent the call itself; a duplicate insert would only be hidden by the
    # IntegrityError rollback, so check calls, counters and the absence of an abort.
    assert len(llm.calls) == 2
    assert (r2.enriched, r2.judged) == (0, 0)
    assert "llm step aborted" not in caplog.text
    assert session.query(Judgment).count() == 1


def test_main_wires_llm_only_with_key(engine, monkeypatch, caplog):
    from types import SimpleNamespace

    seen = {}

    def fake_run(session, mode, bars, today, dart=None, llm=None, **kwargs):
        seen["llm"] = llm
        seen["kwargs"] = kwargs
        return run_module.RunResult()

    settings = SimpleNamespace(
        database_url="sqlite://",
        dart_api_key=None,
        anthropic_api_key=None,
        openai_api_key=None,
        llm_provider="anthropic",
        judge_model="m",
        doc_max_chars=123,
        weaken_alerts_since=None,
        vapid_private_key=None,
        vapid_subject="mailto:x@example.com",
    )
    monkeypatch.setattr(run_module, "get_settings", lambda: settings)
    monkeypatch.setattr(run_module, "make_engine", lambda url: engine)
    monkeypatch.setattr(run_module, "run_pipeline", fake_run)
    caplog.set_level(logging.INFO)
    assert run_module.main(["evening"]) == 0
    assert seen["llm"] is None
    assert "llm: no key, skipped" in caplog.text
    assert "enrich_failed=0" in caplog.text and "llm_stopped=None" in caplog.text
    assert "judge_failed=0" in caplog.text

    settings.anthropic_api_key = "sk-ant-x"
    assert run_module.main(["evening"]) == 0
    assert seen["llm"] is not None
    assert seen["kwargs"] == {
        "judge_model": "m",
        "doc_max_chars": 123,
        "weaken_since": None,
        "push_sender": None,
    }
    assert "push: no key, skipped" in caplog.text

    settings.llm_provider = "openai"  # an Anthropic key alone must not enable the OpenAI provider
    assert run_module.main(["evening"]) == 0
    assert seen["llm"] is None
    settings.openai_api_key = "sk-x"
    assert run_module.main(["evening"]) == 0
    assert seen["llm"] is not None


HOUR_AGO = datetime.now(UTC) - timedelta(hours=1)


def weaken_alerts(session):
    return session.query(Alert).filter(Alert.kind == "reason_weaken").count()


def test_weaken_step_creates_alert_when_switched_on(session):
    holder_with_reason(session)
    result = run_pipeline(
        session,
        "morning",
        FakeBars({}),
        TODAY,
        judge_dart(),
        llm=llm_responses(),
        weaken_since=HOUR_AGO,
    )
    assert result.weaken_alerts == 1
    assert weaken_alerts(session) == 1


def test_weaken_step_off_by_default(session):
    holder_with_reason(session)
    result = run_pipeline(
        session, "morning", FakeBars({}), TODAY, judge_dart(), llm=llm_responses()
    )
    assert result.weaken_alerts == 0
    assert weaken_alerts(session) == 0


def test_weaken_step_runs_after_llm_step_failure(session, monkeypatch, caplog):
    holder_with_reason(session)
    run_pipeline(session, "morning", FakeBars({}), TODAY, judge_dart(), llm=llm_responses())
    assert session.query(Judgment).count() == 1
    called = []

    def boom(*args, **kwargs):
        called.append(1)
        raise RuntimeError("sk-ant-SECRET")

    monkeypatch.setattr(run_module, "judge_pending", boom)
    result = run_pipeline(
        session,
        "morning",
        FakeBars({}),
        TODAY,
        judge_dart(),
        llm=llm_responses(),
        weaken_since=HOUR_AGO,
    )
    assert called and "llm step aborted: RuntimeError" in caplog.text
    assert result.weaken_alerts == 1


def test_rerun_after_conversion_keeps_one_card_per_disclosure(session):
    p = holder_with_reason(session)
    for _ in range(2):
        run_pipeline(
            session,
            "morning",
            FakeBars({}),
            TODAY,
            judge_dart(),
            llm=llm_responses(),
            weaken_since=HOUR_AGO,
        )
    session.expire_all()
    rows = session.query(Alert).filter(Alert.position_id == p.id).all()
    assert [(a.basis, a.kind) for a in rows] == [("1", "reason_weaken")]


def test_main_passes_parsed_switch(engine, monkeypatch, caplog):
    holder_with_reason(Session(engine))
    settings = SimpleNamespace(
        database_url="sqlite://",
        dart_api_key=None,
        anthropic_api_key=None,
        openai_api_key=None,
        llm_provider="anthropic",
        judge_model="m",
        doc_max_chars=123,
        weaken_alerts_since="garbage",
        vapid_private_key=None,
        vapid_subject="mailto:x@example.com",
    )
    monkeypatch.setattr(run_module, "get_settings", lambda: settings)
    monkeypatch.setattr(run_module, "make_engine", lambda url: engine)
    caplog.set_level(logging.INFO)
    assert run_module.main(["evening"]) == 0
    assert "WEAKEN_ALERTS_SINCE invalid" in caplog.text
    assert "weaken_alerts=0" in caplog.text
    with Session(engine) as fresh:
        assert weaken_alerts(fresh) == 0


def test_configure_logging_mutes_all_http_loggers():
    names = ("httpx", "httpx2", "httpcore", "anthropic", "openai")
    saved = {n: logging.getLogger(n).level for n in names}
    try:
        _configure_logging()
        assert all(logging.getLogger(n).level == logging.WARNING for n in names)
    finally:
        for n, level in saved.items():
            logging.getLogger(n).setLevel(level)


# ---- push step ----


class RecordingSender:
    def __init__(self):
        self.calls = []

    def __call__(self, sub, payload):
        self.calls.append((sub.user_id, payload))


def subscribe(session, user="u1"):
    session.add(
        PushSubscription(user_id=user, endpoint=f"https://push/{user}", p256dh="k", auth="a")
    )
    session.commit()


def test_push_runs_without_dart(session):
    open_position(session, "u1", "005930", stop=96)
    subscribe(session)
    sender = RecordingSender()
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY, dart=None, llm=None, push_sender=sender)
    assert result.alerts == 1 and result.pushes_sent == 1
    assert [c[0] for c in sender.calls] == ["u1"]
    assert session.query(Alert).one().pushed_at is not None


def test_push_after_weaken_step(session):
    holder_with_reason(session)
    subscribe(session)
    sender = RecordingSender()
    result = run_pipeline(
        session,
        "morning",
        FakeBars({}),
        TODAY,
        judge_dart(),
        llm=llm_responses(),
        weaken_since=HOUR_AGO,
        push_sender=sender,
    )
    assert result.weaken_alerts == 1 and result.pushes_sent == 1
    assert sender.calls[0][1]["body"] == "산 이유를 약하게 할 수 있는 공시가 있어요"


def test_push_step_failure_keeps_earlier_work(session, monkeypatch, caplog):
    open_position(session, "u1", "005930", stop=96)

    def boom(*args, **kwargs):
        raise RuntimeError("https://push/secret-endpoint")

    monkeypatch.setattr(run_module, "send_pending_pushes", boom)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY, push_sender=RecordingSender())
    assert result.pushes_sent == 0
    assert "push step aborted: RuntimeError" in caplog.text
    assert "secret-endpoint" not in caplog.text
    assert session.query(Alert).count() == 1


def test_no_sender_no_push(session):
    open_position(session, "u1", "005930", stop=96)
    subscribe(session)
    fake = FakeBars({"005930": [bar(BEFORE, 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY, push_sender=None)
    assert result.pushes_sent == 0
    session.add(
        Alert(
            user_id="u1",
            position_id=session.query(Alert).one().position_id,
            kind="disclosure",
            basis="rcept-1",
            trade_date=TODAY,
        )
    )
    session.commit()
    run_pipeline(session, "morning", fake, TODAY, push_sender=None)
    kinds = {a.kind: a.pushed_at for a in session.query(Alert)}
    assert kinds["price_stop"] is not None  # stamped, not sent
    assert kinds["disclosure"] is None


def test_push_libraries_are_quiet_at_debug():
    _configure_logging()
    for name in ("urllib3", "requests", "pywebpush"):
        assert logging.getLogger(name).level == logging.WARNING
