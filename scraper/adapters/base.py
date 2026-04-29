"""
Abstract base adapter. All site adapters must implement this interface.
"""
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class ProductData:
    """Normalized product data returned by adapters."""

    url: str
    name: Optional[str] = None
    price: Optional[float] = None
    sku: Optional[str] = None
    is_available: bool = True
    currency: str = "RUB"
    raw_price_str: Optional[str] = None   # original price text before parsing
    extra: dict = field(default_factory=dict)  # adapter-specific extras

    def __post_init__(self):
        # Ensure price is float or None
        if self.price is not None:
            self.price = float(self.price)


@dataclass
class SearchResult:
    """One item from a search results page."""

    url: str
    name: str
    price: Optional[float] = None
    sku: Optional[str] = None
    is_available: bool = True


class BaseAdapter(ABC):
    """
    Abstract base class for site scrapers.

    Subclasses must implement:
      - get_product_price(url) -> ProductData
      - search_product(query) -> list[SearchResult]
    """

    #: short identifier matching Competitor.adapter_name in the DB
    adapter_name: str = ""

    def __init__(self, capmonster_api_key: Optional[str] = None):
        self.capmonster_api_key = capmonster_api_key
        self._log = logging.getLogger(f"adapter.{self.adapter_name}")

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    @abstractmethod
    async def get_product_price(self, url: str) -> ProductData:
        """
        Scrape a single product page and return normalized ProductData.

        Raises:
            ScraperError: on unrecoverable failure after all retries.
        """
        ...

    @abstractmethod
    async def search_product(self, query: str) -> list[SearchResult]:
        """
        Search the site for a product by name/sku.

        Returns a list of up to 10 most relevant results.
        Raises:
            ScraperError: on unrecoverable failure.
        """
        ...

    # ------------------------------------------------------------------
    # Helpers (shared across adapters)
    # ------------------------------------------------------------------

    @staticmethod
    def parse_price(text: Optional[str]) -> Optional[float]:
        """
        Parse Russian price string like '1 234 ₽', '1234.50' -> float.
        Returns None if parsing fails.
        """
        if not text:
            return None
        # Remove spaces, non-breaking spaces, currency symbols
        cleaned = (
            text.replace("\xa0", "")
                .replace(" ", "")
                .replace("₽", "")
                .replace("руб", "")
                .replace(".", "")   # thousands separator in Russian format
                .replace(",", ".")  # decimal comma -> dot
                .strip()
        )
        try:
            return float(cleaned)
        except (ValueError, TypeError):
            # Try extracting digits only as fallback
            import re
            digits = re.sub(r"[^\d]", "", text)
            if digits:
                return float(digits)
            return None

    async def solve_captcha_if_needed(self, page) -> bool:
        """
        Attempt to solve captcha via CapMonster if API key is set.
        Returns True if captcha was solved (or not present), False on failure.
        """
        if not self.capmonster_api_key:
            self._log.warning("CAPMONSTER_API_KEY not set — captcha solving disabled.")
            return False

        try:
            import httpx

            # Detect reCAPTCHA site key from page
            site_key_el = await page.query_selector("[data-sitekey]")
            if not site_key_el:
                return True  # no captcha found

            site_key = await site_key_el.get_attribute("data-sitekey")
            page_url = page.url

            self._log.info(f"Captcha detected, sending to CapMonster (sitekey={site_key})")

            async with httpx.AsyncClient(timeout=120) as client:
                # Create task
                resp = await client.post(
                    "https://api.capmonster.cloud/createTask",
                    json={
                        "clientKey": self.capmonster_api_key,
                        "task": {
                            "type": "RecaptchaV2TaskProxyless",
                            "websiteURL": page_url,
                            "websiteKey": site_key,
                        },
                    },
                )
                task_id = resp.json().get("taskId")
                if not task_id:
                    self._log.error("CapMonster did not return taskId")
                    return False

                # Poll for result
                import asyncio
                for _ in range(30):
                    await asyncio.sleep(3)
                    res = await client.post(
                        "https://api.capmonster.cloud/getTaskResult",
                        json={"clientKey": self.capmonster_api_key, "taskId": task_id},
                    )
                    data = res.json()
                    if data.get("status") == "ready":
                        token = data["solution"]["gRecaptchaResponse"]
                        # Inject token
                        await page.evaluate(
                            f'document.getElementById("g-recaptcha-response").innerHTML = "{token}";'
                        )
                        await page.evaluate(
                            "document.getElementById('g-recaptcha-response').dispatchEvent(new Event('change'));"
                        )
                        self._log.info("Captcha solved successfully")
                        return True

            self._log.warning("Captcha solving timed out")
            return False

        except Exception as exc:
            self._log.exception(f"Captcha solving failed: {exc}")
            return False


class ScraperError(Exception):
    """Raised when scraping fails after all retries."""
    pass
