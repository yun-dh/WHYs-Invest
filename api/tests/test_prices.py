from whypoint.sources import prices
from whypoint.sources.prices import PykrxPrices


def test_latest_close_returns_only_requested_codes_with_a_positive_close(monkeypatch):
    monkeypatch.setattr(
        prices, "_fetch_closes", lambda: {"005930": 70000, "000660": 0, "000001": 5}
    )
    assert PykrxPrices().latest_close(["005930", "000660", "999999"]) == {"005930": 70000}


def test_latest_close_swallows_source_failures(monkeypatch):
    def boom():
        raise RuntimeError("KRX blocked us")

    monkeypatch.setattr(prices, "_fetch_closes", boom)
    assert PykrxPrices().latest_close(["005930"]) == {}


def test_latest_close_with_no_codes_does_not_hit_the_source(monkeypatch):
    def boom():
        raise AssertionError("should not be called")

    monkeypatch.setattr(prices, "_fetch_closes", boom)
    assert PykrxPrices().latest_close([]) == {}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def counting_fetch(monkeypatch, result=None, error=None):
    calls = {"n": 0}

    def fetch():
        calls["n"] += 1
        if error:
            raise error
        return result

    monkeypatch.setattr(prices, "_fetch_closes", fetch)
    return calls


def test_successful_lookups_are_cached_until_the_ttl_expires(monkeypatch):
    calls = counting_fetch(monkeypatch, result={"005930": 70000})
    clock = Clock()
    source = PykrxPrices(ttl=600, failure_ttl=120, clock=clock)

    source.latest_close(["005930"])
    source.latest_close(["005930"])
    assert calls["n"] == 1

    clock.now += 601
    source.latest_close(["005930"])
    assert calls["n"] == 2


def test_failures_are_cached_briefly_so_a_dead_source_is_not_hammered(monkeypatch):
    calls = counting_fetch(monkeypatch, error=RuntimeError("KRX login required"))
    clock = Clock()
    source = PykrxPrices(ttl=600, failure_ttl=120, clock=clock)

    assert source.latest_close(["005930"]) == {}
    assert source.latest_close(["005930"]) == {}
    assert calls["n"] == 1

    clock.now += 121
    source.latest_close(["005930"])
    assert calls["n"] == 2
