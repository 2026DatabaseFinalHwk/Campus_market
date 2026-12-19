"""独立运行 python tests/verify_performance.py。仅在本次新建的空库比较 013 与 014。

生成 1 万条商品、2000 条统计用成交记录，比较迁移前后相同查询的结果和实际执行计划。
该批量数据只模拟查询负载，未做资金划转，不可用作演示或钱包核账。
"""
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.__main__ import settings
from backend.db import connect
from backend.demo import _migrate
from backend.trade.admin import STATISTICS_SQL


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def query(cur, sql, args=()):
    cur.execute(sql, args)
    return cur.fetchall()


def explain(cur, label, sql, args):
    print(f"\n[{label}]")
    for row in query(cur, "EXPLAIN ANALYZE " + sql, args):
        print(next(iter(row.values())))


def load(cur, name):
    for i in range(1, 9):
        _migrate(cur, name, i)
    cur.execute("""
        INSERT INTO users(username,password_hash,nickname)
        VALUES ('bench_seller','disabled','测试卖家'),('bench_buyer','disabled','测试买家')
    """)
    # 生成有序、可复现的时间和金额，覆盖 LF 与 CRLF、五个校区和不同分类。
    cur.execute("""
        INSERT INTO products (product_id,seller_id,category_id,title,description,price,status,created_at)
        WITH digits(n) AS (
            SELECT 0 UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
            UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8 UNION ALL SELECT 9
        ), serial AS (
            SELECT 1+a.n+10*b.n+100*c.n+1000*d.n AS i
            FROM digits a CROSS JOIN digits b CROSS JOIN digits c CROSS JOIN digits d
        )
        SELECT i,1,MOD(i DIV 5,5)+1,CONCAT('样例 ',i),
               CONCAT('正文提及东校园不代表面交地点',IF(MOD(i,2),CHAR(10,10),CHAR(13,10,13,10)),
                      '交易校区：',ELT(MOD(i,5)+1,'南校园','北校园','东校园','珠海校区','深圳校区')),
               MOD(i,10001)/100,IF(i<=2000,'sold','on_sale'),
               TIMESTAMPADD(SECOND,i,'2026-01-01 00:00:00') FROM serial
    """)
    fixture = """
        INSERT INTO orders(product_id,buyer_id,deal_price,product_title,status,created_at,completed_at)
        SELECT product_id,2,price,title,'completed',created_at,
               TIMESTAMPADD(DAY,MOD(product_id,30), '2026-01-01 12:00:00')
          FROM products WHERE product_id BETWEEN %s AND %s
    """
    cur.execute(fixture, (1, 200))  # 009 之前没有快照，统计使用当前分类和校区。
    for i in range(9, 14):
        _migrate(cur, name, i)
    cur.execute(fixture, (201, 2000))


def benchmark(cur, name):
    load(cur, name)
    listing = """SELECT p.product_id FROM products p JOIN users u ON u.user_id=p.seller_id
                  WHERE p.status='on_sale' AND p.moderation_reason IS NULL AND u.is_suspended=0 AND {}
                  ORDER BY p.created_at DESC,p.product_id DESC LIMIT 24"""
    old = listing.format("(p.description LIKE %s OR p.description LIKE %s)")
    suffix = ("%\n\n交易校区：东校园", "%\r\n\r\n交易校区：东校园")
    new = listing.format("p.campus=%s")
    campus = ("东校园",)
    before = query(cur, old, suffix)
    explain(cur, "013 描述末尾校区筛选", old, suffix)
    # 先保存原始逐行统计，验证迁移、重复执行、快照回退和三维总数。
    window = ("2026-01-01 00:00:00", "2026-01-31 23:59:59")
    original = """
        SELECT DATE(o.completed_at) AS d,o.deal_price,o.campus_snapshot,o.category_snapshot,
               p.description,c.category_name
          FROM orders o JOIN products p ON o.product_id=p.product_id
               JOIN categories c ON p.category_id=c.category_id
         WHERE o.status='completed' AND o.completed_at BETWEEN %s AND %s
    """
    records = query(cur, original, window)
    expected = defaultdict(lambda: [0, Decimal("0.00")])
    for row in records:
        group = {"daily": str(row["d"]),
                 "categories": row["category_snapshot"] or row["category_name"],
                 "campuses": row["campus_snapshot"] or row["description"].rsplit("交易校区：", 1)[-1]}
        for key in group.items():
            expected[key][0] += 1
            expected[key][1] += row["deal_price"]
    day = ("2026-01-01 00:00:00", "2026-01-01 23:59:59")
    day_total = """SELECT COUNT(*) AS n,SUM(deal_price) AS total FROM orders
                    WHERE status='completed' AND completed_at BETWEEN %s AND %s"""
    previous_day = query(cur, day_total, day)
    explain(cur, "013 单日已完成订单", day_total, day)
    _migrate(cur, name, 14)
    _migrate(cur, name, 14)
    cur.execute("ANALYZE TABLE products,orders")
    cur.fetchall()
    check(before == query(cur, new, campus) and len(before) == 24, "校区分页结果不同")
    check(previous_day == query(cur, day_total, day), "单日统计不同")
    check(query(cur, """SELECT COUNT(*) AS n FROM products
                         WHERE campus IS NOT NULL AND description='正文提及东校园不代表面交地点'""")[0]["n"]
          == 10000, "旧商品正文或校区转换不完整")
    explain(cur, "014 独立校区列与联合索引", new, campus)
    explain(cur, "014 单日已完成订单", day_total, day)
    # 已有快照的订单不得因当前商品信息变化而挪到另一个分组。
    cur.execute("UPDATE products SET campus='南校园',category_id=1 WHERE product_id BETWEEN 201 AND 210")
    rows = query(cur, STATISTICS_SQL, window)
    actual = {(r["dimension"],r["label"]): [int(r["completed_orders"]),r["turnover"]] for r in rows}
    check(len(records) == 2000 and expected == actual, "SQL 和逐笔汇总结果不同")
    check(sum(r["legacy_orders"] for r in rows) == 200, "历史订单口径不一致")
    explain(cur, "014 三维汇总", STATISTICS_SQL, window)
    print(f"PASS · 10000 件商品迁移和筛选一致。{len(records)} 笔成交压缩至 {len(rows)} 行，"
          "逐日、分类、校区的笔数及金额一致。耗时以本机本次执行为准。")


def run(config):
    name = "cm_api_test_" + uuid4().hex
    with connect(config, select_database=False) as db, db.cursor() as cur:
        cur.execute(f"CREATE DATABASE {name} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
        try:
            cur.execute(f"USE {name}")
            benchmark(cur, name)
        finally:
            cur.execute(f"DROP DATABASE {name}")


if __name__ == "__main__":
    run(settings())
