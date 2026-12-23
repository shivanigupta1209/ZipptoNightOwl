import hashlib
import unittest
from pathlib import Path

import pandas as pd

import analyze


class CleaningTests(unittest.TestCase):
    def test_city_and_timezone_boundaries(self):
        self.assertEqual(analyze.canonical_city(" BLR "), "Bengaluru")
        rows = pd.DataFrame({
            "created_at": ["2026-09-27T18:30:00Z", "2026-09-28 04:00:00"],
            "source_system": ["legacy_pos", "app"],
        })
        times = analyze.ist_timestamps(rows)
        self.assertEqual(str(times.iloc[0]), "2026-09-28 00:00:00")
        self.assertEqual(times.dt.hour.tolist(), [0, 4])

    def test_dedup_refunds_and_test_orders(self):
        base = dict(customer_id="C1", store_id="S1", city="Bombay",
                    created_at="2026-09-28 03:59:59", source_system="app",
                    status="DELIVERED", gmv=100, discount=10, delivery_fee=15,
                    delivered_minutes=10, promised_minutes=10, is_test=False)
        raw = pd.DataFrame([
            dict(base, order_id="O1"),
            dict(base, order_id="O1", city="Mumbai"),
            dict(base, order_id="O1-R", status="REFUNDED", gmv=-25),
            dict(base, order_id="O2", is_test=True),
            dict(base, order_id="O3", status="CANCELLED"),
        ])
        orders, stats = analyze.clean_orders(
            raw, pd.Series({3: 58}), {"gross_margin_on_goods": .22,
                                      "packaging_cost_per_order": 7})
        self.assertEqual(stats["duplicate_rows"], 1)
        self.assertEqual(len(orders), 1)
        row = orders.iloc[0]
        self.assertEqual(row["refund_gmv"], 25)
        self.assertEqual(row["period"], "night")
        self.assertAlmostEqual(row["variable_margin"], -30.2)

    def test_all_enabled_store_nights_charged(self):
        stores = pd.DataFrame([
            {"store_id": "S1", "city": "Mumbai", "night_enabled": True},
            {"store_id": "S2", "city": "Mumbai", "night_enabled": False},
        ])
        nights = analyze.store_nights(stores, {"night_store_cost_per_store_per_night_inr": 2300})
        self.assertEqual(len(nights), 56)
        self.assertEqual(set(nights.store_id), {"S1"})
        self.assertEqual(nights.night_date.min(), "2026-09-28")
        self.assertEqual(nights.night_date.max(), "2026-11-22")


class DatasetTests(unittest.TestCase):
    def test_all_queries_and_source_unchanged(self):
        folder = Path(__file__).resolve().parent
        sources = [folder / name for name in (
            "orders.csv", "customers.csv", "stores.csv", "riders.csv",
            "experiment_assignment.csv", "cost_sheet.json", "cost_rider_by_hour.csv",
        )]

        def hashes():
            return [hashlib.sha256(path.read_bytes()).hexdigest() for path in sources]

        before = hashes()
        db = analyze.build_database(folder)
        try:
            results = [db.execute(query).fetchall() for query in analyze.QUERIES]
            self.assertEqual(len(results), 12)
            self.assertTrue(all(results))
            self.assertEqual(results[0], [(316981,)])
            self.assertEqual(results[9], [(3702,)])
            self.assertEqual(results[10], [(102224,)])
            self.assertEqual(results[6][0][0], "Hyderabad")
            self.assertEqual(len(results[11]), 2)
            self.assertEqual(results[11][0][2], results[11][1][2])
        finally:
            db.close()
        self.assertEqual(before, hashes())


if __name__ == "__main__":
    unittest.main()
