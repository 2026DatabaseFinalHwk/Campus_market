"""仅在新建的演示库或随机命名的临时测试库中导入项目脚本。"""

import re
from pathlib import Path

from werkzeug.security import generate_password_hash

from .demo_photos import photo_url

DEMO = "campus_market_demo"
LATEST = 17
SCRIPTS = Path(__file__).resolve().parents[1] / "database"


def exists(cur, name):
    cur.execute("SELECT SCHEMA_NAME FROM information_schema.schemata WHERE SCHEMA_NAME=%s", (name,))
    return cur.fetchone() is not None


def _statements(text):
    """脚本每条语句在行尾结束。存储过程体在 DELIMITER $$ 和 DELIMITER ; 之间。"""
    end = ";"
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        if stripped.upper().startswith("DELIMITER "):
            if lines:
                raise ValueError("发现没有结束的 SQL 语句")
            end = stripped.split()[1]
            continue
        lines.append(line.rstrip())
        if stripped.endswith(end):
            yield "\n".join(lines)[:-len(end)]
            lines.clear()
    if lines:
        raise ValueError("脚本末尾存在没有结束的 SQL 语句")


def install(cur, name):
    # 只允许写全新专用库。创建语句特意不用 IF NOT EXISTS，以免并发运行时覆盖其它库。
    if name != DEMO and not re.fullmatch(r"cm_api_test_[a-f0-9]{32}", name):
        raise ValueError("不能在原项目库运行这个初始化工具")
    cur.execute(f"CREATE DATABASE {name} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    cur.execute(f"USE {name}")
    for number in range(1, LATEST + 1):
        _migrate(cur, name, number)
    # 仅为刚创建的课堂演示库和临时测试库加速，启动已有库时不自动执行 DDL。
    for statement in _statements((SCRIPTS / "optional_feed_indexes.sql").read_text(encoding="utf-8-sig")):
        cur.execute(statement)
        while cur.nextset():
            pass


def _migrate(cur, name, number):
    if name != DEMO and not re.fullmatch(r"cm_api_test_[a-f0-9]{32}", name):
        raise ValueError("禁止自动修改项目库")
    path = next(SCRIPTS.glob(f"{number:03}_*.sql"))
    # 005、007 等脚本也会检查 DATABASE()，同步指向目标库。
    text = path.read_text(encoding="utf-8-sig").replace("campus_market", name)
    for statement in _statements(text):
        if statement.lstrip().upper().startswith("CREATE DATABASE"):
            continue
        cur.execute(statement)
        while cur.nextset():
            pass


def schema_stage(cur):
    """复用命令行自检脚本中的只读查询，始终在当前库检查。"""
    text = (SCRIPTS / "check_marketplace.sql").read_text(encoding="utf-8-sig")
    query, = (s for s in _statements(text) if s.lstrip().upper().startswith("WITH "))
    cur.execute(query)
    return cur.fetchone()["stage"]


def upgrade_demo(cur):
    """只升级结构已识别的演示库，逐步检查，不重复导入旧数据。"""
    cur.execute("SELECT DATABASE() AS name")
    if cur.fetchone()["name"] != DEMO:
        raise ValueError("自动升级仅适用于演示库")
    cur.execute("SELECT GET_LOCK('campus_market_demo.upgrade', 10) AS acquired")
    if cur.fetchone()["acquired"] != 1:
        raise RuntimeError("另一个窗口正在升级演示库，请稍后重试")
    try:
        stage = schema_stage(cur)
        for number in range(8, LATEST + 1):
            if stage == f"NEED_{number:03}":
                _migrate(cur, DEMO, number)
                stage = schema_stage(cur)
                print(f"演示库升级 {number:03} 完成，当前检测结果 {stage}")
        if stage != "READY":
            raise ValueError(f"演示库检查结果 {stage}，请核对结构。未重建数据库。")
    finally:
        cur.execute("SELECT RELEASE_LOCK('campus_market_demo.upgrade')")


def seed(db, member_password, admin_password):
    """给首次启动的专用演示库准备 3 个虚构账号和 2 件商品。"""
    accounts = [
        ("demo_admin", "演示管理员", "admin", admin_password),
        ("demo_buyer", "演示买家", "user", member_password),
        ("demo_seller", "演示卖家", "user", member_password),
    ]
    items = [
        ("教材书籍", "数据库教材", "九成新，附课堂笔记。\n\n交易校区：东校园", "30.00", "附笔记", "book"),
        ("生活用品", "充电台灯", "三档调光，附充电线。\n\n交易校区：南校园", "20.00", "可调光", "lamp"),
    ]
    users = {}
    db.begin()
    try:
        with db.cursor() as cur:
            cur.execute("SELECT DATABASE() AS db_name")
            if cur.fetchone()["db_name"] != DEMO:
                raise ValueError("演示账号只能在专门的演示库中创建")
            for username, nickname, role, password in accounts:
                cur.execute("""
                    INSERT INTO users (username,nickname,role,password_hash,is_verified,
                                       school_email,verification_method,verified_at)
                    VALUES (%s,%s,%s,%s,1,%s,'email',NOW())
                """, (username, nickname, role, generate_password_hash(password),
                      username + "@campus.example"))
                users[username] = cur.lastrowid
            for category, title, description, price, tag, art in items:
                cur.execute("SELECT category_id FROM categories WHERE category_name=%s", (category,))
                category_id = cur.fetchone()["category_id"]
                cur.execute("""
                    INSERT INTO products (seller_id,category_id,title,description,price,listing_tag)
                    VALUES (%s,%s,%s,%s,%s,%s)
                """, (users["demo_seller"], category_id, title, description, price, tag))
                cur.execute("INSERT INTO product_images (product_id,image_url) VALUES (%s,%s)",
                            (cur.lastrowid, photo_url(art, title)))
        db.commit()
    except Exception:
        db.rollback()
        raise
    # 该过程自己开启和提交事务，不能放进上面的批量插入事务。
    with db.cursor() as cur:
        cur.execute("CALL sp_admin_top_up(%s,%s,100.00,'classroom-initial-credit','课堂演示')",
                    (users["demo_admin"], users["demo_buyer"]))
        while cur.nextset():
            pass
    return users
