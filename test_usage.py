import json
import unittest
from datetime import date, timedelta
from pathlib import Path

from usage import clean, compare_weeks, dashboard, totals

DATASET = Path(__file__).with_name("service-usage.json")
START, END = date(2026, 10, 1), date(2026, 10, 14)


def weeks(prior_errors, recent_errors, requests=1000):
    return [
        {"date": (START + timedelta(days=index)).isoformat(), "region": "test-region",
         "requests": requests, "errors": errors}
        for index, errors in enumerate(prior_errors + recent_errors)
        if errors is not None
    ]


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
        challenge = view["alerts"][0]["comparison"]["challenge"]
        self.assertEqual(challenge["removed_recent_date"], "2026-10-30")
        self.assertEqual(challenge["removed_prior_date"], "2026-10-23")
        rerun = challenge["without_worst_day"]
        self.assertTrue(rerun["worsening"])
        self.assertEqual(rerun["paired_days"], 6)
        self.assertAlmostEqual(rerun["prior_rate"], 0.76602, places=5)
        self.assertAlmostEqual(rerun["recent_rate"], 2.50399, places=5)
        payments = next(item for item in view["services"] if item["service"] == "payments-api")
        self.assertEqual(payments["comparison"]["paired_days"], 6)
        filtered = dashboard(rows, meta, date(2026, 10, 19), date(2026, 10, 19), "web-gateway")
        self.assertFalse(filtered["daily"][0]["observed"])
        self.assertIsNone(filtered["totals"]["error_rate"])
        self.assertEqual(filtered["daily"][0]["gaps"], 1)

    def test_single_spike_alert_falls_below_threshold_after_challenge(self):
        rows = weeks([1] * 7, [1, 1, 81, 1, 1, 1, 1])
        comparison = compare_weeks(rows, START, END)
        self.assertTrue(comparison["worsening"])
        challenge = comparison["challenge"]
        self.assertEqual(challenge["removed_recent_date"], "2026-10-10")
        self.assertEqual(challenge["removed_prior_date"], "2026-10-03")
        self.assertEqual(challenge["matched_days"][2]["recent"]["errors"], 81)
        self.assertFalse(challenge["without_worst_day"]["worsening"])
        self.assertEqual(challenge["without_worst_day"]["delta_pp"], 0)

    def test_missing_days_can_make_the_challenge_inconclusive(self):
        rows = weeks([None, None, 1, 1, 1, 1, 1], [900, 900, 15, 13, 13, 13, 13])
        comparison = compare_weeks(rows, START, END)
        challenge = comparison["challenge"]
        self.assertEqual(comparison["paired_days"], 5)
        self.assertEqual(challenge["removed_recent_date"], "2026-10-10")
        self.assertIsNone(challenge["without_worst_day"])

    def test_tiny_sample_with_large_percentage_jump_does_not_alert(self):
        comparison = compare_weeks(weeks([0] * 7, [0, 0, 1, 0, 0, 0, 0], requests=1), START, END)
        self.assertGreater(comparison["delta_pp"], 0.5)
        self.assertEqual(comparison["excess_errors"], 1)
        self.assertFalse(comparison["worsening"])


if __name__ == "__main__":
    unittest.main()
