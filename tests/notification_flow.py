"""在 verify_backend 创建的独立库检查站内通知、临期提醒和撤回后重新议价。"""
import re
from secrets import token_urlsafe

from werkzeug.security import generate_password_hash

from backend.db import get_db
from backend.inbox import remind_expiring


def verify(app):
    name = app.config["DB_NAME"]
    if not (app.testing and app.config.get("ISOLATED_TEST_DB")
            and re.fullmatch(r"cm_api_test_[0-9a-f]{32}", name)):
        raise RuntimeError("只允许在临时测试库中执行")
    count = 0

    def check(actual, expected):
        if actual != expected:
            raise AssertionError(f"通知测试第 {count} 次请求后，预期 {expected!r}，实际 {actual!r}")

    def api(client, path, payload=None, status=200):
        nonlocal count
        count += 1
        result = client.open("/api" + path, method="POST" if payload is not None else "GET", json=payload)
        if result.status_code != status:
            raise AssertionError((path, status, result.status_code, result.get_json()))
        return result.get_json()

    def events(client, event, order_id=None):
        mailbox = api(client, "/inbox")
        check(mailbox["unread_count"], api(client, "/inbox/unread")["unread_count"])
        return [item for item in mailbox["items"] if item.get("event_type") == event
                and item.get("order_id") == order_id]

    def soon(oid):
        with app.app_context(), get_db().cursor() as cur:
            cur.execute("UPDATE orders SET expires_at=NOW()+INTERVAL 1 HOUR WHERE order_id=%s", (oid,))
            remind_expiring()
            remind_expiring()

    admin, buyer, seller = app.test_client(), app.test_client(), app.test_client()
    secret = token_urlsafe(18)
    hashed = generate_password_hash(secret)
    ids = {}
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("SELECT DATABASE() AS db_name")
        check(cur.fetchone()["db_name"], name)
        for role, client in (("admin", admin), ("buyer", buyer), ("seller", seller)):
            username = "notice_" + role
            cur.execute("""INSERT INTO users (username,password_hash,nickname,role,
                        is_verified,school_email,verification_method,verified_at)
                        VALUES (%s,%s,%s,%s,1,%s,'email',NOW())""",
                        (username, hashed, username, "admin" if role == "admin" else "user",
                         username + "@campus.example"))
            ids[role] = api(client, "/login", {"username": username, "password": secret})["user_id"]

    recharge = {"user_id": ids["buyer"], "amount": "50.00", "request_key": "notify-credit"}
    api(admin, "/admin/recharge", recharge)
    api(admin, "/admin/recharge", recharge)
    credit, = events(buyer, "top_up")
    read = "/inbox/notifications/read"
    marker = {"ids": [credit["notification_id"]]}
    check(api(seller, read, marker)["marked"], 0)
    check(api(buyer, read, marker)["marked"], 1)
    check(api(buyer, read, marker)["marked"], 0)
    api(buyer, read, {"ids": [False]}, 400)

    category = api(seller, "/categories")["items"][0]
    item = {"category_id": category["category_id"], "title": "通知测试笔记本", "price": "25.00",
            "description": "未使用，图书馆面交", "campus": "东校园", "negotiable": True}
    pid = api(seller, "/products", item, 201)["product_id"]
    purchase = {"product_id": pid, "expected_price": "25.00", "request_key": "notify-first"}
    oid = api(buyer, "/orders", purchase)["order_id"]
    check(api(buyer, "/orders", purchase)["order_id"], oid)
    sale, = events(seller, "sale", oid)
    check((sale["title"], sale["unread_count"]), (item["title"], 1))
    check(api(seller, "/inbox/unread")["unread_count"], 1)
    check(events(admin, "sale", oid), [])
    check(api(seller, read, {"ids": [sale["notification_id"]]})["marked"], 1)
    soon(oid)
    check(len(events(seller, "expires", oid)), 1)
    check(len(events(buyer, "expires", oid)), 1)
    api(buyer, f"/orders/{oid}/cancel", {})
    check(events(seller, "expires", oid)[0]["unread_count"], 0)
    check(len(events(buyer, "cancelled", oid)), 1)

    tid = api(buyer, "/inbox/threads", {"product_id": pid})["thread_id"]
    thread = f"/inbox/threads/{tid}"
    offer = api(buyer, thread + "/offers", {"amount": "14.00"}, 201)["offer_id"]
    offer_path = f"/inbox/offers/{offer}"
    api(seller, offer_path + "/withdraw", {}, 403)
    check(api(buyer, offer_path + "/withdraw", {})["status"], "withdrawn")
    api(seller, offer_path + "/accept", {}, 409)
    offer = api(buyer, thread + "/offers", {"amount": "16.00"}, 201)["offer_id"]
    api(seller, f"/inbox/offers/{offer}/accept", {})
    api(buyer, f"/inbox/offers/{offer}/withdraw", {}, 409)
    purchase.update(request_key="notify-second", expected_price="16.00")
    second = api(buyer, "/orders", purchase)["order_id"]
    check(api(buyer, thread)["active_order_id"], second)
    path = f"/orders/{second}"
    api(seller, path + "/deliver", {})
    check(len(events(buyer, "delivered", second)), 1)
    soon(second)
    check(len(events(seller, "confirm_due", second)), 1)
    api(buyer, path + "/complete", {})
    check(len(events(seller, "completed", second)), 1)
    rid = api(buyer, "/reports", {"product_id": pid, "reason": "商品资料不实"}, 201)["report_id"]
    api(admin, f"/admin/cases/report/{rid}/resolve", {"action": "hide", "resolution": "核实成立"})
    check(len(events(buyer, "report")), 1)
    check(events(seller, "takedown")[0]["product_id"], pid)
    return count
