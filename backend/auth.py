"""账号、会话、校园邮箱注册及独立的课堂演示验证。"""

import re
import secrets
from dataclasses import dataclass
from threading import Lock
from time import monotonic, time

from flask import Blueprint, current_app, request, session
from pymysql.err import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from . import email_verification as mail, pilot, sysu_sso
from .common import ApiError, body, timestamp
from .db import get_db

auth_bp = Blueprint("auth", __name__)


def _check_suspension(row):
    if row["is_suspended"]:
        session.clear()
        raise ApiError(403, "ACCOUNT_SUSPENDED", "账号已被暂停使用，请联系集市管理员")


def current_user():
    """每次从数据库核对权限、认证状态和会话版本，改密后旧设备也要重新登录。"""
    user_id = session.get("user_id")
    if user_id is None:
        return None
    with get_db().cursor() as cursor:
        cursor.execute(
            """SELECT user_id, username, nickname, role, is_verified,
                      verification_method, verified_at, avatar_url, campus, bio,
                      is_suspended, session_version
               FROM users WHERE user_id = %s""",
            (user_id,),
        )
        user = cursor.fetchone()
    if user is None or not pilot.can_login(user):
        session.clear()
        return None
    if user["verification_method"] == "sso":
        issued = session.get("sysu_at")
        if (current_app.config.get("SYSU_SSO") != "enabled" or not isinstance(issued, (int, float))
                or not 0 <= time() - issued < sysu_sso.SESSION_SECONDS):
            session.clear()
            return None
    _check_suspension(user)
    del user["is_suspended"]
    if session.get("session_version") != user.pop("session_version"):
        session.clear()
        return None
    user["is_verified"] = bool(user["is_verified"])
    if pilot.enabled():
        user["is_test_account"] = pilot.is_trader(user)
        if user["is_test_account"] and "public_trials" in current_app.extensions:
            user["shared_trial"] = True
    user["demo_verification"] = current_app.config["DEMO_VERIFICATION"]
    user.update(mail.options())
    user.update(sysu_sso.options())
    user["verified_at"] = timestamp(user["verified_at"])
    return user


def require_user():
    user = current_user()
    if user is None:
        raise ApiError(401, "UNAUTHENTICATED", "请先登录")
    return user


def require_verified_student():
    user = require_user()
    if pilot.enabled():
        if pilot.can_trade(user):
            return user
        if not mail.enabled() or user["role"] == "admin":
            raise ApiError(403, "PILOT_TRADE_RESTRICTED", "请使用具备交易权限的普通账号")
    if not user["is_verified"]:
        raise ApiError(403, "STUDENT_VERIFICATION_REQUIRED", "请先完成学生认证")
    return user


def require_new_trade():
    """课堂演示通常只有一名可用管理员，须与新交易的买卖双方保持独立。"""
    user = require_verified_student()
    if user["demo_verification"] and user["role"] == "admin":
        raise ApiError(403, "DEMO_ADMIN_RESTRICTED", "演示管理员专用于管理和仲裁，请切换普通账号进行交易")
    return user


def require_admin():
    user = require_user()
    if user["role"] != "admin":
        raise ApiError(403, "ADMIN_REQUIRED", "仅管理员可执行此操作")
    return user


def _fields(*names):
    data = body()
    if set(data) != set(names) or any(not isinstance(v, str) for v in data.values()):
        raise ApiError(400, "INVALID_FIELDS", "请检查请求字段，所有字段均需使用字符串")
    try:
        for value in data.values():
            value.encode("utf-8")
    except UnicodeEncodeError:
        raise ApiError(400, "INVALID_FIELDS", "字段中含有无效字符") from None
    return data


def _name(value):
    value = value.strip()
    if not 1 <= len(value) <= 50 or not value.isprintable():
        raise ApiError(400, "INVALID_NAME", "用户名和昵称需为 1 至 50 个可显示字符")
    return value


def _validate_password(password):
    if not password.strip() or not 8 <= len(password) <= 128:
        raise ApiError(400, "INVALID_PASSWORD", "密码需为 8 至 128 个字符，不能全为空白")


def _open_session(row, *, sysu_login=False):
    session.clear()
    if sysu_login:
        session["sysu_at"] = time()
    session["user_id"] = row["user_id"]
    session["session_version"] = row["session_version"]
    session["login_id"] = secrets.token_urlsafe(16)
    return require_user()


def _guest_only():
    if current_user() is not None:
        raise ApiError(409, "ALREADY_LOGGED_IN", "请先退出当前账号，再注册新账号")


@auth_bp.post("/register/email/send")
def send_registration_code():
    if not mail.enabled():
        raise ApiError(403, "REGISTRATION_DISABLED", "未开放校园邮箱注册")
    _guest_only()
    return mail.send(mail.address(_fields("school_email")["school_email"]))


def _register_verified():
    _guest_only()
    data = _fields("username", "nickname", "password", "school_email", "code")
    username, nickname = _name(data["username"]), _name(data["nickname"])
    if pilot.reserved_username(username):
        raise ApiError(400, "INVALID_NAME", "demo_ 是测试账号保留前缀，请更换用户名")
    _validate_password(data["password"])
    email = mail.address(data["school_email"])
    with get_db().cursor() as cursor:
        # 先检查可修改的用户名，常见的重名不消耗验证码；并发由数据库唯一键裁决。
        cursor.execute("SELECT 1 FROM users WHERE username=%s", (username,))
        if cursor.fetchone():
            raise ApiError(409, "USERNAME_TAKEN", "用户名已被占用，请换一个")
        mail.consume(email, data["code"])
        try:
            cursor.execute(
                """INSERT INTO users (username,nickname,password_hash,school_email,
                                      is_verified,verification_method,verified_at)
                   VALUES (%s,%s,%s,%s,1,'email',NOW())""",
                (username, nickname, generate_password_hash(data["password"]), email),
            )
        except IntegrityError as exc:
            if exc.args[0] != 1062:
                raise
            if "uk_users_school_email" in str(exc):
                raise ApiError(409, "EMAIL_TAKEN", "该邮箱已绑定集市账号，请直接登录") from None
            raise ApiError(409, "USERNAME_TAKEN", "用户名已被占用，请更换后重新获取验证码") from None
        # 单条写入同时触发钱包开户。取得数据库生成的会话版本，沿用原登录逻辑。
        cursor.execute("SELECT user_id,session_version FROM users WHERE user_id=%s", (cursor.lastrowid,))
        row = cursor.fetchone()
    return _open_session(row), 201


@auth_bp.post("/register")
def register():
    if sysu_sso.options():
        raise ApiError(403, "REGISTRATION_DISABLED", "请通过中大统一认证首次登录创建账号")
    if mail.enabled():
        return _register_verified()
    if pilot.enabled():
        raise ApiError(403, "REGISTRATION_DISABLED", "课程试用期间仅限已有测试账号登录")
    data = _fields("username", "nickname", "password")
    username, nickname = _name(data["username"]), _name(data["nickname"])
    password = data["password"]
    _validate_password(password)

    # 新用户由数据库默认设为普通、未认证用户。004 中的触发器自动开户。
    password_hash = generate_password_hash(password)
    try:
        with get_db().cursor() as cursor:
            cursor.execute(
                "INSERT INTO users (username, nickname, password_hash) VALUES (%s, %s, %s)",
                (username, nickname, password_hash),
            )
            return {"user_id": cursor.lastrowid}, 201
    except IntegrityError as exc:
        if exc.args[0] == 1062:
            raise ApiError(409, "USERNAME_TAKEN", "用户名已被占用") from None
        raise


@auth_bp.post("/login")
def login():
    data = _fields("username", "password")
    if sysu_sso.options() and data["username"] not in {
            "demo_" + key for key in current_app.config.get("PILOT_IDS", {})}:
        raise ApiError(403, "SSO_REQUIRED", "请使用中大统一认证登录")
    with get_db().cursor() as cursor:
        cursor.execute(
            "SELECT user_id, username, role, password_hash, is_suspended, session_version, verification_method FROM users WHERE username = %s",
            (_name(data["username"]),),
        )
        row = cursor.fetchone()
    password = data["password"]
    if not (
        row
        and row["verification_method"] != "sso"
        and 1 <= len(password) <= 128
        and check_password_hash(row["password_hash"], password)
    ):
        raise ApiError(401, "INVALID_LOGIN", "用户名或密码有误")
    if not pilot.can_login(row):
        raise ApiError(403, "PILOT_ACCESS_DENIED", "课程试用期间仅限指定账号登录")
    _check_suspension(row)
    return _open_session(row)


@auth_bp.post("/logout")
def logout():
    session.clear()
    return {}


@auth_bp.get("/auth/options")
def auth_options():
    if sysu_sso.options():
        return {"demo": False, "pilot": pilot.enabled(), **sysu_sso.options()}
    if pilot.enabled():
        trials = pilot.public_trials() if request.args.get("include") == "public_trials" else {}
        return {"demo": False, "pilot": True, **mail.options(), **trials}
    return {"demo": bool(current_app.config["DEMO_VERIFICATION"]), **mail.options()}


@auth_bp.get("/me")
def me():
    return require_user()


@auth_bp.patch("/me")
def edit_profile():
    # 在路由内加载，避免商品模块与本模块在启动时相互导入。
    from .market.validation import CAMPUSES

    user = require_user()
    data = body()
    if not data or data.keys() - {"nickname", "campus", "bio"}:
        raise ApiError(400, "INVALID_FIELDS", "只允许修改昵称、校区和个人介绍")
    for field, value in data.items():
        if value is None and field != "nickname":
            continue
        if not isinstance(value, str):
            raise ApiError(400, "INVALID_FIELDS", "资料字段需要填写文字")
        data[field] = value.strip() or None
    if "nickname" in data:
        data["nickname"] = _name(data["nickname"] or "")
    if data.get("campus") and data["campus"] not in CAMPUSES:
        raise ApiError(400, "INVALID_CAMPUS", "请从列表选择校区")
    if data.get("bio"):
        bio = data["bio"].replace("\r\n", "\n")
        if len(bio) > 200 or not bio.replace("\n", "").isprintable():
            raise ApiError(400, "INVALID_BIO", "个人介绍最多 200 字，请使用可显示字符")
        data["bio"] = bio

    # 只生成白名单内的列名，省略的字段保留原值。
    changes = ", ".join(f"{field} = %s" for field in data)
    with get_db().cursor() as cursor:
        cursor.execute(
            f"""UPDATE users SET {changes}
                WHERE user_id = %s AND session_version = %s AND is_suspended = 0""",
            [*data.values(), user["user_id"], session["session_version"]],
        )
    return require_user()


@auth_bp.post("/me/password")
def change_password():
    user = require_user()
    if user.get("shared_trial"):
        raise ApiError(403, "SHARED_TRIAL", "共享内测账号不能自行修改密码")
    if user["verification_method"] == "sso":
        raise ApiError(403, "SSO_REQUIRED", "统一认证账号请通过学校管理密码")
    user_id = user["user_id"]
    data = _fields("old_password", "new_password")
    old, new = data["old_password"], data["new_password"]
    _validate_password(new)
    with get_db().cursor() as cursor:
        cursor.execute("SELECT password_hash FROM users WHERE user_id = %s", (user_id,))
        row = cursor.fetchone()
        if not row or not 1 <= len(old) <= 128 or not check_password_hash(row["password_hash"], old):
            raise ApiError(400, "INCORRECT_PASSWORD", "当前密码有误")
        if old == new:
            raise ApiError(400, "PASSWORD_UNCHANGED", "请使用不同的新密码")
        # 版本条件确保两台设备同时改密时，只有第一个请求能成功。
        cursor.execute(
            """UPDATE users SET password_hash = %s, session_version = session_version + 1
               WHERE user_id = %s AND session_version = %s AND is_suspended = 0""",
            (generate_password_hash(new), user_id, session["session_version"]),
        )
        if cursor.rowcount != 1:
            session.clear()
            raise ApiError(401, "SESSION_EXPIRED", "登录状态已改变，请重新登录")
    session.clear()
    with _lock:
        current_app.extensions.get("campus_codes", {}).pop(user_id, None)
    return {"login_required": True}


# 课堂专用。只接受虚构邮箱，演示码仅出现在后端终端，进程重启后失效。
_LIFETIME = 300
_RESEND_AFTER = 60
_MAX_ATTEMPTS = 5
_lock = Lock()


@dataclass
class _Challenge:
    login_id: str
    email: str
    code: str
    issued: float
    attempts: int = 0


def _new_code():
    return f"{secrets.randbelow(1_000_000):06d}"


def _verification_target(*extra):
    user = require_user()
    if mail.enabled():
        if user["role"] != "user" or user.get("is_test_account"):
            raise ApiError(403, "VERIFICATION_DISABLED", "仅普通集市账号可绑定校园邮箱")
        if user["is_verified"]:
            raise ApiError(409, "ALREADY_VERIFIED", "账号已通过认证")
        data = _fields("school_email", *extra)
        return user["user_id"], mail.address(data["school_email"]), data.get("code")
    if pilot.enabled() or current_app.config.get("DEMO_VERIFICATION") is not True:
        raise ApiError(403, "VERIFICATION_DISABLED", "当前未开放演示认证")
    if user["is_verified"]:
        raise ApiError(409, "ALREADY_VERIFIED", "当前账号已通过认证")
    data = _fields("school_email", *extra)
    email = data["school_email"].strip().lower()
    pattern = r"[a-z0-9_+-]+(?:\.[a-z0-9_+-]+)*@campus\.example"
    if len(email) > 100 or not re.fullmatch(pattern, email):
        raise ApiError(400, "INVALID_EMAIL", "演示请使用虚构邮箱，如 lin@campus.example")
    return user["user_id"], email, data.get("code")


@auth_bp.post("/verification/email/send")
def send_code():
    user_id, email, _ = _verification_target()
    if mail.enabled():
        return mail.send(email, binding=True)
    with _lock:
        now = monotonic()
        pending = current_app.extensions.setdefault("campus_codes", {})
        for key in [key for key, item in pending.items() if now - item.issued >= _LIFETIME]:
            del pending[key]
        previous = pending.get(user_id)
        if previous and now - previous.issued < _RESEND_AFTER:
            raise ApiError(429, "RESEND_TOO_SOON", "请在上次发送 60 秒后再试")
        code = _new_code()
        pending[user_id] = _Challenge(session["login_id"], email, code, now)
    print(f"[课堂演示] 用户 #{user_id}  {email}  验证码 {code}（5 分钟内有效）", flush=True)
    return {"sent": True}


@auth_bp.post("/verification/email/confirm")
def confirm_code():
    user_id, email, code = _verification_target("code")
    if mail.enabled():
        mail.consume(email, code, binding=True)
    else:
        _consume_demo_code(user_id, email, code)
    return _bind_email(user_id, email)


def _consume_demo_code(user_id, email, code):
    with _lock:
        pending = current_app.extensions.setdefault("campus_codes", {})
        item = pending.get(user_id)
        if (
            item is None
            or item.login_id != session.get("login_id")
            or monotonic() - item.issued >= _LIFETIME
        ):
            raise ApiError(400, "INVALID_CODE", "请在当前登录会话重新获取验证码")
        if item.attempts >= _MAX_ATTEMPTS:
            raise ApiError(429, "TOO_MANY_ATTEMPTS", "已达到尝试上限，请重新获取验证码")
        if email != item.email or not code.isascii() or not secrets.compare_digest(code, item.code):
            item.attempts += 1
            raise ApiError(400, "INVALID_CODE", "邮箱或验证码有误")
        # 只允许一个请求使用本次验证码。由唯一索引裁决不同用户并发绑定同一邮箱。
        del pending[user_id]


def _bind_email(user_id, email):
    try:
        with get_db().cursor() as cursor:
            cursor.execute(
                """UPDATE users SET school_email = %s, is_verified = 1,
                          verification_method = 'email', verified_at = NOW()
                   WHERE user_id = %s AND is_verified = 0
                     AND is_suspended = 0 AND session_version = %s""",
                (email, user_id, session["session_version"]),
            )
            if cursor.rowcount != 1:
                raise ApiError(409, "ALREADY_VERIFIED", "账号状态已改变，请刷新后重试")
    except IntegrityError as exc:
        if exc.args[0] == 1062:
            raise ApiError(409, "EMAIL_TAKEN", "该邮箱已被其他账号绑定") from None
        raise
    return require_user()
