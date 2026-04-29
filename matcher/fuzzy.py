"""
Fuzzy product matching using rapidfuzz.

Matching strategy:
  1. Exact SKU match → confidence=1.0, match_type=sku
  2. Token-based name similarity (rapidfuzz WRatio) → confidence=score/100
     - score >= 90: auto-confirm
     - score >= 70: pending confirmation
     - score < 70: not a match
"""
import logging
import re
from dataclasses import dataclass
from typing import Optional

from rapidfuzz import fuzz, process

logger = logging.getLogger(__name__)


@dataclass
class MatchCandidate:
    """A candidate match between a hollyshop product and a competitor product."""

    product_id: int
    competitor_product_id: int
    product_name: str
    competitor_name: str
    match_type: str          # "sku" | "fuzzy"
    confidence: float        # 0.0 – 1.0
    auto_confirm: bool       # True if confidence >= 0.90


# Threshold for auto-confirmation (no human review needed)
AUTO_CONFIRM_THRESHOLD = 0.90
# Minimum threshold to even consider a match
MIN_MATCH_THRESHOLD = 0.70


def normalize_name(name: str) -> str:
    """
    Normalize product name for comparison:
    - lowercase
    - remove extra whitespace
    - remove punctuation except hyphens
    - remove common noise words (ml, мл, г, oz, etc.)
    """
    name = name.lower()
    # Remove volume/weight units
    name = re.sub(r"\b\d+\s*(мл|ml|г|g|oz|л|l)\b", "", name)
    # Remove punctuation except hyphen
    name = re.sub(r"[^\w\s-]", " ", name)
    # Collapse whitespace
    name = re.sub(r"\s+", " ", name).strip()
    return name


def match_by_sku(
    product_id: int,
    product_sku: str,
    product_name: str,
    competitor_products: list[dict],  # [{"id": int, "sku": str | None, "name": str}]
) -> Optional[MatchCandidate]:
    """
    Try to find exact SKU match in competitor products.
    Returns first match or None.
    """
    if not product_sku:
        return None

    clean_sku = product_sku.strip().lower()
    for cp in competitor_products:
        cp_sku = cp.get("sku")
        if cp_sku and cp_sku.strip().lower() == clean_sku:
            return MatchCandidate(
                product_id=product_id,
                competitor_product_id=cp["id"],
                product_name=product_name,
                competitor_name=cp.get("name", ""),
                match_type="sku",
                confidence=1.0,
                auto_confirm=True,
            )
    return None


def match_by_name(
    product_id: int,
    product_name: str,
    competitor_products: list[dict],  # [{"id": int, "sku": str | None, "name": str}]
    top_n: int = 5,
) -> list[MatchCandidate]:
    """
    Fuzzy match product name against competitor product names.
    Returns a ranked list of MatchCandidates above MIN_MATCH_THRESHOLD.
    """
    if not product_name or not competitor_products:
        return []

    norm_product = normalize_name(product_name)

    # Build a lookup: normalized name -> original dict
    choices: dict[str, dict] = {}
    for cp in competitor_products:
        cp_name = cp.get("name") or ""
        if not cp_name:
            continue
        norm = normalize_name(cp_name)
        choices[norm] = cp

    if not choices:
        return []

    # rapidfuzz.process.extract returns list of (match, score, key)
    results = process.extract(
        norm_product,
        choices.keys(),
        scorer=fuzz.WRatio,
        limit=top_n,
        score_cutoff=MIN_MATCH_THRESHOLD * 100,
    )

    candidates = []
    for norm_name, score, _ in results:
        cp = choices[norm_name]
        confidence = round(score / 100, 4)
        candidates.append(
            MatchCandidate(
                product_id=product_id,
                competitor_product_id=cp["id"],
                product_name=product_name,
                competitor_name=cp.get("name", norm_name),
                match_type="fuzzy",
                confidence=confidence,
                auto_confirm=confidence >= AUTO_CONFIRM_THRESHOLD,
            )
        )

    return candidates


def find_best_match(
    product_id: int,
    product_name: str,
    product_sku: Optional[str],
    competitor_products: list[dict],
) -> Optional[MatchCandidate]:
    """
    Full matching pipeline:
    1. Try exact SKU
    2. Fall back to fuzzy name matching (return best)
    """
    # Step 1: SKU
    if product_sku:
        sku_match = match_by_sku(product_id, product_sku, product_name, competitor_products)
        if sku_match:
            logger.debug(
                f"SKU match: product {product_id} ↔ competitor_product {sku_match.competitor_product_id}"
            )
            return sku_match

    # Step 2: Fuzzy name
    fuzzy_matches = match_by_name(product_id, product_name, competitor_products, top_n=1)
    if fuzzy_matches:
        best = fuzzy_matches[0]
        logger.debug(
            f"Fuzzy match: '{product_name}' ↔ '{best.competitor_name}' "
            f"(confidence={best.confidence:.2f})"
        )
        return best

    return None


def rank_matches(
    product_id: int,
    product_name: str,
    product_sku: Optional[str],
    competitor_products: list[dict],
    top_n: int = 5,
) -> list[MatchCandidate]:
    """
    Return top N match candidates for display in the UI (for manual review).
    Combines SKU and fuzzy results, deduplicates, sorts by confidence.
    """
    seen_ids: set[int] = set()
    results: list[MatchCandidate] = []

    # SKU match first
    if product_sku:
        sku_match = match_by_sku(product_id, product_sku, product_name, competitor_products)
        if sku_match:
            results.append(sku_match)
            seen_ids.add(sku_match.competitor_product_id)

    # Fuzzy matches
    fuzzy = match_by_name(product_id, product_name, competitor_products, top_n=top_n)
    for m in fuzzy:
        if m.competitor_product_id not in seen_ids:
            results.append(m)
            seen_ids.add(m.competitor_product_id)

    # Sort by confidence descending
    results.sort(key=lambda m: m.confidence, reverse=True)
    return results[:top_n]
