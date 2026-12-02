import json
import unittest
from datetime import date
from pathlib import Path

from usage import clean, dashboard, totals

DATASET = Path(__file__).with_name("service-usage.json")


class UsageTests(unittest.TestCase):
    def test_fixture_retains_traffic_and_quarantines_ambiguous_rows(self):
        rows, meta = clean(json.loads(DATASET.read_text()))
        self.assertEqual(len(rows), 238)
        self.assertEqual(len(meta["services"]), 8)
        self.assertEqual(meta["quality"], {
            "invalid_rows": 0, "duplicate_rows": 1, "unknown_latency": 2, "unknown_cost": 1,
            "conflicts": [{"date": "2026-10-19", "service": "payments-api", "region": "ap-south-1"}],
            "missing": [{"date": "2026-10-19", "service": "web-gateway", "region": "ap-south-1"}],
        })
        search = next(row for row in rows if row["service"] == "search" and row["date"] == "2026-10-09")
        self.assertIsNone(search["cost_usd"])
        self.assertEqual(search["requests"], 273809)

    def test_weighted_rate_alert_and_missing_day(self):
        self.assertAlmostEqual(totals([
            {"requests": 10, "errors": 1}, {"requests": 90, "errors": 0},
        ])["error_rate"], 1.0)
        rows, meta = clean(json.loads(DATASET.read_text()))
        view = dashboard(rows, meta, date(2026, 10, 1), date(2026, 10, 30))
        self.assertEqual([alert["service"] for alert in view["alerts"]], ["search"])
        self.assertAlmostEqual(view["alerts"][0]["comparison"]["delta_pp"], 1.85457, places=5)
        payments = next(item for item in view["services"] if item["service"] == "payments-api")
        self.assertEqual(payments["comparison"]["paired_days"], 6)
        filtered = dashboard(rows, meta, date(2026, 10, 19), date(2026, 10, 19), "web-gateway")
        self.assertFalse(filtered["daily"][0]["observed"])
        self.assertIsNone(filtered["totals"]["error_rate"])
        self.assertEqual(filtered["daily"][0]["gaps"], 1)


if __name__ == "__main__":
    unittest.main()
