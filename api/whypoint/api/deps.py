from functools import lru_cache

from whypoint.core.auth import CurrentUser, get_current_user
from whypoint.core.config import get_settings
from whypoint.core.db import get_session
from whypoint.sources.dart import DartClient, DartSource
from whypoint.sources.prices import MarketPrices, PriceSource

__all__ = [
    "CurrentUser",
    "DartSource",
    "PriceSource",
    "get_current_user",
    "get_dart_source",
    "get_price_source",
    "get_session",
]

_prices = MarketPrices()


def get_price_source() -> PriceSource:
    return _prices


@lru_cache(maxsize=1)
def _dart_client(api_key: str) -> DartClient:
    return DartClient(api_key, timeout=3.0)


def get_dart_source() -> DartSource | None:
    api_key = get_settings().dart_api_key
    return _dart_client(api_key) if api_key else None
