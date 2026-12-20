"""云端课程内测的一次性初始化。只允许从服务器本地调用，不注册 HTTP 路由。"""
from getpass import getpass
from werkzeug.security import generate_password_hash

from .course_catalog import import_listings, listings
from .demo import schema_stage
from .pilot import validate_ids

NAMES = {"admin": "管理员", "seller": "测试卖家", "buyer": "测试买家"}


def new_hashes(forbidden=()):
    used = set(forbidden)
    result = {}
    for key, label in NAMES.items():
        while True:
            value = getpass(f"为 {label} demo_{key} 设置新密码（输入隐藏，12 至 128 个字符）> ")
            if value in used or not value.strip() or not 12 <= len(value) <= 128:
                print("密码长度不符或重复，请使用独立的新密码。")
                continue
            if value != getpass("再输入一次 > "):
                print("两次输入不一致，请重试。")
                continue
            used.add(value)
            result[key] = generate_password_hash(value)
            break
    return result


def preflight(cur):
    cur.execute("SELECT DATABASE() AS name")
    if cur.fetchone()["name"] != "campus_market" or schema_stage(cur) != "READY":
        raise ValueError("请确认已连接云端 campus_market 且已完成 001 到 017 的结构升级")
    cur.execute("""SELECT user_id,username FROM users
                   WHERE username IN ('demo_buyer','demo_seller','demo_admin')""")
    if cur.fetchone():
        raise ValueError("已有同名账号。不会重置密码、覆盖或授权现有账号，请先核对上次安装记录")
    cur.execute("SELECT COUNT(*) AS n FROM orders WHERE status='pending'")
    if cur.fetchone()["n"]:
        raise ValueError("存在待处理订单，暂不切换为仅限三个账号登录的内测模式")
    cur.execute("""SELECT (SELECT COUNT(*) FROM users) AS users,
                   (SELECT COUNT(*) FROM products) AS products, (SELECT COUNT(*) FROM orders) AS orders""")
    return {**cur.fetchone(), "new_items": len(listings())}


def verify_manifest(cur, batch):
    ids = validate_ids(batch["accounts"])
    pids = batch["products"]
    if len(pids) != 107 or not all(type(i) is int and i > 0 for i in pids) or len(set(pids)) != 107:
        raise ValueError("样例商品清单损坏")
    for key, uid in ids.items():
        cur.execute("""SELECT u.username,u.role,u.is_verified,w.user_id
                       FROM users u JOIN wallets w ON u.user_id=w.user_id WHERE u.user_id=%s""", (uid,))
        row = cur.fetchone()
        if (not row or row["username"] != "demo_" + key or row["is_verified"]
                or row["role"] != ("admin" if key == "admin" else "user")):
            raise ValueError("账号或钱包不符合内测记录，停止操作")
    cur.execute("""SELECT COUNT(*) AS n FROM products p
                   WHERE p.seller_id=%s AND p.product_id IN %s
                   AND EXISTS (SELECT 1 FROM product_images i WHERE i.product_id=p.product_id)""",
                (ids["seller"], tuple(pids)))
    if cur.fetchone()["n"] != len(pids):
        raise ValueError("商品归属或配图不完整，停止操作")


def provision(db, hashes, prepare=lambda batch: None):
    """账号、触发器生成的钱包、商品与图片在同一个事务中。prepare 持久化待提交的编号。"""
    if set(hashes) != set(NAMES) or len(set(hashes.values())) != 3:
        raise ValueError("缺少三个独立的账号密码哈希")
    db.begin()
    try:
        with db.cursor() as cur:
            preflight(cur)
            ids = {}
            for key, label in NAMES.items():
                cur.execute("""INSERT INTO users(username,nickname,role,password_hash)
                               VALUES (%s,%s,%s,%s)""",
                            ("demo_" + key, label, "admin" if key == "admin" else "user", hashes[key]))
                ids[key] = cur.lastrowid
            batch = {"accounts": ids, "products": import_listings(cur, ids["seller"])}
            verify_manifest(cur, batch)
            prepare(batch)
        db.commit()
        return batch
    except BaseException:
        db.rollback()
        raise
