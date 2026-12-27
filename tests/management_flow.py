"""由 verify_backend.py 在随机隔离库中运行。每次创建独立的管理测试数据。"""
import re
from secrets import token_hex, token_urlsafe
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from backend.db import get_db


def verify(app):
    db_name = app.config.get("DB_NAME", "")
    if not (app.testing and app.config.get("ISOLATED_TEST_DB") and
            re.fullmatch(r"cm_api_test_[a-f0-9]{32}", db_name)):
        raise RuntimeError("管理员测试只能由隔离库验收程序运行")
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("SELECT DATABASE() AS db_name")
        if cur.fetchone()["db_name"] != db_name:
            raise RuntimeError("实际连接与隔离库名称不一致")

    count = 0
    prefix = "manage_" + token_hex(6)
    reason = {"reason": "核对处理 " + prefix}

    def expect(actual, expected, where):
        if actual != expected:
            raise AssertionError(f"{where} 应为 {expected!r}，实际为 {actual!r}")

    def api(client, path, payload=None, expected=200, *, method=None):
        nonlocal count
        count += 1
        method = method or ("GET" if payload is None else "POST")
        response = client.open("/api" + path, json=payload, method=method)
        data = response.get_json()
        expect(response.status_code, expected, f"管理 #{count} {method} {path} {data.get('code', '')}")
        return data

    def account(label, role="user"):
        name, secret = prefix + label, token_urlsafe(20)
        with app.app_context(), get_db().cursor() as cur:
            cur.execute("""
                INSERT INTO users (username, nickname, role, password_hash, is_verified,
                                   school_email, verification_method, verified_at)
                VALUES (%s,%s,%s,%s,1,%s,'email',NOW())
            """, (name, name, role, generate_password_hash(secret), name + "@campus.example"))
            user_id = cur.lastrowid
        client = app.test_client()
        login = {"username": name, "password": secret}
        expect(api(client, "/login", login)["user_id"], user_id, "隔离账号登录")
        return client, user_id, login

    admin, admin_id, _ = account("_admin", "admin")
    seller, seller_id, seller_login = account("_seller")
    buyer, buyer_id, _ = account("_buyer")
    old_session = app.test_client()
    api(old_session, "/login", seller_login)
    api(app.test_client(), "/admin/users", expected=401)
    api(app.test_client(), "/admin/reconciliation", expected=401)
    for tab in ("users", "products", "orders", "actions", "reconciliation"):
        api(seller, f"/admin/{tab}", expected=403)
    users = api(admin, f"/admin/users?q={prefix}&page=2&page_size=1")
    expect((users["total"], len(users["items"])), (3, 1), "按用户名搜索与分页")
    private = {"student_id", "school_email", "password_hash", "session_version"}
    expect(private.intersection(users["items"][0]), set(), "不返回登录、认证资料")
    api(admin, "/admin/products?status=anything", expected=400)
    api(admin, "/admin/orders?user_id=-1", expected=400)

    title = prefix + " 上机练习"
    item = {"category_id": api(seller, "/categories")["items"][0]["category_id"],
            "title": title, "price": "12.50", "description": "自取\n\n交易校区：东校园",
            "negotiable": True}
    pid = api(seller, "/products", item, 201)["product_id"]
    product, account_url = f"/admin/products/{pid}", f"/admin/users/{seller_id}"
    api(buyer, account_url + "/suspend", reason, 403)
    api(admin, f"/admin/users/{admin_id}/suspend", reason, 403)
    api(admin, account_url + "/suspend", {"reason": "  "}, 400)
    api(admin, account_url + "/suspend", reason)
    api(admin, account_url + "/suspend", reason, 409)
    api(seller, "/me", expected=403)
    api(seller, "/login", seller_login, 403)
    expect(api(buyer, f"/products?q={prefix}")["total"], 0, "卖家停用后隐藏商品")
    api(admin, account_url + "/resume", reason)
    api(old_session, "/me", expected=401)
    api(seller, "/login", seller_login)
    expect(api(buyer, f"/products?q={prefix}")["total"], 1, "恢复后在售商品可见")

    with app.app_context(), get_db().cursor() as cur:
        cur.execute("INSERT INTO inquiry_threads(product_id,buyer_id) VALUES(%s,%s)", (pid, buyer_id))
        cur.execute("""INSERT INTO product_offers(product_id,buyer_id,listed_price,amount,status)
                       VALUES(%s,%s,12.50,10.00,'accepted')""", (pid, buyer_id))
        offer_id = cur.lastrowid
    api(seller, product + "/takedown", reason, 403)
    api(admin, product + "/takedown", {"reason": "长" * 256}, 400)
    api(admin, product + "/takedown", reason)
    data = api(admin, f"/admin/products?status=moderated&product_id={pid}")["items"][0]
    expect((data["status"], data["moderation_reason"]), ("offline", reason["reason"]), "下架记录")
    api(seller, f"/products/{pid}", {"status": "on_sale"}, 409, method="PATCH")
    api(admin, product + "/release", reason)
    expect(api(buyer, f"/products?q={prefix}")["total"], 0, "解除限制后仍需卖家重新上架")
    api(seller, f"/products/{pid}", {"status": "on_sale"}, method="PATCH")
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("SELECT status FROM product_offers WHERE offer_id=%s", (offer_id,))
        expect(cur.fetchone()["status"], "expired", "下架使议价失效")

    api(admin, "/admin/recharge", {"user_id": buyer_id, "amount": "20.00", "request_key": prefix})
    def audit():
        result = api(admin, "/admin/reconciliation")
        expect((result["balanced"], result["difference"], result["wallet_errors"], result["payment_errors"]),
               (True, "0.00", 0, 0), "账户及订单核对")
        expect(result["held"], result["frozen"], "待结算支付与冻结额一致")
        return result

    before = audit()
    purchase = {"product_id": pid, "expected_price": "12.50", "request_key": prefix}
    oid = api(buyer, "/orders", purchase)["order_id"]
    held = audit()
    expect(held["payments_checked"], before["payments_checked"] + 1, "增加一笔冻结")
    expect(held["entries_checked"], before["entries_checked"] + 1, "一笔冻结流水")
    listing = api(admin, f"/admin/orders?product_id={pid}&status=pending")
    expect(listing["items"][0]["order_id"], oid, "按商品查询待交付订单")
    api(admin, f"/orders/{oid}/messages", expected=403)
    for user_id in (seller_id, buyer_id):
        api(admin, f"/admin/users/{user_id}/suspend", reason, 409)
    api(admin, product + "/takedown", reason, 409)
    endpoint = f"/orders/{oid}/cancel"
    api(admin, endpoint, {}, 400)
    for _ in range(2):
        expect(api(admin, endpoint, reason)["payment_status"], "refunded", "管理员取消与重试")
    wallet = api(buyer, "/wallet")
    expect((wallet["available_balance"], wallet["frozen_balance"]), ("20.00", "0.00"), "只退款一次")
    refunded = audit()
    expect(refunded["entries_checked"], held["entries_checked"] + 1, "只有一条解冻流水")
    expect(refunded["frozen"], before["frozen"], "退款还原冻结额")
    logs = api(admin, f"/admin/actions?q={prefix}")["items"]
    expect([row["action"] for row in logs],
           ["cancel_order", "release", "takedown", "resume", "suspend"], "失败和重试不重复记账")
    expect((logs[0]["order_id"], logs[0]["admin_id"], logs[0]["reason"]),
           (oid, admin_id, reason["reason"]), "管理员退款审计")
    oid = api(buyer, "/orders", {**purchase, "request_key": prefix + "-2"})["order_id"]
    api(buyer, f"/orders/{oid}/complete", {})
    api(admin, product + "/takedown", reason, 409)
    api(admin, f"/orders/{oid}/cancel", reason, 409)

    # 在同一个随机库切换普通/课堂模式，验证管理员回避新交易，仍能处理原订单。
    credit = {"user_id": admin_id, "amount": "10.00", "request_key": prefix + "-self"}
    api(admin, "/admin/recharge", credit, 403)
    expect(api(admin, "/wallet")["available_balance"], "0.00", "自充请求不入账")
    api(admin, "/products", item, 403)
    regular_pid = api(seller, "/products", {**item, "price": "1.00"}, 201)["product_id"]
    new_order = {"product_id": regular_pid, "expected_price": "1.00", "request_key": prefix + "-admin"}
    expect(api(admin, "/orders", new_order, 403)["code"], "DEMO_ADMIN_RESTRICTED", "演示管理员禁止下单")
    with patch.dict(app.config, DEMO_VERIFICATION=False):
        api(admin, "/admin/recharge", credit, 403)
        legacy = api(admin, "/products", {**item, "price": "2.00"}, 201)["product_id"]
        legacy_url = f"/products/{legacy}"
        buy = {"product_id": legacy, "expected_price": "2.00", "request_key": prefix + "-legacy"}
        active = api(buyer, "/orders", buy)["order_id"]
    expect(api(buyer, "/orders", buy)["order_id"], active, "原请求可重试")
    api(admin, f"/orders/{active}/cancel", {})
    expect(api(buyer, legacy_url)["can_purchase"], False, "管理员旧商品暂停交易")
    api(buyer, "/orders", {**buy, "request_key": prefix + "-new"}, 409)
    api(admin, legacy_url, {"status": "offline"}, method="PATCH")
    api(admin, legacy_url, {"status": "on_sale"}, 403, method="PATCH")
    with patch.dict(app.config, DEMO_VERIFICATION=False):
        api(admin, legacy_url, {"status": "on_sale"}, method="PATCH")
        old = api(buyer, "/orders", {**buy, "request_key": prefix + "-new"})["order_id"]
        api(buyer, f"/orders/{old}/complete", {})
        old_purchase = api(admin, "/orders", new_order)["order_id"]
    api(admin, f"/orders/{old_purchase}/complete", {})
    expect(api(admin, "/wallet")["available_balance"], "1.00", "存量订单可结算")
    audit()
    # 在隔离库模拟两个账户各差一分，总量仍守恒。逐户核对应检出两处差异。
    with app.app_context(), get_db().cursor() as cur:
        def offset(value):
            cur.execute("""UPDATE wallets SET available_balance=available_balance+IF(user_id=%s,%s,-%s)
                           WHERE user_id IN (%s,%s)""", (buyer_id, value, value, buyer_id, seller_id))
        offset("0.01")
        try:
            issue = api(admin, "/admin/reconciliation")
            expect((issue["balanced"], issue["wallet_errors"], issue["difference"]),
                   (False, 2, "0.00"), "逐户核对不可仅看总量")
        finally:
            offset("-0.01")
    audit()
    # 模拟历史订单缺少支付记录，明确列出未覆盖范围，避免把它默认为已对账。
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("""INSERT INTO products (seller_id, category_id, title, description, price, status)
                       VALUES (%s, %s, '历史商品', '核账测试', 4.00, 'sold')""",
                    (seller_id, item["category_id"]))
        cur.execute("""INSERT INTO orders (product_id, buyer_id, deal_price, product_title, status, completed_at)
                       VALUES (%s, %s, 4.00, '历史商品', 'completed', NOW())""", (cur.lastrowid, buyer_id))
        legacy_order_id = cur.lastrowid
    report = api(admin, "/admin/reconciliation")
    expect(report["unlinked_orders"] >= 1 and report["first_unlinked_id"] <= legacy_order_id,
           True, "无支付记录的历史订单单独说明")
    return count
