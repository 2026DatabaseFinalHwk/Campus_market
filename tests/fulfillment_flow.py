"""仅由 verify_backend.py 在随机隔离库测试面交、争议和托管裁决。"""

from datetime import datetime, timedelta
import re
from secrets import token_hex, token_urlsafe

import pymysql
from werkzeug.security import generate_password_hash

from backend.db import get_db
from backend.trade.protection import sweep_expired


def verify(app):
    name = app.config["DB_NAME"]
    if not (app.testing and app.config.get("ISOLATED_TEST_DB") and
            re.fullmatch(r"cm_api_test_[0-9a-f]{32}", name)):
        raise RuntimeError("仅允许在临时测试库中验证交付")
    count = 0

    def check(actual, expected):
        if actual != expected:
            raise AssertionError(f"交付测试第 {count} 次请求后，预期 {expected!r}，实际 {actual!r}")

    def api(client, path, payload=None, status=200):
        nonlocal count
        count += 1
        result = client.open("/api" + path, method="GET" if payload is None else "POST", json=payload)
        if result.status_code != status:
            raise AssertionError((path, status, result.status_code, result.get_json()))
        return result.get_json()

    def wallet(client):
        data = api(client, "/wallet")
        return data["available_balance"], data["frozen_balance"]

    clients = {}
    prefix = "delivery_" + token_hex(4)
    secret = token_urlsafe(18)
    password = generate_password_hash(secret)
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("SELECT DATABASE() AS db")
        check(cur.fetchone()["db"], name)
        for who in ("buyer", "seller", "admin"):
            username = prefix + who
            cur.execute("""INSERT INTO users(username,password_hash,nickname,role,is_verified,
                        school_email,verification_method,verified_at)
                        VALUES (%s,%s,%s,%s,1,%s,'email',NOW())""",
                        (username, password, username, "admin" if who == "admin" else "user",
                         username + "@campus.example"))
            clients[who] = app.test_client()
    ids = {who: api(client, "/login", {"username": prefix + who, "password": secret})["user_id"]
           for who, client in clients.items()}
    admin, buyer, seller = clients["admin"], clients["buyer"], clients["seller"]
    api(admin, "/admin/recharge", {"user_id": ids["buyer"], "amount": "100.00", "request_key": prefix})
    category = api(seller, "/categories")["items"][0]["category_id"]

    def order(number):
        item = {"category_id": category, "title": f"校园面交书籍 {number}", "price": "25.00",
                "description": "自取", "campus": "东校园"}
        pid = api(seller, "/products", item, 201)["product_id"]
        oid = api(buyer, "/orders", {"product_id": pid, "expected_price": "25.00",
                                    "request_key": f"{prefix}-{number}"})["order_id"]
        return pid, oid, f"/orders/{oid}"

    # 确认交付只允许卖家本人操作。重复提交不能延长时限或使余额变化。
    pid, oid, path = order(1)
    api(buyer, path + "/deliver", {}, 403)
    api(admin, path + "/deliver", {}, 403)
    delivery = api(seller, path + "/deliver", {})
    check(api(seller, path + "/deliver", {}), delivery)
    check(datetime.fromisoformat(delivery["expires_at"]) - datetime.fromisoformat(delivery["delivered_at"]),
          timedelta(hours=48))
    check(api(buyer, path)["delivered_at"], delivery["delivered_at"])
    for side, client in (("buyer", buyer), ("seller", seller)):
        orders = api(client, f"/orders?side={side}&status=pending")
        check((orders["total"], orders["items"][0]["delivered_at"]), (1, delivery["delivered_at"]))
    for client in (buyer, seller):
        api(client, path + "/cancel", {}, 409)
    api(admin, path + "/cancel", {"reason": "测试"}, 409)
    with app.app_context(), get_db().cursor() as cur:
        try:
            cur.execute("CALL sp_cancel_order(%s,%s)", (ids["buyer"], oid))
        except pymysql.MySQLError as exc:
            check(exc.args[0], 1644)
        else:
            raise AssertionError("交付后不得直接调用取消过程退款")
    check(wallet(buyer), ("75.00", "25.00"))
    for _ in range(2):
        check(api(buyer, path + "/complete", {})["payment_status"], "settled")
    check(wallet(seller), ("25.00", "0.00"))
    check(wallet(buyer), ("75.00", "0.00"))

    # 交付前争议恢复后，申报交付的确认期限届满仍须进入队列，不能误退。
    pid, oid, path = order(2)
    old = api(seller, path + "/disputes", {"reason": "约定时间改期"}, 201)["dispute_id"]
    old_url = f"/admin/cases/dispute/{old}/resolve"
    settle = {"action": "settle", "resolution": "双方已确认交付"}
    refund = {"action": "refund", "resolution": "双方协商退货"}
    resume = {"action": "dismiss", "resolution": "重新安排面交"}
    api(admin, old_url, settle, 409)
    api(seller, path + "/deliver", {}, 409)
    api(admin, old_url, resume)
    api(seller, path + "/deliver", {})
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("UPDATE orders SET expires_at=NOW()-INTERVAL 1 MINUTE WHERE order_id=%s", (oid,))
        check(sweep_expired(), 1)
        check(sweep_expired(), 0)
    check(wallet(buyer), ("50.00", "25.00"))
    check(wallet(seller), ("25.00", "0.00"))
    detail = api(buyer, path)
    check(detail["prior_dispute"]["resolution"], resume["resolution"])
    check(detail["dispute"]["reporter_role"], "system")
    orders = api(seller, "/orders?side=seller&status=pending")
    check((orders["total"], len(orders["items"]), orders["items"][0]["dispute"]["status"]), (1, 1, "open"))
    check(detail["status"], "pending")
    check(api(seller, f"/products/{pid}")["status"], "reserved")
    case_id = detail["dispute"]["dispute_id"]
    resolve = f"/admin/cases/dispute/{case_id}/resolve"
    api(admin, old_url, refund, 409)
    api(admin, resolve, resume, 409)
    api(buyer, path + "/complete", {}, 409)
    response = path + "/disputes/statement"
    note = {"dispute_id": case_id, "statement": "已面交"}
    api(admin, response, note, 403)
    api(seller, response, {**note, "dispute_id": old}, 409)
    api(seller, response, note)
    api(seller, response, note)
    api(seller, response, {**note, "statement": "改写"}, 409)
    api(buyer, response, {**note, "statement": "已收到"})
    queue = api(admin, "/admin/cases?kind=dispute")["items"]
    case = next(row for row in queue if row["case_id"] == case_id)
    check((case["buyer_statement"], case["seller_statement"]), ("已收到", "已面交"))
    api(admin, resolve, settle)
    api(admin, resolve, settle, 409)
    api(buyer, response, note, 409)
    check(wallet(seller), ("50.00", "0.00"))
    check(wallet(buyer), ("50.00", "0.00"))
    detail = api(buyer, path)
    check(detail["timeline"][-1]["actor_role"], "admin")
    check(detail["dispute"]["action"], "settle")
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("""SELECT COUNT(*) AS n FROM wallet_transactions t JOIN payments p USING(payment_id)
                       WHERE p.order_id=%s AND t.actor_id=%s AND t.kind IN ('settle_in','settle_out')""",
                    (oid, ids["admin"]))
        check(cur.fetchone()["n"], 2)

    # 交付后退款只解冻一次，商品保留下架等待卖家核实。
    pid, oid, path = order(3)
    api(seller, path + "/deliver", {})
    case_id = api(buyer, path + "/disputes", {"reason": "申报交付有误"}, 201)["dispute_id"]
    resolve = f"/admin/cases/dispute/{case_id}/resolve"
    api(admin, resolve, refund)
    api(admin, resolve, refund, 409)
    check(api(seller, f"/products/{pid}")["status"], "offline")
    check(api(buyer, path)["payment_status"], "refunded")
    for status, total in (("pending", 0), ("completed", 2), ("cancelled", 1)):
        result = api(seller, f"/orders?side=seller&status={status}")
        check((result["total"], len(result["items"])), (total, total))
    check(wallet(seller), ("50.00", "0.00"))
    check(wallet(buyer), ("50.00", "0.00"))
    return count
