from datetime import date

import pytest
from sqlalchemy import func, select

from whypoint.holdings.service import InvalidTrade, NotFound, record_buy, record_sell
from whypoint.models import ReasonCard, SellRule, Stock
from whypoint.reasons.service import add_reason_version, latest_reason, set_sell_rule

D1 = date(2026, 1, 1)


@pytest.fixture
def position(session, user_id):
    session.add(Stock(code="005930", name="삼성전자", market="KOSPI"))
    session.commit()
    return record_buy(session, user_id, "005930", D1, 1000, 10)


def rule_kwargs(**overrides):
    base = dict(
        target_price=None,
        stop_price=None,
        chart_preset=None,
        chart_param=None,
        notify_on_weaken=True,
    )
    return base | overrides


def test_reason_versions_increment_and_keep_history(session, user_id, position):
    add_reason_version(session, user_id, position.id, ["earnings"], "첫 이유", None)
    second = add_reason_version(
        session, user_id, position.id, ["theme", "chart"], "바뀐 이유", "공시 제목"
    )

    assert second.version == 2
    assert second.status == "keep"
    assert latest_reason(session, position.id).version == 2
    assert latest_reason(session, position.id).types == ["theme", "chart"]
    rows = session.scalars(select(ReasonCard).where(ReasonCard.position_id == position.id)).all()
    assert sorted(r.version for r in rows) == [1, 2]
    assert {r.memo for r in rows} == {"첫 이유", "바뀐 이유"}


def test_latest_reason_is_none_without_cards(session, position):
    assert latest_reason(session, position.id) is None


def test_reason_with_empty_types_raises(session, user_id, position):
    with pytest.raises(InvalidTrade):
        add_reason_version(session, user_id, position.id, [], "메모만", None)


def test_reason_with_unknown_type_raises(session, user_id, position):
    with pytest.raises(InvalidTrade):
        add_reason_version(session, user_id, position.id, ["earnings", "astrology"], None, None)
    assert session.scalar(select(func.count()).select_from(ReasonCard)) == 0


def test_sell_rule_upsert_keeps_a_single_row(session, user_id, position):
    set_sell_rule(session, user_id, position.id, **rule_kwargs(target_price=1500))
    rule = set_sell_rule(
        session, user_id, position.id, **rule_kwargs(stop_price=800, notify_on_weaken=False)
    )
    assert rule.target_price is None
    assert rule.stop_price == 800
    assert rule.notify_on_weaken is False
    assert session.scalar(select(func.count()).select_from(SellRule)) == 1


def test_drop_pct_requires_param(session, user_id, position):
    with pytest.raises(InvalidTrade):
        set_sell_rule(session, user_id, position.id, **rule_kwargs(chart_preset="drop_pct"))
    rule = set_sell_rule(
        session, user_id, position.id, **rule_kwargs(chart_preset="drop_pct", chart_param=10)
    )
    assert rule.chart_param == 10


def test_param_is_cleared_for_presets_that_do_not_use_it(session, user_id, position):
    rule = set_sell_rule(
        session, user_id, position.id, **rule_kwargs(chart_preset="below_ma20", chart_param=10)
    )
    assert rule.chart_param is None


@pytest.mark.parametrize("field", ["target_price", "stop_price"])
def test_nonpositive_prices_raise(session, user_id, position, field):
    with pytest.raises(InvalidTrade):
        set_sell_rule(session, user_id, position.id, **rule_kwargs(**{field: 0}))
    with pytest.raises(InvalidTrade):
        set_sell_rule(session, user_id, position.id, **rule_kwargs(**{field: -5}))


def test_unknown_chart_preset_raises(session, user_id, position):
    with pytest.raises(InvalidTrade):
        set_sell_rule(session, user_id, position.id, **rule_kwargs(chart_preset="moon_phase"))


def test_closed_position_rejects_reason_and_rule_changes(session, user_id, position):
    record_sell(session, user_id, position.id, D1, 1100, 10, "other")
    with pytest.raises(InvalidTrade):
        add_reason_version(session, user_id, position.id, ["theme"], None, None)
    with pytest.raises(InvalidTrade):
        set_sell_rule(session, user_id, position.id, **rule_kwargs(target_price=2000))


def test_other_users_position_is_notfound(session, other_user_id, position):
    with pytest.raises(NotFound):
        add_reason_version(session, other_user_id, position.id, ["theme"], None, None)
    with pytest.raises(NotFound):
        set_sell_rule(session, other_user_id, position.id, **rule_kwargs(target_price=2000))
