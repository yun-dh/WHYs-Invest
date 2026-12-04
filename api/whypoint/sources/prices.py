import logging
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol

logger = logging.getLogger(__name__)

_CODE = re.compile(r"[0-9A-Z]{6}")


class PriceSource(Protocol):
    def latest_close(self, codes: list[str]) -> dict[str, int]:
        """Latest closing prices. Codes that cannot be priced are left out, never raised."""
        ...


def _fetch_close(code: str) -> int:
    """Latest daily close for one ticker via FinanceDataReader (Naver Finance, no login)."""
    import FinanceDataReader as fdr

    frame = fdr.DataReader(code, (date.today() - timedelta(days=10)).isoformat())
    return int(frame["Close"].iloc[-1])


class MarketPrices:
    """Per-ticker prices with a TTL cache. Failures are cached too, for a shorter time."""

    def __init__(
        self,
        ttl: float = 600.0,
        failure_ttl: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
        max_entries: int = 2000,
        max_workers: int = 8,
    ):
        self._ttl = ttl
        self._failure_ttl = failure_ttl
        self._clock = clock
        self._max_entries = max_entries
        self._max_workers = max_workers
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[int, float]] = {}  # code -> (close, expires_at); 0 = failed

    def _fetch_safely(self, code: str) -> int:
        try:
            return max(_fetch_close(code), 0)
        except Exception as exc:
            logger.warning("price lookup failed for %s: %r", code, exc)
            return 0

    def latest_close(self, codes: list[str]) -> dict[str, int]:
        wanted = list(dict.fromkeys(c for c in codes if _CODE.fullmatch(c)))
        if not wanted:
            return {}

        now = self._clock()
        with self._lock:
            stale = [c for c in wanted if c not in self._cache or self._cache[c][1] <= now]

        if stale:
            with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
                fetched = dict(zip(stale, pool.map(self._fetch_safely, stale), strict=True))
            with self._lock:
                for code, close in fetched.items():
                    ttl = self._ttl if close > 0 else self._failure_ttl
                    self._cache[code] = (close, now + ttl)
                while len(self._cache) > self._max_entries:
                    self._cache.pop(next(iter(self._cache)))  # oldest insertion first

        with self._lock:
            result = {c: self._cache[c][0] for c in wanted if c in self._cache}
        return {c: v for c, v in result.items() if v > 0}


@dataclass(frozen=True)
class Bar:
    trade_date: date
    open: int
    high: int
    low: int
    close: int


class BarSource(Protocol):
    def daily_bars(self, code: str, start: date) -> list[Bar]:
        """Daily bars from `start`, oldest first. Failures give [], never raise."""
        ...


def _read_frame(code: str, start: date):
    import FinanceDataReader as fdr

    return fdr.DataReader(code, start.isoformat())


def _frame_to_bars(frame) -> list[Bar]:
    bars = [
        Bar(
            trade_date=index.date(),
            open=int(row["Open"]),
            high=int(row["High"]),
            low=int(row["Low"]),
            close=int(row["Close"]),
        )
        for index, row in frame.iterrows()
    ]
    # A zero or negative price (e.g. a suspended day) is not a real quote; judging it would fake
    # a stop touch, so such bars are left out.
    valid = [b for b in bars if min(b.open, b.high, b.low, b.close) > 0]
    return sorted(valid, key=lambda b: b.trade_date)


class MarketBars:
    """Daily bar history via FinanceDataReader, uncached (the pipeline runs twice a day)."""

    def daily_bars(self, code: str, start: date) -> list[Bar]:
        if not _CODE.fullmatch(code):
            return []
        try:
            return _frame_to_bars(_read_frame(code, start))
        except Exception as exc:
            logger.warning("bar lookup failed for %s: %r", code, exc)
            return []
