from datetime import date

import pandas as pd

from whypoint.sources import prices
from whypoint.sources.prices import Bar, MarketBars


def _frame():
    idx = pd.to_datetime(["2026-12-02", "2026-12-03"])
    return pd.DataFrame(
        {
            "Open": [197300, 195500],
            "High": [202500, 202000],
            "Low": [191600, 194500],
            "Close": [192000, 200000],
            "Volume": [1, 1],
            "Change": [0.0, 0.0],
        },
        index=idx,
    )


def test_frame_rows_become_bars_in_date_order(monkeypatch):
    monkeypatch.setattr(prices, "_read_frame", lambda code, start: _frame().iloc[::-1])
    bars = MarketBars().daily_bars("005930", date(2026, 11, 1))
    assert bars == [
        Bar(date(2026, 12, 2), 197300, 202500, 191600, 192000),
        Bar(date(2026, 12, 3), 195500, 202000, 194500, 200000),
    ]


def test_bars_with_non_positive_prices_are_dropped(monkeypatch):
    # A suspended day may come back with zero open/high/low; a zero low would fake a stop touch.
    frame = _frame()
    frame.loc[frame.index[0], ["Open", "High", "Low"]] = 0
    monkeypatch.setattr(prices, "_read_frame", lambda code, start: frame)
    bars = MarketBars().daily_bars("005930", date(2026, 11, 1))
    assert [b.trade_date for b in bars] == [date(2026, 12, 3)]


def test_source_failure_returns_empty(monkeypatch):
    def boom(code, start):
        raise RuntimeError("blocked")

    monkeypatch.setattr(prices, "_read_frame", boom)
    assert MarketBars().daily_bars("005930", date(2026, 11, 1)) == []


def test_malformed_code_is_not_fetched(monkeypatch):
    calls = []
    monkeypatch.setattr(prices, "_read_frame", lambda code, start: calls.append(code))
    assert MarketBars().daily_bars("bad", date(2026, 11, 1)) == []
    assert calls == []
