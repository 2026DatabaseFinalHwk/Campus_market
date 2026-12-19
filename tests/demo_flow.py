"""独立测试扩充批次。运行 python tests/demo_flow.py，只使用随机新建且随后删除的测试库。"""
from pathlib import Path
import secrets
import sys
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import demo, demo_catalog as catalog
from backend.__main__ import settings
from backend.db import connect


def _one(cur, sql, args=None):
    cur.execute(sql, args)
    return cur.fetchone()


def _state(cur):
    return _one(cur, """
        SELECT (SELECT COUNT(*) FROM users) AS users,
               (SELECT COUNT(*) FROM products WHERE status='on_sale') AS visible,
               (SELECT COUNT(*) FROM payments) AS payments,
               (SELECT COUNT(*) FROM wallet_transactions) AS movements,
               (SELECT COUNT(*) FROM reviews) AS reviews,
               (SELECT COUNT(*) FROM orders WHERE status='cancelled') AS cancelled,
               (SELECT COUNT(*) FROM orders WHERE status='completed') AS completed,
               (SELECT COUNT(DISTINCT DATE(completed_at)) FROM orders) AS days,
               (SELECT SUM(deal_price) FROM orders WHERE status='completed') AS turnover
    """)


def _exercise(db, cur):
    demo.seed(db, secrets.token_urlsafe(24), secrets.token_urlsafe(24))
    catalog.enrich(db)
    catalog.ensure_practice(db)
    # 封面随仓库离线提供。示例只在确定身份的演示批次中自动配图。
    covers = Path(__file__).resolve().parents[1] / "frontend" / "market" / "photos"
    listing = (covers / "SOURCES.md").read_text(encoding="utf-8")
    from backend.demo_photos import _COVERS
    for filename in _COVERS.values():
        assert filename in listing
        with (covers / filename).open("rb") as picture:
            assert picture.read(3) == b"\xff\xd8\xff"
    # 模拟升级：旧演示库中保留一张原图、一张换过的封面、一份用户改动和一笔已完成交易。
    cur.execute("""UPDATE product_images i JOIN products p USING(product_id)
                      SET i.image_url='/market/assets/lamp.svg' WHERE p.title='床头夹式阅读灯'""")
    cur.execute("""UPDATE product_images i JOIN products p USING(product_id)
                      SET i.image_url='/uploads/kept.jpg' WHERE p.title='英语四级历年真题'""")
    cur.execute("UPDATE products SET price=16.01,description='我的二手书' WHERE title='数据库系统原理课本'")
    buyer = _one(cur, "SELECT user_id FROM users WHERE username='demo_buyer'")["user_id"]
    pid = _one(cur, "SELECT product_id FROM products WHERE title='数据库教材'")["product_id"]
    oid = catalog._call(cur, "CALL sp_purchase_product(%s,%s,30.00,'before-upgrade')", (buyer, pid))["order_id"]
    catalog._call(cur, "CALL sp_complete_order(%s,%s)", (buyer, oid))
    before = _one(cur, "SELECT * FROM orders WHERE order_id=%s", (oid,))
    wallets = """
        SELECT user_id,available_balance,frozen_balance FROM wallets JOIN users USING(user_id)
        WHERE username IN ('demo_buyer','demo_seller','demo_admin') ORDER BY user_id
    """
    cur.execute(wallets)
    original_wallets = cur.fetchall()
    # 模拟存储过程提交后连接中断，确认未完成批次再次运行仍只成交一次。
    original = catalog._call

    def interrupted(cursor, sql, args):
        result = original(cursor, sql, args)
        if "sp_complete_order" in sql:
            raise InterruptedError("模拟成交完成、写评价前中断")
        return result

    with patch.object(catalog, "_call", interrupted):
        try:
            catalog.populate(db)
        except InterruptedError:
            pass
        else:
            raise AssertionError("没有模拟中断")
    assert _one(cur, "SELECT ABS(TIMESTAMPDIFF(SECOND,NOW(),SYSDATE()))<5 AS ok")["ok"]
    catalog.populate(db)
    current = _state(cur)
    assert current["visible"] == 106 and current["completed"] == 121 and current["days"] == 28, current
    assert current["payments"] == 136 and current["cancelled"] == 15 and current["reviews"] == 81, current
    assert _one(cur, """SELECT COUNT(DISTINCT image_url) AS n FROM products JOIN product_images USING(product_id)
                        WHERE status='on_sale' AND image_url LIKE '/market/photos/%%'""")["n"] == 105
    assert not any(catalog.populate(db).values())
    assert current == _state(cur)
    assert before == _one(cur, "SELECT * FROM orders WHERE order_id=%s", (oid,))
    cur.execute(wallets)
    assert cur.fetchall() == original_wallets
    assert _one(cur, "SELECT price=16.01 AS ok FROM products WHERE description='我的二手书'")["ok"]
    assert _one(cur, "SELECT COUNT(*) AS n FROM product_images WHERE image_url='/uploads/kept.jpg'")["n"] == 1
    assert _one(cur, """SELECT i.image_url FROM product_images i JOIN products p USING(product_id)
                       WHERE p.title='床头夹式阅读灯'""")["image_url"] == catalog._photo("lamp", "床头夹式阅读灯")
    # 其余 104 件在售商品都已补齐字段。用户自行编辑的两件保留原样。
    assert _one(cur, """SELECT COUNT(*) AS n FROM products WHERE status='on_sale'
                      AND item_condition IS NOT NULL AND original_price IS NOT NULL
                      AND campus IS NOT NULL AND meetup_location IS NOT NULL""")["n"] == 104
    # 保证每笔成交、取消的付款时间和状态正确，且没有通过 UPDATE 绕过资金流水。
    assert not _one(cur, """
        SELECT o.order_id FROM orders o JOIN payments p USING(order_id) JOIN products x USING(product_id)
         WHERE o.deal_price<>p.amount OR p.created_at<>o.created_at OR o.created_at<x.created_at
            OR (o.status='completed' AND (p.status<>'settled' OR p.settled_at<>o.completed_at))
            OR (o.status='cancelled' AND (p.status<>'refunded' OR p.refunded_at<>o.cancelled_at))
         LIMIT 1
    """)
    assert not _one(cur, """
        SELECT w.user_id FROM wallets w LEFT JOIN wallet_transactions t USING(user_id)
        GROUP BY w.user_id,w.available_balance,w.frozen_balance
        HAVING w.frozen_balance<>0 OR w.frozen_balance<>COALESCE(SUM(t.frozen_delta),0)
            OR w.available_balance<>COALESCE(SUM(t.available_delta),0) LIMIT 1
    """)
    assert not _one(cur, """
        SELECT transaction_id FROM (
            SELECT t.*,SUM(available_delta) OVER series AS available,
                   SUM(frozen_delta) OVER series AS frozen
              FROM wallet_transactions t
              WINDOW series AS (PARTITION BY user_id ORDER BY created_at,transaction_id)
        ) ledger WHERE available<>available_after OR frozen<>frozen_after LIMIT 1
    """)
    print("PASS · 旧商品与账务保留、导入中断续跑、跨日成交、取消、评价和全量流水核账")


def verify(config):
    name = "cm_api_test_" + uuid4().hex
    with connect(config, select_database=False) as db, db.cursor() as cur:
        demo.install(cur, name)
        try:
            # 正常入口必须拒绝非演示库。仅在测试进程内把演示库常量指向这个刚创建的库。
            try:
                catalog.populate(db)
            except ValueError:
                pass
            else:
                raise AssertionError("非演示库未被拒绝")
            with patch.object(demo, "DEMO", name), patch.object(catalog, "DEMO", name):
                _exercise(db, cur)
        finally:
            cur.execute(f"DROP DATABASE {name}")


if __name__ == "__main__":
    verify(settings())
