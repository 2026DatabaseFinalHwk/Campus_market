"""个人中心待办：用内存表执行查询，核对权限范围、计数、优先级和旧订单。"""
from contextlib import closing
from datetime import datetime
import sqlite3
from unittest import TestCase
from unittest.mock import patch

from backend import inbox
from backend.app import create_app


class Cursor(sqlite3.Cursor):
    def execute(self, query, args=()):
        return super().execute(query.replace("%s", "?"), args)

    def fetchone(self):
        row = super().fetchone()
        if row is None:
            return None
        data = dict(row)
        if data.get("expires_at"):
            data["expires_at"] = datetime.fromisoformat(data["expires_at"])
        return data


class ProfileWorklist(TestCase):
    def setUp(self):
        self.client = create_app({"TESTING": True}).test_client()
        db = self.db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.create_function("NOW", 0, lambda: "2026-12-27 15:00:00")
        db.executescript("""
            CREATE TABLE products(product_id, seller_id);
            CREATE TABLE orders(order_id, product_id, buyer_id, status, product_title, expires_at, delivered_at);
            CREATE TABLE payments(order_id, status);
            CREATE TABLE order_disputes(order_id, status);
            CREATE TABLE product_reports(status);
            INSERT INTO products VALUES (1,2), (2,1), (3,3), (4,4), (5,5), (6,6), (7,7);
            INSERT INTO orders VALUES
                (1,1,1,'pending','买入','2026-12-27 20:00:00','2026-12-27 10:00:00'),
                (2,2,2,'pending','卖出','2026-12-27 16:00:00',NULL),
                (3,3,1,'pending','有争议','2026-12-27 15:05:00',NULL),
                (4,4,1,'pending','已到期','2026-12-27 15:00:00',NULL),
                (5,5,1,'completed','已结束',NULL,NULL),
                (6,6,1,'pending','旧订单',NULL,NULL),
                (7,7,2,'pending','别人的订单','2026-12-27 15:01:00',NULL);
            INSERT INTO payments VALUES (1,'held'),(2,'held'),(3,'held'),(4,'held'),(5,'settled'),(7,'held');
            INSERT INTO order_disputes VALUES (3,'resolved'),(3,'open'),(2,'resolved');
            INSERT INTO product_reports VALUES ('open'),('resolved'),('open');
        """)
        db_patch = patch.object(inbox, "get_db")
        connection = db_patch.start().return_value
        self.addCleanup(db_patch.stop)
        connection.cursor.side_effect = lambda: closing(db.cursor(Cursor))

    def read(self, uid, role="user"):
        with patch.object(inbox, "require_user", return_value={"user_id": uid, "role": role}):
            response = self.client.get("/api/me/worklist?role=admin&user_id=2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.get_json()

    def test_nearest_active_for_current_account_only(self):
        data = self.read(1)
        self.assertEqual(data, {"user_id": 1, "buying": 4, "selling": 1, "order": {
            "order_id": 2, "side": "seller", "product_title": "卖出", "delivered": False,
            "phase": "active", "expires_at": "2026-12-27T16:00:00+08:00",
        }})
        self.db.execute("UPDATE orders SET status='cancelled' WHERE order_id=2")
        row = self.read(1)["order"]
        self.assertEqual((row["order_id"], row["delivered"]), (1, True))

    def test_disputed_expired_and_legacy_have_no_countdown(self):
        for uid, phase in ((3, "dispute"), (4, "expired"), (6, "history")):
            with self.subTest(phase=phase):
                item = self.read(uid)["order"]
                self.assertEqual((item["phase"], item["expires_at"]), (phase, None))

    def test_empty_and_anonymous(self):
        self.assertEqual(self.read(5), {"user_id": 5, "buying": 0, "selling": 0, "order": None})
        self.assertEqual(self.client.get("/api/me/worklist").status_code, 401)

    def test_admin_gets_only_open_case_totals(self):
        self.assertEqual(self.read(1, "admin"), {"user_id": 1, "disputes": 1, "reports": 2})
