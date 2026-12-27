"""订单留言增量读取。用独立内存表执行分页 SELECT，不连接运行中的 MySQL。"""
from contextlib import ExitStack, closing
import sqlite3
from unittest import TestCase
from unittest.mock import patch

from flask import Flask

from backend.common import ApiError
from backend.trade import messages


class MessagePolling(TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE products(product_id, seller_id);
            CREATE TABLE orders(order_id, product_id, buyer_id, status, delivered_at);
            CREATE TABLE order_messages(order_id, message_id, sender_id, content, created_at);
            INSERT INTO products VALUES (4, 2);
            INSERT INTO orders VALUES (5, 4, 1, 'pending', NULL);
            INSERT INTO order_messages VALUES (5, 9, 1, 'a', NULL), (5, 13, 2, 'b', NULL),
                (6, 18, 1, 'other', NULL), (5, 24, 1, 'c', NULL), (5, 27, 2, 'd', NULL);
        """)
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(messages, "require_user", return_value={"user_id": 1}))
        self.mark = stack.enter_context(patch.object(messages, "mark_order_read"))
        connection = stack.enter_context(patch.object(messages, "get_db")).return_value
        connection.cursor.side_effect = lambda: closing(db.cursor(Cursor))

    def read(self, params):
        with self.app.test_request_context("/?" + params):
            return messages.messages(5)

    def test_newer_window(self):
        page = self.read("after_id=9&page_size=2")
        self.assertEqual([r["message_id"] for r in page["items"]], [24, 27])
        self.assertTrue(page["has_more"])
        self.assertEqual(self.mark.call_args.args[1:], (5, 1, 27))
        page = self.read("after_id=13")
        self.assertEqual([r["content"] for r in page["items"]], ["c", "d"])
        self.assertFalse(page["has_more"])

    def test_idle_and_backfill_do_not_write(self):
        page = self.read("after_id=27")
        self.assertEqual(page["items"], [])
        self.assertEqual((page["order_status"], page["delivered_at"]), ("pending", None))
        page = self.read("before_id=24")
        self.assertEqual([r["message_id"] for r in page["items"]], [9, 13])
        self.mark.assert_not_called()

    def test_invalid_cursors(self):
        for params in ("after_id=0", "after_id=x", "after_id=9&before_id=24"):
            with self.subTest(params=params), self.assertRaises(ApiError) as exc:
                self.read(params)
            self.assertEqual(exc.exception.status, 400)


class Cursor(sqlite3.Cursor):
    def execute(self, query, args):
        return super().execute(query.replace("%s", "?"), args)
