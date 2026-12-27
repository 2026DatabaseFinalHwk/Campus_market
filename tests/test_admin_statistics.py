"""离线检查交易统计的区间边界和金额口径。真实 MySQL 聚合见 verify_performance.py。"""
from datetime import datetime
from decimal import Decimal
import unittest
from unittest.mock import patch

from flask import Flask

from backend.common import ApiError
from backend.trade import admin


class Statistics(unittest.TestCase):
    def read(self, start, end, rows=()):
        with Flask(__name__).test_request_context(f"/?start_date={start}&end_date={end}"), \
                patch.object(admin, "require_admin"), patch.object(admin, "get_db") as db:
            cursor = db.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = rows
            data = admin.statistics()
            cursor.execute.assert_called_once()
            return data, cursor.execute.call_args.args

    def test_adjacent_periods_across_leap_day(self):
        data, (sql, bounds) = self.read("2024-03-01", "2024-03-02", [
            dict(dimension="previous", completed_orders=1, turnover=Decimal("0.00")),
            dict(dimension="daily", label="2024-03-02", completed_orders=2,
                 turnover=Decimal("2.01"), legacy_orders=1),
        ])
        self.assertEqual(sql, admin.STATISTICS_WITH_PREVIOUS_SQL)
        self.assertEqual(bounds, (
            datetime(2024, 3, 1), datetime(2024, 3, 2, 23, 59, 59, 999999),
            datetime(2024, 2, 28), datetime(2024, 3, 1),
        ))
        self.assertEqual(data["previous_period"], {
            "start_date": "2024-02-28", "end_date": "2024-02-29",
            "completed_orders": 1, "turnover": "0.00", "average_order_amount": "0.00",
        })
        self.assertEqual(data["average_order_amount"], "1.01")
        self.assertEqual(data["completed_orders"], 2)
        self.assertEqual(data["legacy_orders"], 1)
        self.assertEqual(data["daily"][0]["turnover"], "0.00")

    def test_empty_and_large_amount(self):
        data, _ = self.read("2024-01-01", "2024-12-31", [
            dict(dimension="previous", completed_orders=1000000, turnover=Decimal("90071992547409.93")),
        ])
        self.assertEqual(len(data["daily"]), 366)
        self.assertIsNone(data["average_order_amount"])
        self.assertEqual(data["turnover"], "0.00")
        self.assertEqual(data["previous_period"]["turnover"], "90071992547409.93")
        self.assertEqual(data["previous_period"]["average_order_amount"], "90071992.55")

    def test_date_limits(self):
        data, (sql, _) = self.read("1000-01-01", "1000-01-01")
        self.assertEqual(sql, admin.STATISTICS_SQL)
        self.assertIsNone(data["previous_period"])
        with self.assertRaises(ApiError) as err:
            self.read("2024-01-01", "2025-01-01")
        self.assertEqual(err.exception.code, "INVALID_DATE_RANGE")
