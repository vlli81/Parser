"""
Adapter for goldapple.ru — via ZenRows (handles CloudFlare automatically).
"""
import asyncio
import logging
import os
import re
from typing import Optional

import httpx

from scraper.adapters.base import BaseAdapter, ProductData, ScraperError, SearchResult

logger = logging.getLogger(__name__)

ZENROWS_KEY = os.getenv("ZENROWS_KEY", "")
ZENROWS_URL = "https://api.zenrows.com/v1/"
MAX_RETRIES = 3


class GoldAppleAdapter(BaseAdapter):
    adapter_name = "goldapple"

    def __init__(self, capmonster_api_key: Optional[str] = None):
        super().__init__(capmonster_api_key)
        self._zenrows_key = ZENROWS_KEY

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get_product_price(self, url: str) -> ProductData:
        last_exc: Optional[Exception] = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                return await self._fetch(url)
            except ScraperError as exc:
                last_exc = exc
                self._log.warning(f"Attempt {attempt}/{MAX_RETRIES} failed for {url}: {exc}")
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(5 * attempt)
        raise ScraperError(f"Failed to scrape {url} after {MAX_RETRIES} attempts: {last_exc}")

    async def search_product(self, query: str) -> list[SearchResult]:
        url = f"https://goldapple.ru/search?text={query.replace(' ', '+')}"
        try:
            return await self._search(url)
        except Exception as exc:
            raise ScraperError(f"Search failed for '{query}': {exc}") from exc

    # ------------------------------------------------------------------
    # ZenRows fetch
    # ------------------------------------------------------------------

    async def _fetch(self, url: str) -> ProductData:
        if not self._zenrows_key:
            raise ScraperError("ZENROWS_KEY не задан")

        params = {
            "apikey": self._zenrows_key,
            "url": url,
            "js_render": "true",
            "premium_proxy": "true",
            "proxy_country": "ru",
            "wait": "5000",
        }

        self._log.info(f"ZenRows → {url}")
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.get(ZENROWS_URL, params=params)

        if r.status_code == 422:
            raise ScraperError(f"ZenRows: неверные параметры — {r.text[:200]}")
        if r.status_code == 429:
            raise ScraperError("ZenRows: rate limit, подождите")
        if r.status_code != 200:
            raise ScraperError(f"ZenRows вернул {r.status_code}: {r.text[:200]}")

        html = r.text
        return self._parse_html(html, url)

    async def _search(self, url: str) -> list[SearchResult]:
        if not self._zenrows_key:
            return []
        params = {
            "apikey": self._zenrows_key,
            "url": url,
            "js_render": "true",
            "premium_proxy": "true",
            "proxy_country": "ru",
            "wait": "2000",
        }
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.get(ZENROWS_URL, params=params)
        if r.status_code != 200:
            return []
        return self._parse_search_html(r.text)

    # ------------------------------------------------------------------
    # HTML парсинг
    # ------------------------------------------------------------------

    def _parse_html(self, html: str, url: str) -> ProductData:
        # 1. Надёжный способ — itemprop="price" content="XXXX"
        price = None
        m = re.search(r'itemprop="price"\s+content="([\d.]+)"', html)
        if m:
            try:
                price = float(m.group(1))
            except ValueError:
                pass

        # 2. Fallback — текст в div с классом _ga-price
        if price is None:
            m2 = re.search(r'_ga-price[^"]*"[^>]*><!---->\s*([\d\s]+)\s*<span', html)
            if m2:
                price = self.parse_price(m2.group(1))

        # 3. Fallback — любой itemprop price
        if price is None:
            all_prices = re.findall(r'itemprop="price"[^>]*content="([\d.]+)"', html)
            for p in all_prices:
                try:
                    val = float(p)
                    if 100 < val < 500_000:
                        price = val
                        break
                except ValueError:
                    pass

        if price is None:
            raise ScraperError(f"Не удалось найти цену на {url}")

        # Название
        name = None
        og = re.search(r'property="og:title"[^>]+content="([^"]+)"', html)
        if og:
            name = og.group(1).strip()
        if not name:
            t = re.search(r'<title>([^<]+)</title>', html)
            if t:
                name = t.group(1).split("—")[0].split("|")[0].strip()

        # Наличие
        is_available = 'itemprop="availability"' not in html or \
                       'OutOfStock' not in html

        self._log.info(f"GoldApple OK: name={name!r} price={price} available={is_available}")
        return ProductData(url=url, name=name, price=price, is_available=is_available)

    def _parse_search_html(self, html: str) -> list[SearchResult]:
        results = []
        cards = re.findall(
            r'href="(/\d{13,}-[^"]+)"[^>]*>.*?itemprop="price"\s+content="([\d.]+)"',
            html, re.DOTALL
        )
        for href, price_str in cards[:10]:
            try:
                price = float(price_str)
                results.append(SearchResult(
                    url=f"https://goldapple.ru{href}",
                    name="",
                    price=price,
                ))
            except ValueError:
                pass
        return results
