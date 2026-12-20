"""中大统一认证 ZIP 安装入口。只切换应用副本，保留原站、用户和上传目录。"""
import argparse
from getpass import getpass, GetPassWarning
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import warnings

import course_install as base


SITE = Path("/opt/campus-market-sysu-v1")
DROP = base.DROP.with_name("zzz-campus-sysu.conf")
CREDENTIAL = base.STATE.with_name("campus-sysu.json")
CALLBACK = "https://sysumarket.duckdns.org/api/auth/sysu/callback"
MAIL_CONFLICT = ("检测到邮箱版。请先核对旧用户与订单，使用 CampusMarketMail.zip rollback "
                 "恢复原站，再执行统一认证检查。")


class SetupError(RuntimeError):
    """仅输出固定的操作提示，避免第三方异常携带连接信息或凭据。"""


def override(mode):
    credential = f"LoadCredential=campus-sysu.json:{CREDENTIAL}\n" if mode == "enabled" else ""
    return f"""[Service]
WorkingDirectory={SITE}
Environment=PYTHONPATH={SITE}
Environment=CM_SYSU_SSO={mode}
{credential}ExecStart=
ExecStart={base.FROM}/.venv/bin/python -B -u -m backend.course_server
"""


def installed_mode():
    if DROP.with_name("zzz-campus-mail.conf").exists():
        raise SetupError(MAIL_CONFLICT)
    if any(p.is_symlink() for p in (SITE, DROP, CREDENTIAL)):
        raise SetupError("统一认证部署路径中发现符号链接，请先核对，未覆盖。")
    if not DROP.exists():
        if SITE.exists() or CREDENTIAL.exists():
            raise SetupError("发现未受本包管理的同名目录或凭据文件，未覆盖。")
        return None
    content = DROP.read_text(encoding="utf-8")
    for mode in ("pending", "enabled"):
        if content == override(mode) and SITE.is_dir() and CREDENTIAL.exists() == (mode == "enabled"):
            return mode
    raise SetupError("统一认证配置不完整或已手工更改，未覆盖。")


def read_api(endpoint):
    conn = http.client.HTTPConnection("127.0.0.1", 5000, timeout=2)
    try:
        conn.request("GET", "/api/" + endpoint)
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError
        return json.load(res)
    finally:
        conn.close()


def service_ready(mode, pilot, attempts=20):
    for _ in range(attempts):
        try:
            options = read_api("auth/options")
            if options.get("email_registration"):
                raise SetupError(MAIL_CONFLICT)
            # 旧版原站省略 pilot，新版须明确报告当前账号策略。
            if (options.get("demo") is False and options.get("pilot", False if mode is None else None) is pilot
                    and options.get("sysu_sso") == mode and read_api("categories")["total"] > 0):
                return
        except (OSError, http.client.HTTPException, ValueError, KeyError):
            pass
        time.sleep(1)
    raise SetupError("本机登录方式或分类接口未就绪，请核对 campus-market.service。")


def preflight(mode, pilot):
    from dotenv import dotenv_values
    from backend.__main__ import check_database

    env = dotenv_values(base.ENV, interpolate=False)
    if env.get("CM_EMAIL_REGISTRATION") == "1":
        raise SetupError(MAIL_CONFLICT)
    if (env.get("CM_DB_USER") != "campus_app" or not env.get("CM_DB_PASSWORD")
            or not env.get("CM_SECRET_KEY") or any(k in env for k in
                ("CM_COURSE_PILOT", "CM_SYSU_SSO", "CM_SYSU_FILE", "CREDENTIALS_DIRECTORY"))):
        raise SetupError("原有 ECS 服务配置与本包不符，未修改文件。")
    config = dict(DB_USER="campus_app", DB_PASSWORD=env["CM_DB_PASSWORD"],
                  DB_PORT=int(env.get("CM_DB_PORT") or 3306), DB_NAME="campus_market")
    if pilot:
        if not base.STATE.is_file():
            raise SetupError("未找到原内测账号清单。")
        ids = json.loads(base.STATE.read_text(encoding="utf-8"))["accounts"]
        if base.DROP.read_text(encoding="utf-8") != base.make_drop(ids):
            raise SetupError("内测入口已更改，请先核对账号清单和服务配置。")
        config["PILOT_IDS"] = ids
        print("检测到内测站，保留三个测试账号、商品和历史数据。")
    else:
        print("检测到普通站。升级后仅保留访客浏览和获批的统一登录，不创建测试账号。")
    check_database(config)
    service_ready(mode, pilot, attempts=2)
    print("CHECK OK · 统一认证模式", mode or "未安装", "· 未写入数据库，未访问校方服务。")


def prompt():
    from backend.sysu_sso import Provider

    print("仅使用本集市获批的生产应用参数。请先确认回调地址已启用 HTTPS 并关闭回调访问日志。")
    callback = input(f"获批的完整回调地址 [{CALLBACK}] > ").strip() or CALLBACK
    identity = input("校方确认的学生用户类型 identity 精确值 > ").strip()
    status = input("校方确认的在校状态 umsStatus 精确值 > ").strip()
    client_id = input("本集市的 client_id > ").strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        secret = getpass("本集市的 client_secret（隐藏输入，严禁使用个人密码）> ")
    params = dict(callback_url=callback, client_id=client_id, client_secret=secret,
                  environment="production", identity=identity, status=status)
    try:
        Provider(**params)
    except (ValueError, TypeError):
        raise SetupError("参数校验失败。请核对获批地址、应用参数和两个学生属性值。") from None
    return json.dumps(params, ensure_ascii=True)


def restart(mode, pilot):
    base.system("daemon-reload")
    base.system("restart", base.UNIT)
    service_ready(mode, pilot)


def install(stage, old, mode, pilot):
    if mode == "pending":
        if old:
            print("已安装统一认证版，当前状态保留。")
            return
        print("将暂停普通账号注册和密码登录，未开通前可作为访客浏览。")
        if input("安装待开通版本并重启网站，输入 PENDING 继续 > ") != "PENDING":
            return
        payload = None
    else:
        if input("确认已获生产接入批准并启用或更新统一认证，输入 ENABLE 继续 > ") != "ENABLE":
            return
        payload = prompt()
        CREDENTIAL.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    previous = CREDENTIAL.read_text(encoding="utf-8") if old == "enabled" else None
    if not old:
        stage.rename(SITE)
    try:
        if payload:
            base.text(CREDENTIAL, payload, 0o600)
        base.text(DROP, override(mode), 0o644)
        restart(mode, pilot)
    except BaseException:
        print("启动检查失败，正在恢复升级前的应用。")
        if previous is not None:
            base.text(CREDENTIAL, previous, 0o600)
        else:
            CREDENTIAL.unlink(missing_ok=True)
        if old:
            base.text(DROP, override(old), 0o644)
        else:
            DROP.unlink(missing_ok=True)
            SITE.rename(stage)
        restart(old, pilot)
        print("已恢复升级前的应用。")
        raise
    if mode == "pending":
        print("SSO PENDING · 尚未开放统一登录。")
    else:
        print("SSO ENABLED · 本机服务检查通过，请通过获批域名完成实际登录验收。")


def rollback(mode, pilot):
    if mode is None:
        print("尚未安装统一认证版。")
        return
    print("将恢复升级前的登录策略。统一登录用户可能无法再登录，请先处理订单和争议。")
    if input("输入 ROLLBACK 继续 > ") != "ROLLBACK":
        return
    DROP.unlink()
    try:
        restart(None, pilot)
    except BaseException:
        base.text(DROP, override(mode), 0o644)
        restart(mode, pilot)
        raise
    if mode == "enabled":
        CREDENTIAL.unlink()
    archive = SITE.with_name(SITE.name + "-disabled-" + str(time.time_ns()))
    SITE.rename(archive)
    print("已恢复原站，数据库内容保留。旧应用副本移至", archive)


def main():
    parser = argparse.ArgumentParser(description="校园集市统一认证部署。默认仅检查，不调用学校认证服务。")
    parser.add_argument("action", choices=("check", "install-pending", "enable", "rollback"),
                        nargs="?", default="check")
    action = parser.parse_args().action
    if sys.platform != "linux" or os.geteuid() != 0:
        raise SetupError("请在阿里云 Ubuntu 的 root 终端执行。")
    if action != "check" and not sys.stdin.isatty():
        raise SetupError("请使用交互式终端，不能通过命令参数传入凭据。")
    import fcntl
    sys.dont_write_bytecode = True
    os.umask(0o022)
    # 与邮箱包共用互斥锁，避免同时切换 systemd 入口。
    with open("/run/lock/campus-market-mail.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        mode, pilot = installed_mode(), base.DROP.exists()
        if action == "rollback":
            rollback(mode, pilot)
            return
        if (not (base.FROM/".venv/bin/python").is_file() or not (base.FROM/"instance").is_dir()
                or not (DROP.parent/"https.conf").is_file() or not base.ENV.is_file()):
            raise SetupError("未找到原有校园集市 HTTPS 服务配置。")
        if subprocess.check_output(["git", "-C", str(base.FROM), "rev-parse", "HEAD"], text=True).strip() != base.COMMIT:
            raise SetupError("本包适配 975b58c，请核对服务器版本。")
        if int(subprocess.check_output(["systemctl", "--version"], text=True).split()[1]) < 247:
            raise SetupError("需要支持 LoadCredential 的 systemd。")
        base.system("is-active", "--quiet", base.UNIT)
        with tempfile.TemporaryDirectory(dir="/opt", prefix=".cm-sysu-") as tmp:
            stage = Path(tmp)/"site"
            base.extract(Path(sys.argv[0]), stage)
            (stage/"instance").symlink_to(base.FROM/"instance", target_is_directory=True)
            sys.path.insert(0, str(stage))
            preflight(mode, pilot)
            if action != "check":
                install(stage, mode, "enabled" if action == "enable" else "pending", pilot)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        message = str(exc) if isinstance(exc, SetupError) else type(exc).__name__
        sys.exit("操作未完成：" + message)
