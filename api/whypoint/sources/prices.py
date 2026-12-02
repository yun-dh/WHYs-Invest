import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol

logger = logging.getLogger(__name__)


class PriceSource(Protocol):
    def latest_close(self, codes: list[str]) -> dict[str, int]:
        """Latest closing prices. Codes that cannot be priced are left out, never raised."""
        ...


def _fetch_closes() -> dict[str, int]:
    """Closing price for every listed ticker on the nearest business day (pykrx scrapes KRX)."""
    from pykrx import stock

    day = stock.get_nearest_business_day_in_a_week()
    frame = stock.get_market_ohlcv_by_ticker(day, market="ALL")
    return {str(ticker): int(close) for ticker, close in frame["종가"].items()}


class PykrxPrices:
    """pykrx-backed prices. One lookup downloads every ticker, so results are cached."""

    def __init__(
        self,
        ttl: float = 600.0,
        failure_ttl: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._ttl = ttl
        self._failure_ttl = failure_ttl
        self._clock = clock
        self._lock = threading.Lock()
        self._closes: dict[str, int] | None = None
        self._expires = 0.0

    def _closes_now(self) -> dict[str, int]:
        with self._lock:
            now = self._clock()
            if self._closes is not None and now < self._expires:
                return self._closes
            try:
                closes, ttl = _fetch_closes(), self._ttl
            except Exception:
                logger.exception("price lookup failed")
                # Remember failures briefly so a dead source is not hammered.
                closes, ttl = {}, self._failure_ttl
            self._closes, self._expires = closes, now + ttl
            return closes

    def latest_close(self, codes: list[str]) -> dict[str, int]:
        if not codes:
            return {}
        closes = self._closes_now()
        return {code: closes[code] for code in codes if closes.get(code, 0) > 0}
