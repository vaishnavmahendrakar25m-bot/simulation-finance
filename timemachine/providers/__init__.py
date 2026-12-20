from .base import Bar, Contract, Provider, ProviderError, MarketSpec, previous_trading_day  # noqa: F401
from .demo import DemoProvider
from .groww import GrowwProvider
from .polygon import PolygonProvider
from .upstox import UpstoxProvider

PROVIDERS = {
    "groww": GrowwProvider,
    "upstox": UpstoxProvider,
    "polygon": PolygonProvider,
    "demo": DemoProvider,
}


def make_provider(key: str, settings: dict) -> Provider:
    if key not in PROVIDERS:
        raise ProviderError(f"Unknown data source '{key}'")
    return PROVIDERS[key](settings)
