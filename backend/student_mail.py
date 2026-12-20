"""SMTP 发信。使用系统证书验证服务端，禁止未加密的 SMTP 登录。"""
from contextlib import contextmanager
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import json
import os
from pathlib import Path
import re
import smtplib
import ssl

from .email_verification import LIFETIME


@dataclass(frozen=True)
class Mailer:
    host: str
    port: int
    sender: str
    password: str = field(repr=False)
    username: str = ""

    def __post_init__(self):
        if not (isinstance(self.host, str) and re.fullmatch(r"[a-zA-Z0-9.-]+", self.host)
                and self.port in (465, 587)):
            raise ValueError("请使用 SMTP 主机名和 465 或 587 端口")
        if not (isinstance(self.sender, str) and self.sender.isascii()
                and re.fullmatch(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]+", self.sender)):
            raise ValueError("发件邮箱格式有误")
        if not (isinstance(self.username, str) and self.username.isascii() and self.username.isprintable()
                and isinstance(self.password, str) and self.password.isascii()
                and self.password.isprintable() and self.password.strip()):
            raise ValueError("请核对发信账号和 SMTP 授权码")

    @contextmanager
    def connection(self):
        context = ssl.create_default_context()
        if self.port == 465:
            client = smtplib.SMTP_SSL(self.host, self.port, timeout=10, context=context)
        else:
            client = smtplib.SMTP(self.host, self.port, timeout=10)
        try:
            if self.port == 587:
                client.starttls(context=context)
            client.login(self.username or self.sender, self.password)
            yield client
        finally:
            # 服务器已接受邮件后，退出阶段断开不应让已送达的验证码失效。
            try:
                client.quit()
            except OSError:
                client.close()

    def __call__(self, recipient, code):
        msg = EmailMessage()
        msg["From"] = f"校园二手集市（课程项目） <{self.sender}>"
        msg["To"] = recipient
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=self.sender.split("@")[1])
        msg["Subject"] = "校园二手集市 · 邮箱验证码"
        msg.set_content(
            f"你的邮箱验证码是 {code}，{LIFETIME // 60} 分钟内有效。\n\n"
            "请回到刚才的集市页面完成注册或绑定。如已注册，请直接登录原账号。\n"
            "这是学生课程项目发出的验证邮件。集市不会索取学校密码。\n"
            "请勿转发验证码。如果不是你本人操作，请忽略此邮件。\n"
        )
        with self.connection() as client:
            if client.send_message(msg):
                raise smtplib.SMTPException("投递失败")


def settings():
    """ECS 通过 systemd 的只读凭据目录传入。开发时可显式指定站外配置文件。"""
    flag = os.environ.get("CM_EMAIL_REGISTRATION", "0")
    if flag == "0":
        return {}
    if flag != "1":
        raise ValueError("CM_EMAIL_REGISTRATION 只能为 0 或 1")
    try:
        if os.environ.get("CREDENTIALS_DIRECTORY"):
            path = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "campus-smtp.json"
        else:
            path = Path(os.environ["CM_SMTP_FILE"])
        mailer = Mailer(**json.loads(path.read_text(encoding="utf-8-sig")))
    except (KeyError, OSError, ValueError, TypeError):
        raise ValueError("无法读取 SMTP 配置，已停止启动，请核对发信服务配置") from None
    return {"EMAIL_REGISTRATION": True, "EMAIL_SENDER": mailer}
