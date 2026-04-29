from scraper.adapters.base import BaseAdapter, ProductData, ScraperError, SearchResult
from scraper.adapters.goldapple import GoldAppleAdapter
from scraper.adapters.letu import LetuAdapter

# Registry: adapter_name -> class
ADAPTER_REGISTRY: dict[str, type[BaseAdapter]] = {
    GoldAppleAdapter.adapter_name: GoldAppleAdapter,
    LetuAdapter.adapter_name: LetuAdapter,
}


def get_adapter(adapter_name: str, capmonster_api_key: str | None = None) -> BaseAdapter:
    """Instantiate an adapter by name."""
    cls = ADAPTER_REGISTRY.get(adapter_name)
    if cls is None:
        raise ValueError(
            f"Unknown adapter: {adapter_name!r}. "
            f"Available: {list(ADAPTER_REGISTRY.keys())}"
        )
    return cls(capmonster_api_key=capmonster_api_key)


__all__ = [
    "BaseAdapter",
    "ProductData",
    "SearchResult",
    "ScraperError",
    "GoldAppleAdapter",
    "LetuAdapter",
    "ADAPTER_REGISTRY",
    "get_adapter",
]
