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
