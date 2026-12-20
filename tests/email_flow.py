"""隔离 MySQL 上的校园邮箱注册验收。邮件仅送到本进程的测试收件箱。"""

import re
from decimal import Decimal
from secrets import token_hex, token_urlsafe
from smtplib import SMTPException
from unittest.mock import patch

from flask import current_app
from werkzeug.security import generate_password_hash

from backend.db import get_db
from backend.pilot import validate_ids


def capture(email, code):
    """构建测试应用时传入 EMAIL_SENDER=capture，不连接外部邮件服务。"""
    box = current_app.extensions["test_mailbox"]
    box.append((email, code))
    if current_app.config.get("TEST_MAIL_FAIL"):
        raise SMTPException("simulated mail failure")


def verify(app, ids, passwords):
    """在已调用 course_setup.provision 的隔离库中运行，返回经检查的 HTTP 请求数。"""
    cfg = app.config
    if not (app.testing is True and cfg.get("ISOLATED_TEST_DB") is True
            and cfg.get("DB_NAME") == "campus_market" and cfg.get("PILOT_IDS") == validate_ids(ids)
            and cfg.get("EMAIL_REGISTRATION") is True and cfg.get("EMAIL_SENDER") is capture
            and cfg.get("DEMO_VERIFICATION") is False and set(passwords) == set(ids)):
        raise RuntimeError("仅允许在已配置测试发信器及课程账号的隔离实例中执行")
    box = app.extensions["test_mailbox"] = []
    count = 0

    def check(condition, step):
        if not condition:
            raise AssertionError(f"邮箱验收第 {count} 次请求：{step}")

    def api(client, path, data=None, status=200, code=None):
        nonlocal count
        count += 1
        method = "GET" if data is None else "POST"
        response = client.open("/api" + path, method=method, json=data, base_url="https://localhost",
                               headers={"Origin": "https://localhost"})
        result = response.get_json(silent=True)
        check(isinstance(result, dict), f"{method} {path} 应返回 JSON 对象")
        check(response.status_code == status, f"{method} {path} 预期 HTTP {status}，实际 {response.status_code}")
        if code:
            check(result.get("code") == code, f"{path} 错误码应为 {code}")
        return result

    guest = app.test_client()
    opts = api(guest, "/auth/options")
    check(opts["email_registration"] and opts["pilot"] and not opts["demo"], "注册与内测同时启用")
    check(opts["email_domains"] == list(cfg["EMAIL_DOMAINS"]), "可用域名来自服务端")
    suffix = "@" + opts["email_domains"][0]
    send_path = "/register/email/send"
    tag = token_hex(5)
    email = "buyer" + tag + suffix
    login = {"username": "student_" + tag, "password": token_urlsafe(18)}
    form = {**login, "nickname": "教材买家"}

    def send(client, address, path=send_path):
        before = len(box)
        reply = api(client, path, {"school_email": address})
        check(reply == {"sent": True, "retry_after": 60, "expires_in": 300}, "发送回执不含验证码")
        check(len(box) == before + 1 and box[-1][0] == address.strip().lower(), "投递到规范化邮箱")
        check(re.fullmatch(r"[0-9]{6}", box[-1][1]), "验证码为六位数字")
        return {"school_email": address.strip().lower(), "code": box[-1][1]}

    def accounts():
        with app.app_context(), get_db().cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM users")
            return cur.fetchone()["n"]

    before = accounts()
    api(guest, "/register", form, 400)
    for invalid in ("incorrect", "staff@mail.sysu.edu.cn", "student@campus.example", email + ".example",
                    "student+alias" + suffix,
                    "two..dots" + suffix, "x" * 65 + suffix):
        api(guest, send_path, {"school_email": invalid}, 400)
    check(not box, "非法邮箱不得投递")

    buyer = app.test_client()
    with patch("backend.email_verification.monotonic", return_value=1000.0) as clock:
        with patch.dict(app.config, TEST_MAIL_FAIL=True):
            api(buyer, send_path, {"school_email": email}, 503, "MAIL_UNAVAILABLE")
        api(buyer, "/register", {**form, "school_email": email, "code": box[-1][1]}, 400)
        proof = send(buyer, email.upper())
        api(guest, send_path, {"school_email": email}, 429)
        check(len(box) == 2, "发送失败能重试，发送成功后跨会话阻止立即重发")
        api(guest, "/register", {**form, **proof}, 400)
        api(buyer, "/register", {**form, **proof, "school_email": "other" + suffix}, 400)
        api(buyer, "/register", {**form, **proof, "role": "admin"}, 400)
        api(buyer, "/register", {**form, **proof, "username": "demo_" + tag}, 400)
        api(buyer, "/me", status=401)
        check(accounts() == before, "验证完成之前不占用户名或创建用户")

        registered = api(buyer, "/register", {**form, **proof}, 201)
        check(registered == api(buyer, "/me"), "注册成功自动登录")
        check(registered["is_verified"] and registered["verification_method"] == "email"
              and registered["verified_at"] and registered["role"] == "user"
              and not registered["is_test_account"], "邮箱认证用户的身份及角色")
        check(api(buyer, "/wallet")["available_balance"] == "0.00", "触发器开通零余额钱包")
        api(buyer, "/admin/users", status=403, code="ADMIN_REQUIRED")
        api(buyer, "/logout", {})
        api(buyer, "/register", {**form, **proof, "username": "again_" + tag}, 400)
        check(api(buyer, "/login", login)["user_id"] == registered["user_id"], "后续可凭集市密码登录")
        clock.return_value += 61
        duplicate = send(guest, email)
        api(guest, "/register", {**form, **duplicate}, 409, "USERNAME_TAKEN")
        api(guest, "/register", {**form, **duplicate, "username": "other_" + tag}, 409, "EMAIL_TAKEN")
        api(guest, "/me", status=401)

        waiting = app.test_client()
        retry = {**form, "username": "retry_" + tag}
        address = "expired" + tag + suffix
        with patch("backend.email_verification.secrets.randbelow", side_effect=(7, 8)):
            previous = send(waiting, address)
            clock.return_value += 61
            expired = send(waiting, address)
        api(waiting, "/register", {**retry, **previous}, 400, "INVALID_CODE")
        clock.return_value += 301
        api(waiting, "/register", {**retry, **expired}, 400, "INVALID_CODE")
        attempt = send(waiting, "retry" + tag + suffix)
        wrong = "000000" if attempt["code"] != "000000" else "111111"
        for _ in range(5):
            api(waiting, "/register", {**retry, **attempt, "code": wrong}, 400)
        api(waiting, "/register", {**retry, **attempt}, 429)
        check(accounts() == before + 1, "重复、过期或达到错误上限时不增加用户")

    # 模拟升级前注册的未认证普通用户。
    legacy = {"username": "old_" + tag, "password": token_urlsafe(18)}
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("INSERT INTO users(username,nickname,password_hash) VALUES(%s,%s,%s)",
                    (legacy["username"], "教材卖家", generate_password_hash(legacy["password"])))
        seller_id = cur.lastrowid
    seller = app.test_client()
    check(not api(seller, "/login", legacy)["is_verified"], "旧账号可登录补认证")
    product = {"title": "课程教材", "price": "10.00", "description": "图书馆自提",
               "category_id": api(guest, "/categories")["items"][0]["category_id"]}
    api(guest, "/products", product, 401)
    api(seller, "/products", product, 403, "STUDENT_VERIFICATION_REQUIRED")
    api(seller, "/wallet", status=403, code="STUDENT_VERIFICATION_REQUIRED")
    bound = send(seller, "seller" + tag + suffix, "/verification/email/send")
    verified = api(seller, "/verification/email/confirm", bound)
    check(verified["is_verified"] and verified["verification_method"] == "email"
          and verified["user_id"] == seller_id, "旧账号绑定邮箱并保持原身份")
    pid = api(seller, "/products", product, 201)["product_id"]
    detail = api(guest, f"/products/{pid}")
    check(detail["seller_id"] == seller_id and bound["school_email"] not in str(detail)
          and legacy["username"] not in str(detail), "访客能看商品，不公开卖家的登录名和邮箱")

    pilots = {}
    for key in ("admin", "buyer", "seller"):
        pilots[key] = app.test_client()
        user = api(pilots[key], "/login", {"username": "demo_" + key, "password": passwords[key]})
        check(user["user_id"] == ids[key] and not user["is_verified"]
              and user["is_test_account"] == (key != "admin"), "原有内测身份不变")
        api(pilots[key], "/verification/email/send", {"school_email": key + tag + suffix}, 403)
    api(pilots["admin"], "/products", product, 403, "PILOT_TRADE_RESTRICTED")
    admin_rows = api(pilots["admin"], f"/admin/users?user_id={registered['user_id']}")["items"]
    check(len(admin_rows) == 1 and admin_rows[0]["verification_method"] == "email"
          and "school_email" not in admin_rows[0], "管理页只展示认证方式")
    samples = api(guest, "/products?q=【样例】&sort=price_desc")["items"]
    sample = next(p for p in samples if p["seller_id"] == ids["seller"] and Decimal(p["price"]) > 0)
    credit = Decimal(sample["price"]) + Decimal(product["price"])
    topup = {"user_id": registered["user_id"], "amount": f"{credit:.2f}", "request_key": "email-topup-" + tag}
    api(pilots["admin"], "/admin/recharge", topup)
    for item, owner in ((detail, seller), (sample, pilots["seller"])):
        check(api(buyer, f"/products/{item['product_id']}")["can_purchase"], "已验证用户可购买")
        order = api(buyer, "/orders", {"product_id": item["product_id"], "expected_price": item["price"],
                                       "request_key": "email-" + token_hex(10)})
        check(order["payment_status"] == "held", "下单成功冻结余额")
        path = f"/orders/{order['order_id']}"
        api(owner, path + "/deliver", {})
        check(api(buyer, path + "/complete", {})["payment_status"] == "settled", "确认收货结算成功")
    check(api(seller, "/wallet")["available_balance"] == product["price"], "已认证卖家到账")
    wallet = api(buyer, "/wallet")
    check(wallet["available_balance"] == wallet["frozen_balance"] == "0.00", "两笔订单金额正确")
    return count
