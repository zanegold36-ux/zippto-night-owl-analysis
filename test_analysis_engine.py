import unittest

import pandas as pd

from analysis_engine import (
    calculate_net_revenue,
    canonical_city,
    hour_band,
    parse_created_at_ist,
)


class AnalysisHelpersTest(unittest.TestCase):
    def test_city_spellings_normalize_to_canonical_values(self):
        examples = {
            "bengaluru ": "Bengaluru",
            "Bangalore": "Bengaluru",
            "BLR": "Bengaluru",
            "Bombay": "Mumbai",
            "gurgaon": "Gurugram",
            "Hyd": "Hyderabad",
        }
        for raw, expected in examples.items():
            with self.subTest(raw=raw):
                self.assertEqual(canonical_city(raw), expected)

    def test_utc_timestamp_is_converted_to_ist_and_naive_is_preserved(self):
        utc = parse_created_at_ist("2026-09-27T18:45:00Z")
        local = parse_created_at_ist("2026-09-28 00:15:00")
        self.assertEqual(utc, pd.Timestamp("2026-09-28 00:15:00"))
        self.assertEqual(local, pd.Timestamp("2026-09-28 00:15:00"))

    def test_night_boundary_is_00_inclusive_and_04_exclusive(self):
        self.assertEqual(hour_band(0), "Night")
        self.assertEqual(hour_band(3), "Night")
        self.assertEqual(hour_band(4), "Early morning")
        self.assertEqual(hour_band(23), "Late evening")

    def test_refund_reduces_goods_contribution_but_not_delivery_fee(self):
        net_revenue = calculate_net_revenue(
            pd.Series([100.0]),
            pd.Series([10.0]),
            pd.Series([20.0]),
            pd.Series([15.0]),
            0.22,
        )
        self.assertAlmostEqual(net_revenue.iloc[0], 30.4)


if __name__ == "__main__":
    unittest.main()
