from __future__ import annotations

import argparse
import csv
import os
import re
import statistics
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse

import json
from urllib import request, parse


DEFAULT_FEES_RATE = 0.13
DEFAULT_SHIPPING_COST = 6.0


@dataclass
class SoldItem:
    title: str
    sold_price: float
    shipping_price: float = 0.0
    source: str = "unknown"

    @property
    def total_price(self) -> float:
        return self.sold_price + self.shipping_price


@dataclass
class AnalysisResult:
    search_terms: str
    average_sold_price: float
    median_sold_price: float
    sell_through_rate: float
    volatility: float
    expected_profit: float
    score: float
    recommendation: str
    sold_count: int
    active_count: int


def extract_keywords_from_link(link_or_text: str) -> str:
    """Extract probable product terms from a URL or free text."""
    parsed = urlparse(link_or_text)
    if parsed.scheme and parsed.netloc:
        candidate = unquote(parsed.path).replace("-", " ").replace("_", " ")
    else:
        candidate = link_or_text

    candidate = re.sub(r"\b(item|listing|product|dp|p|shop)\b", " ", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"[^a-zA-Z0-9 ]+", " ", candidate)
    tokens = [t for t in candidate.split() if len(t) > 1 and not t.isdigit()]

    # keep first 8 non-noise tokens for a compact marketplace query
    stopwords = {"www", "com", "https", "http", "ebay", "depop", "vinted", "listing", "item"}
    filtered = [t for t in tokens if t.lower() not in stopwords]
    return " ".join(filtered[:8]).strip()


def fetch_sold_listings_apify(keyword: str, max_results: int, token: Optional[str] = None) -> List[SoldItem]:
    """Fetch sold listings from Apify eBay sold listings actor.

    Expected env var: APIFY_TOKEN
    """
    token = token or os.getenv("APIFY_TOKEN")
    if not token:
        return []

    actor_id = "caffein.dev~ebay-sold-listings"
    run_url = f"https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items"
    payload = {
        "query": keyword,
        "maxItems": max_results,
    }

    url_with_token = f"{run_url}?{parse.urlencode({'token': token})}"
    req = request.Request(
        url_with_token,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    items: List[SoldItem] = []
    for row in data:
        price = _safe_float(row.get("price") or row.get("soldPrice") or row.get("priceValue"))
        shipping = _safe_float(row.get("shipping") or row.get("shippingPrice"))
        if price is None:
            continue
        items.append(
            SoldItem(
                title=str(row.get("title", "Unknown")),
                sold_price=price,
                shipping_price=shipping or 0.0,
                source="apify",
            )
        )
    return items


def load_sold_items_csv(path: str) -> List[SoldItem]:
    """Optional fallback source for offline analysis (CSV import)."""
    items: List[SoldItem] = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            sold = _safe_float(row.get("sold_price"))
            if sold is None:
                continue
            shipping = _safe_float(row.get("shipping_price")) or 0.0
            items.append(
                SoldItem(
                    title=row.get("title", "Imported Item"),
                    sold_price=sold,
                    shipping_price=shipping,
                    source="csv",
                )
            )
    return items


def calculate_market_stats(sold_items: List[SoldItem], active_count: int = 0) -> Dict[str, float]:
    if not sold_items:
        return {
            "average_sold_price": 0.0,
            "median_sold_price": 0.0,
            "sell_through_rate": 0.0,
            "volatility": 1.0,
        }

    totals = [item.total_price for item in sold_items]
    avg_price = statistics.fmean(totals)
    median_price = statistics.median(totals)
    std_dev = statistics.pstdev(totals) if len(totals) > 1 else 0.0

    total_market = len(sold_items) + max(active_count, 0)
    sell_through = len(sold_items) / total_market if total_market else 0.0
    volatility = (std_dev / median_price) if median_price else 1.0

    return {
        "average_sold_price": avg_price,
        "median_sold_price": median_price,
        "sell_through_rate": sell_through,
        "volatility": volatility,
    }


def score_resell_opportunity(
    median_price: float,
    purchase_price: float,
    sell_through_rate: float,
    volatility: float,
    fee_rate: float = DEFAULT_FEES_RATE,
    shipping_cost: float = DEFAULT_SHIPPING_COST,
) -> Dict[str, float | str]:
    gross = median_price
    fees = gross * fee_rate
    net_profit = gross - fees - shipping_cost - purchase_price

    margin = (net_profit / purchase_price) if purchase_price > 0 else 0.0

    score = 0.0

    # Profit contribution (0-4)
    if net_profit > 25:
        score += 4
    elif net_profit > 10:
        score += 3
    elif net_profit > 0:
        score += 1.5

    # Velocity/sell-through contribution (0-3)
    if sell_through_rate > 0.5:
        score += 3
    elif sell_through_rate > 0.3:
        score += 2
    elif sell_through_rate > 0.15:
        score += 1

    # Stability contribution (0-3)
    if volatility < 0.2:
        score += 3
    elif volatility < 0.35:
        score += 2
    elif volatility < 0.5:
        score += 1

    # Bonus for strong margin
    if margin > 0.4:
        score = min(10.0, score + 0.5)

    recommendation = "AVOID"
    if score >= 7:
        recommendation = "BUY"
    elif score >= 4:
        recommendation = "MAYBE"

    return {
        "expected_profit": net_profit,
        "score": round(min(score, 10.0), 1),
        "recommendation": recommendation,
    }


def analyze(
    link_or_query: str,
    purchase_price: float,
    max_results: int,
    csv_path: Optional[str] = None,
    active_count: int = 0,
) -> AnalysisResult:
    keywords = extract_keywords_from_link(link_or_query)
    sold_items = fetch_sold_listings_apify(keywords, max_results=max_results)
    if not sold_items and csv_path:
        sold_items = load_sold_items_csv(csv_path)

    stats = calculate_market_stats(sold_items, active_count=active_count)
    score_data = score_resell_opportunity(
        median_price=stats["median_sold_price"],
        purchase_price=purchase_price,
        sell_through_rate=stats["sell_through_rate"],
        volatility=stats["volatility"],
    )

    return AnalysisResult(
        search_terms=keywords or link_or_query,
        average_sold_price=stats["average_sold_price"],
        median_sold_price=stats["median_sold_price"],
        sell_through_rate=stats["sell_through_rate"],
        volatility=stats["volatility"],
        expected_profit=float(score_data["expected_profit"]),
        score=float(score_data["score"]),
        recommendation=str(score_data["recommendation"]),
        sold_count=len(sold_items),
        active_count=active_count,
    )


def format_report(result: AnalysisResult) -> str:
    return (
        "RESALE ANALYSIS\n"
        "---------------\n"
        f"Search Terms: {result.search_terms}\n"
        f"Average Sold Price: €{result.average_sold_price:.2f}\n"
        f"Median Sold Price: €{result.median_sold_price:.2f}\n"
        f"Sell Through Rate: {result.sell_through_rate * 100:.1f}%\n"
        f"Expected Profit: €{result.expected_profit:.2f}\n"
        f"Resell Score: {result.score:.1f}/10\n"
        f"Recommendation: {result.recommendation}\n"
        f"Sold Listings Used: {result.sold_count} (Active Count Input: {result.active_count})"
    )


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (float, int)):
        return float(value)
    cleaned = re.sub(r"[^0-9.,-]", "", str(value)).replace(",", "")
    if cleaned in {"", "-", "."}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analyze resale opportunities from sold listing data.")
    parser.add_argument("query", help="Product URL or search text")
    parser.add_argument("purchase_price", type=float, help="Your purchase price")
    parser.add_argument("--max-results", type=int, default=30, help="Max sold listings to fetch from API")
    parser.add_argument("--active-count", type=int, default=0, help="Optional active listing count estimate")
    parser.add_argument("--csv-fallback", help="CSV file with sold listing columns: title,sold_price,shipping_price")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = analyze(
        link_or_query=args.query,
        purchase_price=args.purchase_price,
        max_results=args.max_results,
        csv_path=args.csv_fallback,
        active_count=args.active_count,
    )
    print(format_report(result))


if __name__ == "__main__":
    main()
