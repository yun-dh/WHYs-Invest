import pytest

from whypoint.sources import prices
from whypoint.sources.prices import MarketPrices


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def fake_fetch(monkeypatch, table: dict[str, int | Exception]):
    """Patch the per-code fetch; returns the list of codes actually fetched."""
    fetched: list[str] = []

    def fetch(code: str) -> int:
        fetched.append(code)
        value = table[code]
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(prices, "_fetch_close", fetch)
    return fetched


def test_returns_only_requested_codes_with_a_positive_close(monkeypatch):
    fake_fetch(monkeypatch, {"005930": 70000, "000660": 0, "999999": RuntimeError("unknown")})
    got = MarketPrices().latest_close(["005930", "000660", "999999"])
    assert got == {"005930": 70000}


def test_one_failing_code_does_not_hide_the_others(monkeypatch):
    fake_fetch(monkeypatch, {"005930": 70000, "0000D0": RuntimeError("no data")})
    assert MarketPrices().latest_close(["0000D0", "005930"]) == {"005930": 70000}


def test_no_codes_means_no_fetch(monkeypatch):
    fetched = fake_fetch(monkeypatch, {})
    assert MarketPrices().latest_close([]) == {}
    assert fetched == []


def test_successful_lookups_are_cached_per_code_until_the_ttl_expires(monkeypatch):
    fetched = fake_fetch(monkeypatch, {"005930": 70000, "000660": 120000})
    clock = Clock()
    source = MarketPrices(ttl=600, failure_ttl=120, clock=clock)

    source.latest_close(["005930"])
    source.latest_close(["005930", "000660"])  # only the new code is fetched
    assert sorted(fetched) == ["000660", "005930"]

    clock.now += 601
    source.latest_close(["005930"])
    assert fetched.count("005930") == 2


def test_failures_are_cached_briefly_so_a_dead_source_is_not_hammered(monkeypatch):
    fetched = fake_fetch(monkeypatch, {"005930": RuntimeError("source down")})
    clock = Clock()
    source = MarketPrices(ttl=600, failure_ttl=120, clock=clock)

    assert source.latest_close(["005930"]) == {}
    assert source.latest_close(["005930"]) == {}
    assert fetched == ["005930"]

    clock.now += 121
    source.latest_close(["005930"])
    assert fetched == ["005930", "005930"]


def test_cache_does_not_grow_without_bound(monkeypatch):
    table = {f"{n:06d}": 1000 for n in range(50)}
    fake_fetch(monkeypatch, table)
    source = MarketPrices(max_entries=10)
    source.latest_close(list(table))
    assert len(source._cache) <= 10


@pytest.mark.parametrize("bad", ["", "abc", "1234567", "005930; DROP"])
def test_malformed_codes_are_not_sent_to_the_source(monkeypatch, bad):
    fetched = fake_fetch(monkeypatch, {})
    assert MarketPrices().latest_close([bad]) == {}
    assert fetched == []
