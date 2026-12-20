"""CampusMarketMail.zip：为原站或课程内测站启用校园邮箱，复用现有数据库和上传目录。"""
import argparse
from dataclasses import asdict
from getpass import getpass
import json
import os
from pathlib import Path
import smtplib
import subprocess
import sys
import tempfile
import time
import urllib.request

import course_install as base

DROP = base.DROP.with_name("zzz-campus-mail.conf")
CREDENTIAL = base.STATE.with_name("campus-smtp.json")
SITE = Path("/opt/campus-market-mail-v1")
UNIT = base.UNIT


def override():
    return f"""[Service]
WorkingDirectory={SITE}
Environment=PYTHONPATH={SITE}
Environment=CM_EMAIL_REGISTRATION=1
LoadCredential=campus-smtp.json:{CREDENTIAL}
ExecStart=
ExecStart={base.FROM}/.venv/bin/python -B -u -m backend.course_server
"""


def service_ready(enabled, pilot):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(20):
        try:
            url = "http://127.0.0.1:5000/api/"
            with opener.open(url + "auth/options", timeout=2) as res:
                data = json.load(res)
                if (data.get("demo") is not False or bool(data.get("pilot")) != pilot
                        or bool(data.get("email_registration")) != enabled):
                    raise ValueError
            with opener.open(url + "categories", timeout=3) as res:
                if json.load(res)["total"] > 0:
                    return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    raise RuntimeError("未通过本机登录方式和分类接口检查")


def preflight():
    if DROP.with_name("zzz-campus-sysu.conf").exists():
        raise ValueError("检测到统一认证版，不能叠加邮箱服务，未修改站点")
    from dotenv import dotenv_values
    from backend.__main__ import check_database
    env = dotenv_values(base.ENV, interpolate=False)
    if (env.get("CM_DB_USER") != "campus_app" or not env.get("CM_DB_PASSWORD")
            or not env.get("CM_SECRET_KEY") or any(k in env for k in
                ("CM_EMAIL_REGISTRATION", "CM_SMTP_FILE", "CM_COURSE_PILOT"))):
        raise ValueError("原有 ECS 服务配置不匹配，未做更改")
    config = dict(DB_USER="campus_app", DB_PASSWORD=env["CM_DB_PASSWORD"],
                  DB_PORT=int(env.get("CM_DB_PORT") or 3306), DB_NAME="campus_market")
    if base.DROP.exists():
        if not base.STATE.is_file():
            raise ValueError("内测账号清单缺失，未做更改")
        ids = json.loads(base.STATE.read_text(encoding="utf-8"))["accounts"]
        if base.DROP.read_text(encoding="utf-8") != base.make_drop(ids):
            raise ValueError("内测入口已手动调整，请先核对服务配置")
        config["PILOT_IDS"] = ids
        print("检测到内测站，保留原管理员、两个测试交易账号、样例及历史数据。")
    else:
        print("当前为普通站，按现有账户启用注册，不创建管理员或导入样例。")
    check_database(config)
    if DROP.exists() and DROP.read_text(encoding="utf-8") != override():
        raise ValueError("已存在其他版本的邮箱配置，未覆盖")
    if DROP.exists() != CREDENTIAL.exists():
        raise ValueError("邮箱服务配置不完整，请检查上次操作，未覆盖")
    pilot = "PILOT_IDS" in config
    service_ready(DROP.exists(), pilot)
    print("CHECK OK · 本次检查没有写入数据库或发送邮件。")
    return pilot


def prompt():
    from backend.student_mail import Mailer
    print("使用独立的项目发件邮箱，注册者会看到发件地址。请勿输入学校密码或收件人的信息。")
    sender = input("发件邮箱（如项目 QQ 邮箱）> ").strip()
    domain = sender.rpartition("@")[2].lower()
    hosts = {"qq.com": "smtp.qq.com", "163.com": "smtp.163.com", "126.com": "smtp.126.com"}
    host, port, username = hosts.get(domain), 465, ""
    if not host:
        host = input("邮件服务商提供的 SMTP 主机名 > ").strip()
        port = int(input("端口 465 隐式 TLS 或 587 STARTTLS [465] > ").strip() or 465)
        username = input("SMTP 登录名（默认使用完整发件邮箱）> ").strip()
    print(f"将通过 {host} 的 {port} 端口验证发件配置，暂不投递邮件。")
    password = getpass("SMTP 授权码（输入隐藏，不要粘贴到聊天中）> ").strip()
    mailer = Mailer(host, port, sender, password, username)
    try:
        with mailer.connection():
            pass
    except smtplib.SMTPAuthenticationError:
        raise RuntimeError("SMTP 登录未通过。请核对服务开关、发件地址与客户端授权码，原站保持不变。") from None
    except (OSError, smtplib.SMTPException):
        raise RuntimeError("无法建立安全的 SMTP 连接。请核对服务商、端口和网络，原站保持不变。") from None
    print("SMTP LOGIN OK · 尚未验证邮件实际送达。")
    return json.dumps(asdict(mailer), ensure_ascii=True)


def restart(enabled, pilot):
    base.system("daemon-reload")
    base.system("restart", UNIT)
    service_ready(enabled, pilot)


def install(stage, pilot):
    updating = DROP.exists()
    if updating and not SITE.is_dir():
        raise ValueError("邮箱站点目录缺失，未覆盖")
    if not updating and SITE.exists():
        raise ValueError("发现同名发布目录，未覆盖，请先确认原目录来源")
    if updating:
        print("邮箱版已启用。再次安装只更新发信配置。")
    if input("将验证发信连接并重启网站，输入 INSTALL 继续 > ") != "INSTALL":
        return
    value = prompt()
    CREDENTIAL.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    old = CREDENTIAL.read_text(encoding="utf-8") if updating else None
    if not updating:
        stage.rename(SITE)
    try:
        base.text(CREDENTIAL, value, 0o600)
        if not updating:
            base.text(DROP, override(), 0o644)
        restart(True, pilot)
    except BaseException:
        print("启动检查失败，正在恢复原服务。")
        if updating:
            base.text(CREDENTIAL, old, 0o600)
        else:
            DROP.unlink(missing_ok=True)
            CREDENTIAL.unlink(missing_ok=True)
            SITE.rename(stage)
        restart(updating, pilot)
        print("已恢复原服务。")
        raise
    print("EMAIL READY · 请在浏览器中注册并验证收件。原账号和交易数据未重新导入。")


def rollback(pilot):
    if not DROP.exists():
        print("尚未启用邮箱版。")
        return
    print("将恢复升级前的登录策略，保留全部数据库内容。纯内测模式下新用户无法再登录。")
    if input("确认处理完相关订单后，输入 ROLLBACK 继续 > ") != "ROLLBACK":
        return
    DROP.unlink()
    try:
        restart(False, pilot)
    except BaseException:
        base.text(DROP, override(), 0o644)
        restart(True, pilot)
        raise
    CREDENTIAL.unlink()
    archive = SITE.with_name(SITE.name + "-disabled-" + str(time.time_ns()))
    SITE.rename(archive)
    print("已恢复之前的服务，原邮箱版本留存于", archive)


def main():
    parser = argparse.ArgumentParser(description="校园集市邮箱升级。无需重建表或导入用户。")
    parser.add_argument("action", choices=("check", "install", "rollback"), default="check", nargs="?")
    action = parser.parse_args().action
    if sys.platform != "linux" or os.geteuid() != 0:
        raise ValueError("请在 ECS 的 Ubuntu root 终端执行")
    if action != "check" and not sys.stdin.isatty():
        raise ValueError("请使用交互式终端")
    import fcntl
    sys.dont_write_bytecode = True
    os.umask(0o022)
    with open("/run/lock/campus-market-mail.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "rollback":
            if DROP.exists() and DROP.read_text(encoding="utf-8") != override():
                raise ValueError("邮箱入口已手动调整，未覆盖")
            rollback(base.DROP.exists())
            return
        if (not (base.FROM/".venv/bin/python").is_file() or not (base.FROM/"instance").is_dir()
                or not (DROP.parent/"https.conf").is_file() or not base.ENV.is_file()):
            raise ValueError("没有找到已部署的校园集市 HTTPS 运行环境")
        if subprocess.check_output(["git", "-C", str(base.FROM), "rev-parse", "HEAD"], text=True).strip() != base.COMMIT:
            raise ValueError("部署基线与 975b58c 不符，请核对版本，未覆盖站点")
        version = subprocess.check_output(["systemctl", "--version"], text=True).split()[1]
        if int(version) < 247:
            raise ValueError("需要支持 LoadCredential 的 systemd")
        base.system("is-active", "--quiet", UNIT)
        with tempfile.TemporaryDirectory(dir="/opt", prefix=".cm-mail-") as tmp:
            stage = Path(tmp)/"site"
            base.extract(Path(sys.argv[0]), stage)
            (stage/"instance").symlink_to(base.FROM/"instance", target_is_directory=True)
            sys.path.insert(0, str(stage))
            pilot = preflight()
            if action == "install":
                install(stage, pilot)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        message = str(exc) if type(exc) in (ValueError, RuntimeError) else type(exc).__name__
        sys.exit("操作未完成：" + message)
