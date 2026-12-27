"""在项目根目录运行 python -m backend --demo。"""
import argparse
from getpass import getpass
from ipaddress import IPv4Address, IPv4Network
import os
from pathlib import Path
import sys
from threading import Event, Thread

from dotenv import load_dotenv
import pymysql
from waitress import create_server

from .app import create_app
from .inbox import remind_expiring
from .trade.protection import sweep_expired
from .db import connect
from . import demo, pilot, student_mail, sysu_sso


def settings():
    load_dotenv(Path(__file__).with_name(".env"), interpolate=False)
    pilot_ids = pilot.parse_ids(os.environ["CM_COURSE_PILOT"]) if "CM_COURSE_PILOT" in os.environ else None
    user = os.getenv("CM_DB_USER") or "root"
    config = {
        "DB_USER": user,
        "DB_PORT": int(os.getenv("CM_DB_PORT") or "3306"),
        "DB_PASSWORD": os.getenv("CM_DB_PASSWORD") or getpass(f"MySQL 用户 {user} 的密码（输入不显示）> "),
        "DB_NAME": "campus_market",
    }
    if os.getenv("CM_SECRET_KEY"):
        config["SECRET_KEY"] = os.environ["CM_SECRET_KEY"]
    if pilot_ids is not None:
        config["PILOT_IDS"] = pilot_ids
        # 只从明确用于公开展示的独立配置读取，数据库与其他账号凭据不能作为默认值。
        config["PUBLIC_PILOT_PASSWORDS"] = {
            role: os.getenv("CM_PUBLIC_PILOT_" + role.upper())
            for role in ("buyer", "seller")
        }
    config.update(student_mail.settings())
    config.update(sysu_sso.settings())
    return config


def new_password(label, forbidden):
    while True:
        value = getpass(f"给{label}设置新的演示密码（8～128 位）> ")
        if 8 <= len(value) <= 128 and value.strip() and value not in forbidden:
            if getpass("再输入一次确认 > ") == value:
                return value
            print("两次输入不同，请重新设置。")
        else:
            print("请使用 8～128 位非空密码，与数据库密码及其它角色组的密码区分开。")


def prepare_demo(config):
    if config.get("SYSU_SSO"):
        raise ValueError("统一认证不能同时使用 --demo 或 --enrich")
    if config.get("EMAIL_REGISTRATION"):
        raise ValueError("真实发信不能与演示模式同时启用")
    if "PILOT_IDS" in config:
        raise ValueError("课程试用不能同时使用 --demo 或 --enrich")
    config.update(DB_NAME=demo.DEMO, DEMO_VERIFICATION=True, SESSION_COOKIE_NAME="campus_demo")
    with connect(config, select_database=False) as db, db.cursor() as cur:
        if demo.exists(cur, demo.DEMO):
            cur.execute(f"USE {demo.DEMO}")
            demo.upgrade_demo(cur)
            print("继续使用已有演示库，保留上次的订单和余额。")
            return
        print("首次启动将新建 campus_market_demo。请为虚构账号设置密码，不要使用真实个人密码。")
        member = new_password("演示买家和卖家（两者共用）", {config["DB_PASSWORD"]})
        admin = new_password("演示管理员", {config["DB_PASSWORD"], member})
        demo.install(cur, demo.DEMO)
        ids = demo.seed(db, member, admin)
        print(f"初始化成功。买家编号 {ids['demo_buyer']}，初始模拟余额 100.00 元。")


def check_database(config):
    with connect(config) as db, db.cursor() as cur:
        stage = demo.schema_stage(cur)
        if stage != "READY":
            raise RuntimeError(f"{config['DB_NAME']} 当前为 {stage}，请按 database/README.md 升级至 {demo.LATEST:03}。")
        if "PILOT_IDS" in config:
            ids = pilot.validate_ids(config["PILOT_IDS"])
            cur.execute("SELECT user_id, username, role FROM users WHERE user_id IN (%s,%s,%s)", tuple(ids.values()))
            rows = cur.fetchall()
            if len(rows) != 3 or not all(pilot.matches(ids, row) for row in rows):
                raise RuntimeError("课程试用账号不存在或身份不匹配，请核对 CM_COURSE_PILOT")
        cur.execute("SELECT is_verified, verification_method, verified_at FROM users LIMIT 0")
        cur.execute("SELECT star_rating FROM v_seller_ratings LIMIT 0")
        cur.execute("SELECT order_id FROM v_wallet_ledger LIMIT 0")
        cur.execute("SELECT message_id, sender_id, order_id, content, created_at FROM order_messages LIMIT 0")
        cur.execute("SELECT COUNT(*) AS n FROM categories")
        categories = cur.fetchone()["n"]
        cur.execute("SELECT COUNT(*) AS n FROM products WHERE status='on_sale'")
        print(f"已连接 {config['DB_NAME']}，{categories} 个分类，{cur.fetchone()['n']} 件在售商品。")


def monitor_expiry(app, stop):
    """服务启动即补查停机期间过期的订单。每轮单独建立数据库连接。"""
    while not stop.is_set():
        try:
            with app.app_context():
                count = sweep_expired()
                remind_expiring()
        except Exception as exc:
            app.logger.warning("本轮交付期限检查失败，将于一分钟后重试（%s）", type(exc).__name__)
            count = 0
        stop.wait(1 if count == 50 else 60)


def run():
    parser = argparse.ArgumentParser(description="启动校园二手集市。默认连接已有 campus_market 库。")
    parser.add_argument("--demo", action="store_true", help="首次新建独立演示库，开启终端验证码")
    parser.add_argument("--enrich", action="store_true", help="仅在演示库追加一批虚构商品和评价，可重复运行")
    parser.add_argument("--lan", type=IPv4Address, help="绑定本机局域网 IPv4 地址，仅限可信的课堂网络")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    if args.enrich and not args.demo:
        parser.error("--enrich 仅能与 --demo 一起使用，不能写入项目库")
    if not 1 <= args.port <= 65535:
        parser.error("网站端口应在 1 到 65535 之间")
    private = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    if args.lan and not any(args.lan in IPv4Network(block) for block in private):
        parser.error("--lan 请使用 ipconfig 中的本机局域网 IPv4 地址")
    host = str(args.lan) if args.lan else "127.0.0.1"
    config = settings()
    if args.demo:
        prepare_demo(config)
        if args.enrich:
            from .demo_catalog import enrich, ensure_practice, populate
            with connect(config) as db:
                result = enrich(db)
                result["products"] += ensure_practice(db)
                history = populate(db)
            print(f"本次新增 {result['products'] + history['products']} 件在售商品、"
                  f"{result['users'] + history['users']} 个虚构账号、"
                  f"{result['reviews'] + history['reviews']} 条评价。")
            print(f"新增历史成交 {history['completed']} 笔，取消 {history['cancelled']} 笔。"
                  f"补全 {history['refreshed']} 件原演示商品的资料。")
        print("演示账号 demo_buyer、demo_seller、demo_admin。新注册请用 @campus.example，验证码在本窗口显示。")
    elif config.get("SYSU_SSO"):
        print("使用项目库。统一认证状态", config["SYSU_SSO"], "，须由 HTTPS 入口访问。")
    elif config.get("EMAIL_REGISTRATION"):
        print("使用项目库。已启用中大学生邮箱注册。")
    else:
        print("使用项目库。未启用真实邮件，演示认证仅在 --demo 模式可用。")
    check_database(config)
    app = create_app(config)
    server = create_server(app, host=host, port=args.port, expose_tracebacks=False)
    stop = Event()
    worker = Thread(target=monitor_expiry, args=(app, stop), daemon=True, name="order-expiry")
    worker.start()
    print(f"启动成功后打开 http://{host}:{args.port}/?api_mode=live ，保持终端打开，按 Ctrl+C 停止。")
    try:
        server.run()
    finally:
        stop.set()
        worker.join(timeout=5)
        server.close()


if __name__ == "__main__":
    try:
        run()
    except pymysql.MySQLError as exc:
        code = exc.args[0] if exc.args else "?"
        hint = {
            2003: r"请先启动本机 MySQL。可在项目根目录运行 ..\mysql\Start-MySQL.cmd",
            1045: "请核对 MySQL 用户名和密码，勿使用网页演示密码。",
            1044: "请核对账号是否有权访问或新建目标数据库。",
            1049: "项目库不存在，请先按说明建库或选择 --demo。",
            1146: "缺少表或视图。请按 database/README.md 运行数据库自检。",
            1054: f"表结构不完整，请核对 005 至 {demo.LATEST:03} 的导入情况。",
        }.get(code, "请检查数据库权限和 SQL 初始化状态。未自动删除或重建已有库。")
        sys.exit(f"MySQL 错误 {code}。{hint}")
    except (ValueError, RuntimeError) as exc:
        sys.exit(f"请检查启动配置或演示数据。{exc}")
    except OSError as exc:
        sys.exit(f"启动失败，请检查监听地址及端口。{exc}")
    except KeyboardInterrupt:
        print("已停止。")
