"""真实校园邮箱。短时验证码和限额仅存在于单进程 Waitress 的内存中。"""
from collections import deque
from dataclasses import dataclass
import hmac
import re
import secrets
from threading import Lock
from time import monotonic

from flask import current_app, request, session

from .common import ApiError

STUDENT_DOMAINS = ("mail2.sysu.edu.cn",)
LIFETIME = 300
COOLDOWN = 60
MAX_ATTEMPTS = 5


def init_app(app):
    if not app.config.get("EMAIL_REGISTRATION"):
        return
    if app.config["DEMO_VERIFICATION"] or not callable(app.config.get("EMAIL_SENDER")):
        raise ValueError("启用校园邮箱注册需要独立的发信服务，不能同时开启演示验证")
    if tuple(app.config.setdefault("EMAIL_DOMAINS", STUDENT_DOMAINS)) != STUDENT_DOMAINS:
        raise ValueError("仅支持中山大学学生邮箱")
    app.extensions["student_mail"] = Challenges()


def enabled():
    return current_app.config.get("EMAIL_REGISTRATION") is True


def options():
    if not enabled():
        return {}
    return {"email_registration": True, "email_domains": list(current_app.config["EMAIL_DOMAINS"])}


def address(raw):
    email = raw.strip()
    local, _, domain = email.partition("@")
    if (not email.isascii() or not 1 <= len(local) <= 64 or len(email) > 100
            or domain.lower() not in current_app.config["EMAIL_DOMAINS"]
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*(?:\.[a-zA-Z0-9_-]+)*", local)):
        raise ApiError(400, "INVALID_EMAIL", "请填写完整的中大学生邮箱（@mail2.sysu.edu.cn）")
    return email.lower()


@dataclass
class Challenge:
    owner: str
    digest: bytes
    issued: float
    attempts: int = 0
    ready: bool = False


class Challenges:
    """以收件地址限制重发；按用途和浏览器或登录会话区分所有者。

    发送期间不持有锁，最多占用两个工作线程。每个地址仅最新一次发送有效。
    历史事件最多保留一天，单日总量也为集合大小提供上限。
    """

    def __init__(self):
        self.lock = Lock()
        self.key = secrets.token_bytes(32)
        self.pending = {}
        self.history = deque()
        self.sending = 0

    def digest(self, value):
        return hmac.digest(self.key, value.encode("utf-8"), "sha256")

    def reserve(self, email, owner, code):
        now = monotonic()
        while self.history and now - self.history[0][0] >= 86400:
            self.history.popleft()
        for key, item in list(self.pending.items()):
            if now - item.issued >= LIFETIME:
                del self.pending[key]
        key = self.digest(email)
        previous = self.pending.get(key)
        if previous and (not previous.ready or now - previous.issued < COOLDOWN):
            raise ApiError(429, "RESEND_TOO_SOON", "请在上次发送 60 秒后再试")
        ip = self.digest(request.remote_addr or "unknown")
        recent = [(addr, source) for t, addr, source in self.history if now - t < 3600]
        if (self.sending >= 2 or len(self.history) >= 200 or len(recent) >= 60
                or sum(a == key for a, _ in recent) >= 5 or sum(s == ip for _, s in recent) >= 20):
            raise ApiError(429, "MAIL_RATE_LIMIT", "邮件发送频繁，请稍后再试")
        self.history.append((now, key, ip))
        self.sending += 1
        self.pending[key] = item = Challenge(owner, self.digest(code), now)
        return key, item

    def send(self, email, owner):
        code = f"{secrets.randbelow(1_000_000):06d}"
        with self.lock:
            key, item = self.reserve(email, owner, code)
        succeeded = False
        try:
            current_app.config["EMAIL_SENDER"](email, code)
            succeeded = True
        except Exception as exc:
            # SMTP 错误正文可能包含邮箱或邮件内容。只记录异常类别。
            current_app.logger.warning("校园邮件发送失败 (%s)", type(exc).__name__)
            raise ApiError(503, "MAIL_UNAVAILABLE", "邮件暂时无法发送，请稍后重试或联系管理员") from None
        finally:
            with self.lock:
                self.sending -= 1
                if self.pending.get(key) is item:
                    if succeeded:
                        item.issued, item.ready = monotonic(), True
                    else:
                        del self.pending[key]
        return {"sent": True, "retry_after": COOLDOWN, "expires_in": LIFETIME}

    def consume(self, email, owner, code):
        with self.lock:
            key = self.digest(email)
            item = self.pending.get(key)
            if (not item or not item.ready or not item.digest or not owner or item.owner != owner
                    or monotonic() - item.issued >= LIFETIME):
                raise ApiError(400, "INVALID_CODE", "验证码无效或已过期，请在获取验证码的浏览器中操作")
            if item.attempts >= MAX_ATTEMPTS:
                raise ApiError(429, "TOO_MANY_ATTEMPTS", "已达到尝试上限，请重新获取验证码")
            if not re.fullmatch(r"[0-9]{6}", code) or not secrets.compare_digest(self.digest(code), item.digest):
                item.attempts += 1
                raise ApiError(400, "INVALID_CODE", "邮箱或验证码有误")
            # 立刻作废，仍保留发信时间以执行重发冷却。
            item.digest = b""


def _owner(binding, create=False):
    if binding:
        return "bind:" + session["login_id"]
    if create and "registration_id" not in session:
        session["registration_id"] = secrets.token_urlsafe(24)
    if "registration_id" in session:
        return "register:" + session["registration_id"]
    return None


def send(email, *, binding=False):
    return current_app.extensions["student_mail"].send(email, _owner(binding, create=True))


def consume(email, code, *, binding=False):
    current_app.extensions["student_mail"].consume(email, _owner(binding), code)
