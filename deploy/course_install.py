"""通过服务器上的 .venv/bin/python CampusMarketPilot.zip 运行，不从网络下载或上传数据。"""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

FROM = Path("/opt/Campus_market")
ENV = Path("/etc/campus-market.env")
LIVE = Path("/opt/campus-market-pilot")
DROP = Path("/etc/systemd/system/campus-market.service.d/zz-course.conf")
STATE = Path("/etc/campus-market/course-batch.json")
UNIT = "campus-market.service"
COMMIT = "975b58c38922e0773eba052484d1942dc650f43f"


def system(*args):
    subprocess.run(["systemctl", *args], check=True, timeout=60)


def text(path, value, mode):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        f.write(value)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(f.name, mode)
    os.replace(f.name, path)


def extract(zpath, folder):
    with zipfile.ZipFile(zpath) as src:
        for item in src.infolist():
            if not item.filename.startswith("release/") or item.is_dir():
                continue
            name = item.filename[8:]
            parts = name.split("/")
            if (parts[0] not in ("backend", "frontend", "database") or "\\" in name
                    or ":" in name or any(not p or p.startswith(".") for p in parts)):
                raise ValueError("包内文件路径异常")
            dst = folder.joinpath(*parts)
            dst.parent.mkdir(parents=True, exist_ok=True)
            with dst.open("xb") as f:
                f.write(src.read(item))
            dst.chmod(0o644)
    for p in folder.rglob("*"):
        if p.is_dir():
            p.chmod(0o755)
    folder.chmod(0o755)


def make_drop(ids):
    encoded = json.dumps(ids, separators=(",", ":"))
    return f"""[Service]
WorkingDirectory={LIVE}
Environment=PYTHONPATH={LIVE}
Environment='CM_COURSE_PILOT={encoded}'
ExecStart=
ExecStart={FROM}/.venv/bin/python -B -u -m backend.course_server
"""


def ready():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(20):
        try:
            with opener.open("http://127.0.0.1:5000/api/auth/options", timeout=2) as res:
                if json.load(res) == {"demo": False, "pilot": True}:
                    with opener.open("http://127.0.0.1:5000/api/products?page_size=1", timeout=3) as feed:
                        return json.load(feed)["total"]
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    raise RuntimeError("内测服务未就绪，请检查 systemctl status campus-market --no-pager")


def info(batch):
    print("管理员、卖家、买家编号：", batch["accounts"])
    print("本批次样例商品：", len(batch["products"]), "件。演示余额由管理员在后台发放。")


def retire(db, batch):
    # 只停用此批新建的三个账号。历史订单、账务和其他用户全部保留。
    ids = tuple(batch["accounts"].values())
    db.begin()
    try:
        with db.cursor() as cur:
            cur.execute("SELECT user_id FROM users WHERE user_id IN %s ORDER BY user_id FOR UPDATE", (ids,))
            if len(cur.fetchall()) != 3:
                raise ValueError("内测账号不完整，未更改数据")
            cur.execute("""SELECT 1 FROM orders o JOIN products p ON p.product_id=o.product_id
                           WHERE o.status='pending' AND (p.seller_id IN %s OR o.buyer_id IN %s) LIMIT 1""",
                        (ids, ids))
            if cur.fetchone():
                raise ValueError("请在内测站先完成或取消所有未结订单")
            cur.execute("""UPDATE products SET status='offline'
                           WHERE seller_id IN %s AND status='on_sale'""", (ids,))
            cur.execute("""UPDATE users SET is_suspended=1,session_version=session_version+1
                           WHERE user_id IN %s""", (ids,))
        db.commit()
    except BaseException:
        db.rollback()
        raise


RELEASE_OPS = ("check-update", "update", "rollback")


def backup_site(name):
    if not name or not re.fullmatch(r"\.cm-previous-[a-z0-9_]{8}", name):
        raise ValueError("请使用上次切换时输出的备份名，不要传入路径")
    folder = LIVE.parent / name
    if (folder.is_symlink() or not folder.is_dir() or (folder / "site").is_symlink()
            or (os.name == "posix" and (folder.stat().st_uid != os.geteuid() or folder.stat().st_mode & 0o077))):
        raise ValueError("找不到由部署脚本保存的私有备份目录")
    return folder / "site"


def validate_site(site):
    uploads = site / "instance"
    if (site.is_symlink() or not site.is_dir() or not uploads.is_symlink()
            or uploads.resolve(strict=True) != (FROM / "instance").resolve(strict=True)):
        raise ValueError("运行目录或共享上传目录不匹配，停止切换")
    for name in ("backend/course_server.py", "frontend/index.html", "frontend/market/products.js",
                 "database/check_marketplace.sql"):
        if not (site / name).is_file():
            raise ValueError(f"部署目录缺少文件 {name}")


def verify_served(site):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for name in ("index.html", "market/products.js"):
        with opener.open("http://127.0.0.1:5000/" + name, timeout=5) as response:
            if response.read() != (site / "frontend" / name).read_bytes():
                raise RuntimeError("本机实际响应与部署目录中的页面不一致")


def switch_release(candidate):
    # 两次改名均在 /opt 内完成。失败时旧代码仍位于 LIVE 或独立备份，不在临时目录。
    folder = Path(tempfile.mkdtemp(dir=LIVE.parent, prefix=".cm-previous-"))
    previous = folder / "site"
    print("旧版备份名", folder.name, flush=True)
    try:
        system("stop", UNIT)
        LIVE.rename(previous)
        candidate.rename(LIVE)
        system("start", UNIT)
        count = ready()
        verify_served(LIVE)
    except BaseException:
        if previous.exists():
            if LIVE.exists():
                system("stop", UNIT)
                LIVE.rename(candidate)
            previous.rename(LIVE)
        system("start", UNIT)
        ready()
        verify_served(LIVE)
        print("已恢复原版本并通过健康检查。")
        raise
    print("切换完成，当前公开商品数", count)
    return folder.name


def update_pilot(operation, candidate, ids, config):
    from backend.__main__ import check_database
    from backend.app import create_app
    if (not DROP.is_file() or DROP.read_text() != make_drop(ids)
            or any((DROP.parent / name).exists() for name in ("zzz-campus-mail.conf", "zzz-campus-sysu.conf"))):
        raise ValueError("当前配置与独立内测站不一致，未切换登录策略和代码")
    active_dir = subprocess.check_output(
        ["systemctl", "show", UNIT, "-p", "WorkingDirectory", "--value"], text=True, timeout=10
    ).strip()
    if active_dir != str(LIVE):
        raise ValueError("服务正在使用其他工作目录，未切换代码")
    system("is-active", "--quiet", UNIT)
    validate_site(LIVE)
    validate_site(candidate)
    ready()
    verify_served(LIVE)
    # 先用候选包创建无后台线程的应用，验证实际库上的公开只读请求。
    if operation != "rollback":
        if not (candidate / "database/reconcile_wallets.sql").is_file():
            raise ValueError("候选包缺少核账查询")
        pilot_config = dict(config, PILOT_IDS=ids)
        check_database(pilot_config)
        client = create_app(pilot_config).test_client()
        if client.get("/api/auth/options").get_json() != {"demo": False, "pilot": True}:
            raise ValueError("候选版本登录策略不同")
        result = client.get("/api/products?page_size=1&view=card")
        if result.status_code != 200 or "total" not in result.get_json():
            raise RuntimeError("候选版本商品查询失败，未切换代码")
    if operation == "check-update":
        print("UPDATE CHECK OK，未停服、未修改数据。")
        return
    backup = switch_release(candidate)
    print(f"PILOT READY，回退此切换可用 rollback --backup {backup}")


def run(operation, stage, backup=None):
    from dotenv import dotenv_values
    from backend.course_setup import preflight, new_hashes, provision, verify_manifest
    from backend.db import connect
    from backend.__main__ import check_database
    env = dotenv_values(ENV, interpolate=False)
    if (env.get("CM_DB_USER") != "campus_app" or not env.get("CM_DB_PASSWORD")
            or not env.get("CM_SECRET_KEY") or "CM_COURSE_PILOT" in env):
        raise ValueError("云端环境与本包预期不一致，请保留原配置并核对服务账号")
    config = dict(DB_USER=env["CM_DB_USER"], DB_PASSWORD=env["CM_DB_PASSWORD"],
                  DB_PORT=int(env.get("CM_DB_PORT") or 3306), DB_NAME="campus_market")
    check_database(config)
    with connect(config) as db, db.cursor() as cur:
        cur.execute("SELECT GET_LOCK('campus_market.course_setup',5) AS locked")
        if cur.fetchone()["locked"] != 1:
            raise RuntimeError("已有一个安装程序在运行")
        if operation in RELEASE_OPS:
            if not STATE.is_file() or STATE.with_suffix(".pending").exists():
                raise ValueError("缺少完整的内测批次记录，禁止通过更新操作创建账号或导入商品")
            batch = json.loads(STATE.read_text(encoding="utf-8"))
            verify_manifest(cur, batch)
            candidate = backup_site(backup) if operation == "rollback" else stage
            update_pilot(operation, candidate, batch["accounts"], config)
            return
        if STATE.exists():
            batch = json.loads(STATE.read_text(encoding="utf-8"))
            verify_manifest(cur, batch)
            info(batch)
            if operation != "retire":
                print("已有安装记录，未再次创建账号或导入商品。")
                if DROP.exists():
                    print("内测服务可用，当前公开商品数", ready())
                else:
                    print("内测站未启用，请核对服务状态。")
                return
            if not DROP.exists() or DROP.read_text() != make_drop(batch["accounts"]):
                raise ValueError("内测配置未启用或已手动更改，停止操作")
            if input("停用内测账号、下架其在售商品并恢复之前的服务。输入 RETIRE 继续 > ") != "RETIRE":
                return
            system("stop", UNIT)
            try:
                retire(db, batch)
                DROP.unlink()
            finally:
                system("daemon-reload")
                system("start", UNIT)
            print("已恢复之前的服务，保留内测历史。")
            return
        if operation == "retire" or LIVE.exists() or DROP.exists():
            raise ValueError("发现不完整或冲突的内测配置，请先核对，未覆盖文件")
        print("当前用户、商品、订单及计划新增商品数量", preflight(cur))
        print("创建 demo_admin、demo_seller、demo_buyer。其他账号保留，内测期间无法登录。")
        print("登录和交易仅供课程测试，不会更改学生认证，不导入历史交易或余额。")
        if operation == "check":
            print("CHECK OK，未修改数据库或服务。")
            return
        if not sys.stdin.isatty():
            raise ValueError("请在交互式终端执行安装")
        if input("确认在 campus_market 中添加三个账号和 107 件样例，输入 INSTALL 继续 > ") != "INSTALL":
            print("已取消。")
            return
        hashes = new_hashes([config["DB_PASSWORD"], env["CM_SECRET_KEY"]])
        STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        DROP.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        pending = STATE.with_suffix(".pending")
        if pending.exists():
            raise ValueError("上次导入未完成，请先核对待确认的批次，未重复导入")
        def save(batch):
            text(pending, json.dumps(batch), 0o600)

        # 事务提交前停止旧站，避免旧服务短暂展示仍未启用试用权限的商品。
        system("stop", UNIT)
        try:
            batch = provision(db, hashes, save)
        except BaseException:
            system("start", UNIT)
            raise
        try:
            pending.replace(STATE)
            stage.rename(LIVE)
            text(DROP, make_drop(batch["accounts"]), 0o644)
            system("daemon-reload")
            system("start", UNIT)
            total = ready()
        except BaseException:
            print("内测站启动失败。将停用新账号、下架样例并恢复原站，保留记录。")
            system("stop", UNIT)
            retire(db, batch)
            if DROP.exists() and DROP.read_text() == make_drop(batch["accounts"]):
                DROP.unlink()
            system("daemon-reload")
            system("start", UNIT)
            raise
        info(batch)
        print(f"PILOT READY · 当前可浏览 {total} 件商品。")


def main():
    parser = argparse.ArgumentParser(description="校园集市内测版。保留原 Git 目录，共享原库与上传目录。")
    parser.add_argument("operation", choices=("check", "install", "retire", *RELEASE_OPS), nargs="?", default="check")
    parser.add_argument("--backup", help="仅 rollback 使用，传入切换时输出的备份名")
    args = parser.parse_args()
    if (args.operation == "rollback") != (args.backup is not None):
        parser.error("仅 rollback 操作需指定 --backup")
    if sys.platform != "linux" or os.geteuid() != 0:
        raise ValueError("请使用 ECS Ubuntu 的 root 终端运行此安装包")
    if not (FROM/".venv/bin/python").is_file() or not (FROM/"instance").is_dir():
        raise ValueError("未找到 /opt/Campus_market 下的云端运行环境和上传目录")
    if not ENV.is_file() or not (DROP.parent/"https.conf").is_file():
        raise ValueError("未找到原有的云端 HTTPS 服务配置")
    head = subprocess.check_output(["git", "-C", str(FROM), "rev-parse", "HEAD"], text=True).strip()
    if head != COMMIT:
        raise ValueError("此包适配 975b58c 版本，当前服务器代码已变化，未执行安装")
    if args.operation != "retire" and not STATE.exists():
        system("is-active", "--quiet", UNIT)
    sys.dont_write_bytecode = True
    os.umask(0o022)
    with tempfile.TemporaryDirectory(dir="/opt", prefix=".cm-staging-") as tmp:
        stage = Path(tmp)/"site"
        extract(Path(sys.argv[0]), stage)
        (stage/"instance").symlink_to(FROM/"instance", target_is_directory=True)
        sys.path.insert(0, str(stage))
        if args.operation in RELEASE_OPS:
            import fcntl
            with open("/run/lock/campus-market-mail.lock", "a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                run(args.operation, stage, args.backup)
        else:
            run(args.operation, stage)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        # 隐藏数据库连接详情和私有参数。
        message = str(exc) if isinstance(exc, (ValueError, RuntimeError, subprocess.CalledProcessError)) else type(exc).__name__
        sys.exit("操作未完成：" + message)
