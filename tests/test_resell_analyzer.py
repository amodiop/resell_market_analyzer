import unittest

from resell_analyzer import (
    SoldItem,
    calculate_market_stats,
    extract_keywords_from_link,
    score_resell_opportunity,
)


class ResellAnalyzerTests(unittest.TestCase):
    def test_extract_keywords_from_link(self):
        text = extract_keywords_from_link("https://www.ebay.com/itm/Nike-Air-Jordan-1-Retro-High-OG-Size-10")
        self.assertIn("Nike", text)
        self.assertIn("Jordan", text)

    def test_market_stats(self):
        items = [
            SoldItem("a", 100, 5),
            SoldItem("b", 120, 0),
            SoldItem("c", 110, 10),
        ]
        stats = calculate_market_stats(items, active_count=3)
        self.assertAlmostEqual(stats["median_sold_price"], 120.0)
        self.assertAlmostEqual(stats["sell_through_rate"], 0.5)

    def test_score_resell_opportunity(self):
        score = score_resell_opportunity(
            median_price=120,
            purchase_price=60,
            sell_through_rate=0.6,
            volatility=0.15,
        )
        self.assertEqual(score["recommendation"], "BUY")
        self.assertGreater(score["expected_profit"], 0)


if __name__ == "__main__":
    unittest.main()
