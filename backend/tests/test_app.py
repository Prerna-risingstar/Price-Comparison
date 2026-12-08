import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

# Ensure backend directory is importable regardless of test runner working directory
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app
from pipeline import (
    PriceComparisonService,
    SlidingWindowRateLimiter,
    TTLCache,
    clean_price,
    clean_rating,
    clean_title,
    compute_discount,
    deduplicate_and_aggregate,
)


class DataCleaningTests(unittest.TestCase):
    def test_clean_price_handles_strings_dicts_and_invalid_values(self):
        self.assertEqual(clean_price("₹54,999.00"), 54999)
        self.assertEqual(clean_price({"value": 1299.4}), 1299)
        self.assertEqual(clean_price({"extracted_value": "2,499"}), 2499)
        self.assertIsNone(clean_price("₹25"))  # Below min_valid=50
        self.assertIsNone(clean_price("N/A"))
        self.assertIsNone(clean_price(None))
        self.assertIsNone(clean_price(True))

    def test_clean_title_normalizes_whitespace_and_entities(self):
        self.assertEqual(clean_title("  Apple &amp; Beats   AirPods  "), "Apple & Beats AirPods")
        self.assertEqual(clean_title(""), "Untitled Product")

    def test_clean_rating_clamps_invalid_ratings(self):
        self.assertEqual(clean_rating("4.67"), 4.7)
        self.assertEqual(clean_rating(9.5, default=4.1), 4.1)
        self.assertEqual(clean_rating("bad", default=4.0), 4.0)

    def test_compute_discount(self):
        self.assertEqual(compute_discount(800, 1000), (1000, "20% OFF"))
        self.assertEqual(compute_discount(1000, 900), (1000, "Best Available"))

    def test_deduplicate_and_aggregate_keeps_lowest_price_and_marks_best_deal(self):
        raw = [
            {"site": "Amazon", "title": "iPhone 15 128GB", "price": "₹65,999", "originalPrice": "₹79,900"},
            {"site": "Amazon", "title": "iPhone 15 128GB", "price": "₹62,999", "originalPrice": "₹79,900"},
            {"site": "Flipkart", "title": "iPhone 15 128GB", "price": "₹61,499", "originalPrice": "₹79,900"},
            {"site": "Amazon", "title": "Silicone Back Cover for iPhone 15", "price": "₹299"},
            {"site": "InvalidStore", "title": "Broken item", "price": "free"},
        ]
        agg = deduplicate_and_aggregate(raw, "iPhone 15")
        self.assertEqual(len(agg["results"]), 2)
        self.assertEqual(agg["best_price"], 61499)
        self.assertTrue(agg["results"][0]["isBestDeal"])
        self.assertEqual(agg["results"][0]["site"], "Flipkart")
        self.assertEqual(agg["price_stats"]["savings_potential"], 62999 - 61499)
        self.assertEqual(agg["site_summary"]["Amazon"]["min_price"], 62999)


class CacheAndRateLimiterTests(unittest.TestCase):
    def test_ttl_cache_expires_entries(self):
        cache = TTLCache(ttl_seconds=1, max_entries=2)
        cache.set("k1", {"val": 1})
        self.assertEqual(cache.get("k1"), {"val": 1})
        time.sleep(1.05)
        self.assertIsNone(cache.get("k1"))
        stats = cache.stats()
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["misses"], 1)

    def test_rate_limiter_enforces_window_limit(self):
        limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
        self.assertTrue(limiter.allow())
        self.assertTrue(limiter.allow())
        self.assertFalse(limiter.allow())
        self.assertEqual(limiter.status()["throttled_count"], 1)


class FlaskApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.csv_path = Path(self.temp_dir.name) / "price_history.csv"
        self.service = PriceComparisonService(csv_path=self.csv_path)
        self.app = create_app(service=self.service, async_history=False)
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_health_endpoint(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "OK")
        self.assertIn("Flask", data["engine"])

    def test_search_validation_and_caching(self):
        bad_res = self.client.get("/api/search?q=   ")
        self.assertEqual(bad_res.status_code, 400)

        with patch.dict("os.environ", {"SERPAPI_KEY": ""}, clear=False):
            first = self.client.get("/api/search?q=iPhone%2015")
            self.assertEqual(first.status_code, 200)
            first_data = first.get_json()
            self.assertFalse(first_data["cache_hit"])
            self.assertGreater(len(first_data["results"]), 0)
            self.assertEqual(first_data["best_price"], first_data["results"][0]["price"])

            second = self.client.get("/api/search?q=iphone%2015")
            self.assertEqual(second.status_code, 200)
            self.assertTrue(second.get_json()["cache_hit"])

    def test_analytics_returns_timeline_and_forecast(self):
        # Seed CSV via save_history without live API calls
        with patch.dict("os.environ", {"SERPAPI_KEY": ""}, clear=False):
            search_res = self.service.search_products("MacBook Air")
            self.service.save_history("MacBook Air", search_res["results"])

        res = self.client.get("/api/analytics?q=MacBook%20Air")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["data_source"], "historical_csv")
        self.assertIn("timeline", data)
        self.assertGreater(len(data["timeline"]), 0)
        self.assertIn("forecast", data)
        self.assertIn(data["forecast"]["verdict"], ("BUY NOW", "WAIT"))

    def test_export_csv_and_cache_clear(self):
        with patch.dict("os.environ", {"SERPAPI_KEY": ""}, clear=False):
            res = self.client.get("/api/export?q=Running%20Shoes&format=csv")
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/csv", res.content_type)
        body = res.data.decode("utf-8")
        self.assertIn("site,category,title,price", body)

        clear_res = self.client.post("/api/cache/clear")
        self.assertEqual(clear_res.status_code, 200)
        self.assertGreaterEqual(clear_res.get_json()["cleared_entries"], 1)


if __name__ == "__main__":
    unittest.main()
