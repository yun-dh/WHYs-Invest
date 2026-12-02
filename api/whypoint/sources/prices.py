import logging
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
    def latest_close(self, codes: list[str]) -> dict[str, int]:
        if not codes:
            return {}
        try:
            closes = _fetch_closes()
        except Exception:
            logger.exception("price lookup failed")
            return {}
        return {code: closes[code] for code in codes if closes.get(code, 0) > 0}
