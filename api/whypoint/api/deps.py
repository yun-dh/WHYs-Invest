from whypoint.core.auth import CurrentUser, get_current_user
from whypoint.core.db import get_session
from whypoint.sources.prices import MarketPrices, PriceSource

__all__ = [
    "CurrentUser",
    "PriceSource",
    "get_current_user",
    "get_price_source",
    "get_session",
]

_prices = MarketPrices()


def get_price_source() -> PriceSource:
    return _prices
