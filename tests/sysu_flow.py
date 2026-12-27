"""中大统一认证集成测试。仅使用隔离库和本地模拟的校方资料，不访问外部认证站点。"""

from decimal import Decimal
from secrets import randbelow, token_hex, token_urlsafe
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from werkzeug.security import generate_password_hash

from backend.app import create_app
from backend.db import get_db
from backend.pilot import validate_ids
from backend.sysu_sso import Provider

ORIGIN = "https://market.example.test"
LOGIN = "/api/auth/sysu/login"
CALLBACK = "/api/auth/sysu/callback"
DESTINATION = "/market/profile.html"


def verify(config, ids, passwords):
    """接在 course_flow.verify 后运行。返回实际检查过的 HTTP 请求数。"""
    if not (config.get("TESTING") is True and config.get("ISOLATED_TEST_DB") is True
            and config.get("DB_NAME") == "campus_market" and config.get("PILOT_IDS") == validate_ids(ids)
            and config.get("SESSION_COOKIE_SECURE") is True and config.get("SECRET_KEY")
            and not config.get("EMAIL_REGISTRATION") and not config.get("DEMO_VERIFICATION")
            and set(passwords) == set(ids)):
        raise RuntimeError("只允许在独立测试实例中验收内测账号与统一认证")
    provider = Provider(client_id="market-test", client_secret=token_urlsafe(32),
                        callback_url=ORIGIN + CALLBACK, identity="学生", status="在读",
                        environment="production")
    with patch.object(Provider, "profile") as profile:
        pending = create_app(dict(config, SYSU_SSO="pending"))
        enabled = create_app(dict(config, SYSU_SSO="enabled", SYSU_PROVIDER=provider))
        return _run(pending, enabled, profile, ids, passwords)


def _run(pending, app, profile, ids, passwords):
    count = 0
    tag = token_hex(5)
    netid = "test" + tag
    attrs = {"campusId": str(30000000 + randbelow(10_000_000)), "identity": "学生", "umsStatus": "在读"}
    verified = {"id": netid, "attributes": attrs}

    def check(condition, step):
        if not condition:
            raise AssertionError(f"中大统一认证第 {count} 次请求：{step}")

    def send(client, path, data=None, **kwargs):
        nonlocal count
        count += 1
        return client.open(path, method="GET" if data is None else "POST", json=data,
                           base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False, **kwargs)

    def api(client, path, data=None, status=200):
        response = send(client, "/api" + path, data)
        check(response.status_code == status, f"{path} 预期 {status}，实际 {response.status_code}")
        result = response.get_json(silent=True)
        check(isinstance(result, dict), f"{path} 应返回 JSON 对象")
        return result

    def accounts():
        with app.app_context(), get_db().cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM users")
            return cur.fetchone()["n"]

    def begin(client):
        response = send(client, LOGIN, query_string={"return_to": DESTINATION})
        dest = urlsplit(response.location or "")
        params = parse_qs(dest.query)
        check(response.status_code == 302 and dest.scheme == "https" and dest.hostname == "cas.sysu.edu.cn"
              and dest.path == "/esc-sso/oauth2.0/authorize", "跳转中大统一认证页面")
        check(params.get("response_type") == ["code"] and params.get("client_id") == ["market-test"]
              and params.get("redirect_uri") == [ORIGIN + CALLBACK] and params.get("state")
              and "client_secret" not in params, "校方授权参数与登记回调地址")
        return params["state"][0]

    def redirected(response, error=None):
        dest = urlsplit(response.location or "")
        check(response.status_code == 303 and (not dest.netloc or dest.netloc == urlsplit(ORIGIN).netloc),
              "认证后返回集市")
        params = parse_qs(dest.query)
        check("code" not in params and "state" not in params, "返回页面不携带授权信息")
        if error:
            check(dest.path == "/market/login.html" and params.get("sso_error") == [error],
                  f"回到登录页并提示 {error}")
        else:
            check(dest.path == DESTINATION, "返回发起登录前的页面")

    def authenticate(client, record, error=None):
        state = begin(client)
        profile.reset_mock()
        profile.return_value = record
        response = send(client, CALLBACK, query_string={"state": state, "code": token_urlsafe(24)})
        redirected(response, error)
        profile.assert_called_once()
        return api(client, "/me", status=401 if error else 200)

    before = accounts()
    for site, mode in ((pending, "pending"), (app, "enabled")):
        guest = site.test_client()
        opts = api(guest, "/auth/options")
        check(opts.get("sysu_sso") == mode and opts["pilot"] and not opts["demo"]
              and not opts.get("email_registration"), "登录方式互斥")
        check(api(guest, "/products")["total"] > 0, "游客可以浏览")
        for endpoint in ("/products", "/orders"):
            api(guest, endpoint, {}, 401)
        for endpoint in ("/register", "/register/email/send"):
            api(guest, endpoint, {}, 403)
        if mode == "pending":
            response = send(guest, LOGIN)
            if response.status_code != 503:
                redirected(response, "unavailable")
            api(guest, "/me", status=401)
            profile.assert_not_called()
        pilots = {}
        for key in ids:
            client = pilots[key] = site.test_client()
            user = api(client, "/login", {"username": "demo_" + key, "password": passwords[key]})
            check(user["user_id"] == ids[key] and user["sysu_sso"] == mode and not user["is_verified"]
                  and user["is_test_account"] == (key != "admin"), "内测账号保留原权限")
        api(pilots["admin"], "/products", {}, 403)
        api(pilots["admin"], "/admin/users")
        api(pilots["buyer"], "/wallet")

    denied = app.test_client()
    state = begin(denied)
    redirected(send(denied, CALLBACK, query_string={"state": state, "error": "access_denied"}), "denied")
    # 登录已取消，原流程不能继续。确认不会向校方请求资料。
    redirected(send(denied, CALLBACK, query_string={"state": state, "code": token_urlsafe(24)}), "expired")
    api(denied, "/me", status=401)
    profile.assert_not_called()
    authenticate(app.test_client(), {"id": netid, "attributes": {}}, "incomplete")
    for detail in (dict(attrs, identity="教职工"), dict(attrs, umsStatus="已离校")):
        authenticate(app.test_client(), {"id": netid, "attributes": detail}, "ineligible")
    check(accounts() == before, "取消登录、缺少资料和身份不符均不建号")

    # 旧账号即使登录名碰巧和学校返回的 NetID 相同，也不应被接管或获得统一认证。
    legacy = {"username": netid, "password": token_urlsafe(24)}
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("INSERT INTO users(username,nickname,password_hash) VALUES(%s,%s,%s)",
                    (netid, "同名旧用户", generate_password_hash(legacy["password"])))
        legacy_id = cur.lastrowid
    api(guest, "/login", legacy, 403)
    student = app.test_client()
    user = authenticate(student, verified)
    uid = user["user_id"]
    check(uid != legacy_id and uid not in ids.values() and user["role"] == "user"
          and user["is_verified"] and not user["is_test_account"] and user["verification_method"] == "sso"
          and user["sysu_sso"] == "enabled" and user["verified_at"], "统一认证首次登录独立建号")
    check(netid not in str(user) and attrs["campusId"] not in str(user), "个人接口不返回学校标识")
    check(api(student, "/wallet")["available_balance"] == "0.00", "自动创建零余额钱包")
    api(student, "/admin/users", status=403)
    api(student, "/me/password", {"old_password": token_hex(8), "new_password": token_hex(8)}, 403)
    api(student, "/logout", {})
    check(authenticate(student, verified)["user_id"] == uid and accounts() == before + 2, "再次登录复用原账号")
    published = api(student, "/products", {"title": "教材", "description": "图书馆当面交付", "price": "8.00",
                    "category_id": api(guest, "/categories")["items"][0]["category_id"]}, 201)
    detail = api(guest, f"/products/{published['product_id']}")
    check(detail["seller_id"] == uid and netid not in str(detail) and attrs["campusId"] not in str(detail),
          "商品页公开信息不含学校标识")
    sample = next(p for p in api(guest, "/products?q=【样例】&sort=price_desc")["items"]
                  if p["seller_id"] == ids["seller"] and Decimal(p["price"]) > 0)
    admin = pilots["admin"]
    api(admin, "/admin/recharge", {"user_id": uid, "amount": sample["price"], "request_key": "credit-" + tag})
    order = api(student, "/orders", {"product_id": sample["product_id"], "expected_price": sample["price"],
                                     "request_key": "purchase-" + tag})
    check(order["payment_status"] == "held", "认证用户购买测试卖家的样例")
    path = f"/orders/{order['order_id']}"
    api(pilots["seller"], path + "/deliver", {})
    check(api(student, path + "/complete", {})["payment_status"] == "settled", "样例交易结算")
    api(admin, f"/admin/users/{uid}/suspend", {"reason": "课程停用测试"})
    api(student, "/me", status=403)
    authenticate(app.test_client(), verified, "suspended")
    api(admin, f"/admin/users/{uid}/resume", {"reason": "课程恢复测试"})
    check(authenticate(student, verified)["user_id"] == uid and accounts() == before + 2, "恢复后仍为原账号")
    return count
