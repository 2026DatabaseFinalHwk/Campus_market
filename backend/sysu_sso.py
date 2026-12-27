"""中大统一认证 OAuth 2.0 授权码流程。集市不收集学校密码，也不保存校方令牌。"""
from base64 import urlsafe_b64encode
from collections import OrderedDict
from dataclasses import dataclass, field
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import ssl
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit

from flask import Blueprint, current_app, redirect, request, session
from pymysql.err import IntegrityError
from werkzeug.security import generate_password_hash

from .common import ApiError
from .db import get_db


sysu_bp = Blueprint("sysu", __name__)
CALLBACK = "/api/auth/sysu/callback"
LOGIN = "/api/auth/sysu/login"
SSO_HOSTS = {"production": "cas.sysu.edu.cn", "test": "iamssso.sysu.edu.cn"}
OAUTH = "/esc-sso/oauth2.0/"
RETURN_PAGE = re.compile(r"/(?:index\.html|market/(?:mine|product|edit|favorites|verify|profile|inbox)\.html"
                         r"|trade/(?:checkout|order|orders|wallet|admin-recharge|admin-statistics|report|cases|admin)\.html)?")
SESSION_SECONDS = 8 * 3600
FLOW_SECONDS = 300


class SSOError(Exception):
    """仅用固定的本站状态码标记认证失败原因。"""


def _required_string(value, maximum=256):
    return (isinstance(value, str) and 0 < len(value) <= maximum
            and value == value.strip() and value.isprintable())


@dataclass(frozen=True)
class Provider:
    client_id: str
    client_secret: str = field(repr=False)
    callback_url: str
    identity: str
    status: str
    environment: str

    def __post_init__(self):
        if self.environment not in SSO_HOSTS or not all(_required_string(v, 1024) for v in (
                self.client_id, self.client_secret, self.callback_url, self.identity, self.status)):
            raise ValueError("统一认证配置不完整")
        url = urlsplit(self.callback_url)
        if (not url.hostname or self.callback_url != f"https://{url.hostname}{CALLBACK}"
                or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", url.hostname)):
            raise ValueError("请配置已登记的 HTTPS 域名和固定回调路径 " + CALLBACK)

    @property
    def origin(self):
        return self.callback_url[:-len(CALLBACK)]

    def authorize(self, state, challenge):
        query = urlencode(dict(client_id=self.client_id, response_type="code",
                               redirect_uri=self.callback_url, state=state,
                               code_challenge=challenge, code_challenge_method="S256"))
        return f"https://{SSO_HOSTS[self.environment]}{OAUTH}authorize?{query}"

    def _fetch(self, path, *, form=None, bearer=None):
        # 固定的校方主机，不跟随跳转。校方错误正文也不进入异常和日志。
        conn = HTTPSConnection(SSO_HOSTS[self.environment], timeout=8,
                               context=ssl.create_default_context())
        headers = {"Accept": "application/json"}
        try:
            if form is not None:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                conn.request("POST", OAUTH + path, urlencode(form), headers)
            else:
                headers["Authorization"] = "Bearer " + bearer
                conn.request("GET", OAUTH + path, headers=headers)
            response = conn.getresponse()
            if response.status != 200:
                raise SSOError("unavailable" if response.status >= 500 else "failed")
            raw = response.read(65537)
            if len(raw) > 65536:
                raise SSOError("failed")
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict) or "error" in payload:
                raise SSOError("failed")
            return payload
        except (OSError, HTTPException, ValueError, RecursionError):
            raise SSOError("unavailable") from None
        finally:
            conn.close()

    def profile(self, code, verifier):
        data = self._fetch("accessToken", form={
            "grant_type": "authorization_code", "client_id": self.client_id,
            "client_secret": self.client_secret, "code": code, "code_verifier": verifier,
            "redirect_uri": self.callback_url,
        })
        token = data.get("access_token")
        if (not _required_string(token, 8192) or not token.isascii()
                or str(data.get("token_type", "")).lower() != "bearer"):
            raise SSOError("failed")
        return self._fetch("profile", bearer=token)

    @staticmethod
    def missing_fields(data):
        """只返回不可用的字段名。空值、多值及未知格式均不能作为单一身份凭据。"""
        obj = data if isinstance(data, dict) else {}
        attrs = obj.get("attributes")
        if not isinstance(attrs, dict):
            attrs = {}
        absent = [] if _required_string(obj.get("id")) else ["NetID"]
        for key in ("campusId", "identity", "umsStatus"):
            value = _single(attrs.get(key))
            if not _required_string(value, 1024) or (key == "campusId" and not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", value)):
                absent.append(key)
        return absent

    def student_id(self, data):
        if self.missing_fields(data):
            raise SSOError("incomplete")
        attrs = data["attributes"]
        if _single(attrs["identity"]) != self.identity or _single(attrs["umsStatus"]) != self.status:
            raise SSOError("ineligible")
        return _single(attrs["campusId"])


def _single(value):
    return value[0] if isinstance(value, list) and len(value) == 1 else value


def settings():
    mode = os.environ.get("CM_SYSU_SSO")
    if mode is None:
        return {}
    if mode == "pending":
        return {"SYSU_SSO": mode}
    if mode != "enabled":
        raise ValueError("CM_SYSU_SSO 仅允许 pending 或 enabled")
    try:
        if os.environ.get("CREDENTIALS_DIRECTORY"):
            path = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "campus-sysu.json"
        else:
            path = Path(os.environ["CM_SYSU_FILE"])
        provider = Provider(**json.loads(path.read_text(encoding="utf-8-sig")))
    except (KeyError, OSError, ValueError, TypeError):
        raise ValueError("请核对统一认证凭据与回调配置，未启动服务") from None
    return {"SYSU_SSO": mode, "SYSU_PROVIDER": provider}


@dataclass(frozen=True)
class Flow:
    owner: str
    destination: str
    verifier: str = field(repr=False)
    expires: float = field(default_factory=lambda: monotonic() + FLOW_SECONDS)


class LoginFlows:
    """每个浏览器同时保留一次短时登录。单进程多线程，重启需重新发起认证。"""
    def __init__(self):
        self.pending = OrderedDict()
        self.lock = Lock()

    def begin(self, destination):
        state = secrets.token_urlsafe(32)
        flow = Flow(secrets.token_urlsafe(32), destination, secrets.token_urlsafe(48))
        with self.lock:
            now = monotonic()
            while self.pending and (len(self.pending) >= 1024 or next(iter(self.pending.values())).expires <= now):
                self.pending.popitem(last=False)
            self.pending[state] = flow
        session["sysu_browser"] = flow.owner
        challenge = urlsafe_b64encode(sha256(flow.verifier.encode("ascii")).digest()).rstrip(b"=").decode()
        return state, challenge

    def consume(self, state):
        with self.lock:
            flow = self.pending.get(state)
            if not flow or not secrets.compare_digest(flow.owner, session.get("sysu_browser", "")):
                raise SSOError("expired")
            del self.pending[state]
        session.pop("sysu_browser", None)
        if monotonic() >= flow.expires:
            raise SSOError("expired")
        return flow


def init_app(app):
    mode = app.config.get("SYSU_SSO")
    if mode is None:
        return
    if mode not in ("pending", "enabled") or app.config["DEMO_VERIFICATION"] or app.config["EMAIL_REGISTRATION"]:
        raise ValueError("统一认证、演示库和校园邮箱注册必须分开启用")
    if mode == "enabled":
        provider = app.config.get("SYSU_PROVIDER")
        if not isinstance(provider, Provider):
            raise ValueError("统一认证参数缺失")
        if provider.environment == "test" and not app.config.get("ISOLATED_TEST_DB"):
            raise ValueError("校内测试环境须使用独立测试实例")
        app.extensions["sysu_flows"] = LoginFlows()
    app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
    app.register_blueprint(sysu_bp)


def options():
    mode = current_app.config.get("SYSU_SSO")
    return {"sysu_sso": mode} if mode else {}


def _destination(raw):
    if not raw or len(raw) > 1200 or not raw.startswith("/") or raw.startswith("//") or "\\" in raw or not raw.isprintable():
        return "/"
    url = urlsplit(raw)
    if not RETURN_PAGE.fullmatch(url.path) or url.netloc or url.scheme:
        return "/"
    return raw


def _student_account(number):
    # 只使用经校方验证的学工号唯一键。登录名使用随机值，不关联旧账号或公开校方标识。
    query = """SELECT user_id,username,role,is_verified,verification_method,student_id,
                      is_suspended,session_version FROM users WHERE student_id=%s"""
    with get_db().cursor() as cur:
        cur.execute(query, (number,))
        row = cur.fetchone()
        if not row:
            tag = secrets.token_hex(12)
            try:
                cur.execute("""INSERT INTO users (username,nickname,password_hash,student_id,
                               is_verified,verification_method,verified_at)
                               VALUES (%s,%s,%s,%s,1,'sso',NOW())""",
                            ("sysu_" + tag, "同学" + tag[:6], generate_password_hash(secrets.token_urlsafe(48)), number))
            except IntegrityError as exc:
                # 并发首次登录时只读回由同一学工号创建的记录。
                if exc.args[0] != 1062:
                    raise
            cur.execute(query, (number,))
            row = cur.fetchone()
        if (not row or row["role"] != "user" or row["verification_method"] != "sso"
                or not row["is_verified"] or row["student_id"] != number
                or row["user_id"] in current_app.config.get("PILOT_IDS", {}).values()):
            raise SSOError("conflict")
        if row["is_suspended"]:
            raise SSOError("suspended")
        return row


def _error(reason, target="/"):
    query = urlencode({"sso_error": reason, "return_to": target})
    return redirect("/market/login.html?" + query, code=303)


@sysu_bp.after_request
def _privacy(response):
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@sysu_bp.get(LOGIN)
def start():
    from .auth import current_user

    target = _destination(request.args.get("return_to"))
    if current_app.config["SYSU_SSO"] != "enabled":
        return _error("unavailable", target)
    provider = current_app.config["SYSU_PROVIDER"]
    if request.host_url.rstrip("/") != provider.origin:
        return redirect(provider.origin + LOGIN + "?" + urlencode({"return_to": target}), code=303)
    if current_user():
        return redirect(target, code=303)
    state, challenge = current_app.extensions["sysu_flows"].begin(target)
    return redirect(provider.authorize(state, challenge), code=302)


def consume_callback(provider, flows):
    if (request.method != "GET" or request.base_url != provider.callback_url
            or len(request.args.getlist("state")) != 1):
        raise SSOError("expired")
    return flows.consume(request.args["state"])


def exchange_profile(provider, flow):
    if "error" in request.args:
        raise SSOError("denied")
    codes = request.args.getlist("code")
    if len(codes) != 1 or not _required_string(codes[0], 4096):
        raise SSOError("failed")
    return provider.profile(codes[0], flow.verifier)


@sysu_bp.get(CALLBACK)
def callback():
    from .auth import _open_session

    if current_app.config["SYSU_SSO"] != "enabled":
        return _error("unavailable")
    provider = current_app.config["SYSU_PROVIDER"]
    target = "/"
    try:
        flow = consume_callback(provider, current_app.extensions["sysu_flows"])
        target = flow.destination
        data = exchange_profile(provider, flow)
        account = _student_account(provider.student_id(data))
        _open_session(account, sysu_login=True)
    except SSOError as exc:
        return _error(str(exc), target)
    except ApiError as exc:
        return _error("suspended" if exc.code == "ACCOUNT_SUSPENDED" else "failed", target)
    except Exception as exc:
        current_app.logger.warning("统一认证服务暂不可用 (%s)", type(exc).__name__)
        return _error("unavailable", target)
    return redirect(target, code=303)
