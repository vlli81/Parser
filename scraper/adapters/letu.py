"""
Adapter for letu.ru (SPA, requires Playwright + anti-bot measures).
"""
import asyncio
import logging
import random
from typing import Optional

from playwright.async_api import async_playwright, TimeoutError as PwTimeout

from scraper.adapters.base import BaseAdapter, ProductData, ScraperError, SearchResult

logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_3 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
]

SEARCH_URL = "https://letu.ru/search?q={query}"
MAX_RETRIES = 3
MIN_DELAY = 1.0
MAX_DELAY = 3.0


class LetuAdapter(BaseAdapter):
    """Scraper for letu.ru."""

    adapter_name = "letu"

    def __init__(self, capmonster_api_key: Optional[str] = None):
        super().__init__(capmonster_api_key)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get_product_price(self, url: str) -> ProductData:
        """Fetch product page and return price/availability."""
        last_exc: Optional[Exception] = None

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                result = await self._scrape_product_page(url)
                return result
            except ScraperError as exc:
                last_exc = exc
                self._log.warning(f"Attempt {attempt}/{MAX_RETRIES} failed for {url}: {exc}")
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(random.uniform(MIN_DELAY * 2, MAX_DELAY * 3))

        raise ScraperError(
            f"Failed to scrape {url} after {MAX_RETRIES} attempts: {last_exc}"
        )

    async def search_product(self, query: str) -> list[SearchResult]:
        """Search letu.ru and return list of results."""
        url = SEARCH_URL.format(query=query.replace(" ", "+"))
        try:
            return await self._scrape_search_page(url, query)
        except Exception as exc:
            raise ScraperError(f"Search failed for '{query}': {exc}") from exc

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _scrape_product_page(self, url: str) -> ProductData:
        ua = random.choice(USER_AGENTS)
        delay = random.uniform(MIN_DELAY, MAX_DELAY)

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-blink-features=AutomationControlled",
                    "--disable-dev-shm-usage",
                ],
            )
            context = await browser.new_context(
                user_agent=ua,
                viewport={"width": 1440, "height": 900},
                locale="ru-RU",
                timezone_id="Europe/Moscow",
                extra_http_headers={
                    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Referer": "https://letu.ru/",
                },
            )

            await context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
            )

            page = await context.new_page()
            try:
                await asyncio.sleep(delay)
                await page.goto(url, wait_until="domcontentloaded", timeout=30_000)

                # letu.ru loads prices lazily; wait for price element
                try:
                    await page.wait_for_selector(
                        "[data-testid='product-price'], .product-price, .pdp__price, [class*='Price']",
                        timeout=20_000,
                    )
                except PwTimeout:
                    if await page.query_selector(".g-recaptcha, #challenge-form, [data-type='ReCaptchaV2']"):
                        solved = await self.solve_captcha_if_needed(page)
                        if solved:
                            await page.wait_for_selector(
                                "[data-testid='product-price'], .product-price",
                                timeout=20_000,
                            )
                        else:
                            raise ScraperError("Captcha detected and could not be solved")
                    else:
                        raise ScraperError(f"Price selector not found on {url}")

                # --- Extract name ---
                name = await self._extract_text(page, [
                    "h1[data-testid='product-name']",
                    "h1.pdp__product-name",
                    ".product-name h1",
                    ".pdp-product__name",
                    "h1",
                ])

                # --- Extract price ---
                # letu.ru CSS: .product-price__current, [class*='currentPrice'], span[class*='Price']
                raw_price = await self._extract_text(page, [
                    "[data-testid='product-price-current']",
                    ".product-price__current",
                    "[class*='currentPrice']",
                    "[class*='CurrentPrice']",
                    ".pdp__price .price-current",
                    "[class*='Price']:not([class*='old']):not([class*='Old'])",
                ])

                # --- Extract SKU ---
                sku = await self._extract_text(page, [
                    "[data-testid='product-sku']",
                    ".product-sku",
                    "[class*='Sku']",
                    "[class*='sku']",
                ])

                # Availability: check for out-of-stock button/label
                is_available = True
                unavail = await page.query_selector(
                    "[data-testid='out-of-stock'], .pdp__out-of-stock, button[disabled][class*='AddToCart']"
                )
                if unavail:
                    is_available = False

                # Also check add-to-cart button existence
                add_btn = await page.query_selector(
                    "button[data-testid='add-to-cart']:not([disabled]), .pdp__add-to-cart:not([disabled])"
                )
                if add_btn is None and not unavail:
                    # Might be unavailable if no active add-to-cart
                    is_available = False

                price = self.parse_price(raw_price)
                self._log.info(
                    f"Letu scraped: name={name!r} price={price} sku={sku} available={is_available}"
                )

                return ProductData(
                    url=url,
                    name=name,
                    price=price,
                    sku=sku,
                    is_available=is_available,
                    raw_price_str=raw_price,
                )

            except ScraperError:
                raise
            except Exception as exc:
                raise ScraperError(f"Unexpected error scraping {url}: {exc}") from exc
            finally:
                await browser.close()

    async def _scrape_search_page(self, url: str, query: str) -> list[SearchResult]:
        ua = random.choice(USER_AGENTS)
        delay = random.uniform(MIN_DELAY, MAX_DELAY)
        results: list[SearchResult] = []

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
            )
            context = await browser.new_context(
                user_agent=ua,
                viewport={"width": 1440, "height": 900},
                locale="ru-RU",
            )
            await context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
            )
            page = await context.new_page()
            try:
                await asyncio.sleep(delay)
                await page.goto(url, wait_until="domcontentloaded", timeout=30_000)

                try:
                    await page.wait_for_selector(
                        "[data-testid='product-card'], .product-card, [class*='ProductCard']",
                        timeout=15_000,
                    )
                except PwTimeout:
                    self._log.warning(f"No search results for '{query}' on letu.ru")
                    return []

                cards = await page.query_selector_all(
                    "[data-testid='product-card'], .product-card, [class*='ProductCard']"
                )
                for card in cards[:10]:
                    try:
                        link_el = await card.query_selector("a[href]")
                        href = await link_el.get_attribute("href") if link_el else None
                        if href and not href.startswith("http"):
                            href = "https://letu.ru" + href

                        name_el = await card.query_selector(
                            "[data-testid='product-name'], .product-card__name, [class*='ProductName']"
                        )
                        name = await name_el.inner_text() if name_el else ""

                        price_el = await card.query_selector(
                            "[class*='currentPrice'], [class*='CurrentPrice'], .product-card__price"
                        )
                        raw_price = await price_el.inner_text() if price_el else None
                        price = self.parse_price(raw_price)

                        if href and name:
                            results.append(SearchResult(
                                url=href.strip(),
                                name=name.strip(),
                                price=price,
                            ))
                    except Exception as exc:
                        self._log.debug(f"Error parsing search card: {exc}")
                        continue

            finally:
                await browser.close()

        return results

    # ------------------------------------------------------------------
    # DOM helpers
    # ------------------------------------------------------------------

    @staticmethod
    async def _extract_text(page, selectors: list[str]) -> Optional[str]:
        for sel in selectors:
            el = await page.query_selector(sel)
            if el:
                text = await el.inner_text()
                if text:
                    return text.strip()
        return None

    @staticmethod
    async def _extract_attr(page, selectors: list[str], attr: str) -> Optional[str]:
        for sel in selectors:
            el = await page.query_selector(sel)
            if el:
                val = await el.get_attribute(attr)
                if val:
                    return val.strip()
        return None
