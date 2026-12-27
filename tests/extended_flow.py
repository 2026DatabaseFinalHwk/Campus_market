"""在隔离库中贯通咨询、议价、托管、售后与管理统计。"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from secrets import token_urlsafe
import re

from werkzeug.security import generate_password_hash

from backend.db import get_db
from backend.trade.protection import sweep_expired


def verify(app):
    name = app.config["DB_NAME"]
    if not (app.testing and app.config.get("ISOLATED_TEST_DB") and
            re.fullmatch(r"cm_api_test_[0-9a-f]{32}", name)):
        raise RuntimeError("只允许在临时测试库中执行")
    count = 0

    def api(client, path, payload=None, status=200, method=None):
        nonlocal count
        count += 1
        response = client.open("/api" + path, json=payload,
                               method=method or ("GET" if payload is None else "POST"))
        data = response.get_json()
        if response.status_code != status:
            raise AssertionError((path, status, response.status_code, data))
        return data

    def check(value, expected):
        if value != expected:
            raise AssertionError(f"第 {count} 次请求后，预期 {expected!r}，实际 {value!r}")

    def expire(oid):
        with app.app_context(), get_db().cursor() as cur:
            cur.execute("UPDATE orders SET expires_at=NOW()-INTERVAL 1 MINUTE WHERE order_id=%s", (oid,))

    def sweep():
        with app.app_context():
            return sweep_expired()

    def balance(c):
        result = api(c, "/wallet")
        return result["available_balance"], result["frozen_balance"]

    secret = token_urlsafe(18)
    hashed = generate_password_hash(secret)
    clients = {}
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("SELECT DATABASE() AS db_name")
        check(cur.fetchone()["db_name"], name)
        for who in ("admin", "seller", "buyer", "other"):
            username = "extended_" + who
            cur.execute("""INSERT INTO users (username,password_hash,nickname,role,
                        is_verified,school_email,verification_method,verified_at)
                        VALUES (%s,%s,%s,%s,1,%s,'email',NOW())""",
                        (username, hashed, username, "admin" if who == "admin" else "user",
                         username + "@campus.example"))
            clients[who] = app.test_client()
    ids = {who: api(c, "/login", {"username": "extended_" + who, "password": secret})["user_id"]
           for who, c in clients.items()}
    admin, seller, buyer, other = (clients[k] for k in ("admin", "seller", "buyer", "other"))
    for who in ("buyer", "other"):
        api(admin, "/admin/recharge", {"user_id": ids[who], "amount": "100.00",
                                       "request_key": "extended-" + who})
    # 先查看充值通知，再独立核对下方议价和订单留言产生的未读数。
    credits = [item["notification_id"] for item in api(buyer, "/inbox")["items"]
               if item.get("event_type") == "top_up"]
    check(len(credits), 1)
    check(api(buyer, "/inbox/notifications/read", {"ids": credits})["marked"], 1)
    category = api(seller, "/categories")["items"][0]
    item = {"category_id": category["category_id"], "title": "校园通勤双肩包", "price": "25.00",
            "description": "使用两次\n\n交易校区：东校园", "negotiable": True, "original_price": "89.00",
            "item_condition": "几乎全新", "meetup_location": "东校园图书馆正门"}
    api(seller, "/products", {**item, "negotiable": "false"}, 400)
    api(seller, "/products", {**item, "item_condition": "未知成色"}, 400)
    pid = api(seller, "/products", item, 201)["product_id"]
    product = f"/products/{pid}"
    detail = api(buyer, product)
    for field in ("original_price", "negotiable", "item_condition", "meetup_location"):
        check(detail[field], item[field])

    today = datetime.now(timezone(timedelta(hours=8))).date()
    stats = f"/admin/statistics?start_date={today - timedelta(days=2)}&end_date={today}"
    baseline = api(admin, stats)
    api(buyer, stats, status=403)
    api(admin, "/admin/statistics?start_date=2025-01-01&end_date=2026-01-02", status=400)

    tid = api(buyer, "/inbox/threads", {"product_id": pid})["thread_id"]
    check(api(buyer, "/inbox/threads", {"product_id": pid})["thread_id"], tid)
    thread = f"/inbox/threads/{tid}"
    api(other, thread, status=404)
    api(buyer, thread + "/messages", {"content": "可以先看一下吗？"}, 201)
    check(api(seller, "/inbox/unread")["unread_count"], 1)
    check(api(seller, "/inbox")["items"][0]["thread_id"], tid)
    check(api(seller, thread)["items"][0]["content"], "可以先看一下吗？")
    check(api(seller, "/inbox/unread")["unread_count"], 0)
    rejected = api(buyer, thread + "/offers", {"amount": "15.00"}, 201)["offer_id"]
    api(seller, f"/inbox/offers/{rejected}/reject", {})
    offer = api(buyer, thread + "/offers", {"amount": "20.00"}, 201)["offer_id"]
    api(buyer, thread + "/offers", {"amount": "21.00"}, 409)
    accept = f"/inbox/offers/{offer}/accept"
    api(buyer, accept, {}, 403)
    api(seller, accept, {})
    api(seller, accept, {}, 409)
    check(api(buyer, thread)["active_offer"]["amount"], "20.00")
    check(api(buyer, product)["negotiated_price"], "20.00")
    check(api(other, product).get("negotiated_price"), None)
    purchase = {"product_id": pid, "expected_price": "20.00", "request_key": "backpack-1"}
    api(other, "/orders", purchase, 409)
    api(buyer, "/orders", {**purchase, "expected_price": "25.00"}, 409)
    first = api(buyer, "/orders", purchase)["order_id"]
    check(api(buyer, "/orders", purchase)["order_id"], first)
    check(balance(buyer), ("80.00", "20.00"))
    path = f"/orders/{first}"
    info = api(seller, path)
    check(info["meetup_snapshot"], item["meetup_location"])
    check(info["category_snapshot"], category["category_name"])
    check(info["campus_snapshot"], "东校园")
    check(datetime.fromisoformat(info["expires_at"]) - datetime.fromisoformat(info["created_at"]),
          timedelta(hours=48))
    api(seller, path + "/messages", {"content": "在图书馆见"}, 201)
    for client, side, buying, selling in ((buyer, "buyer", 1, 0), (seller, "seller", 0, 1)):
        work = api(client, "/me/worklist")
        check((work["buying"], work["selling"]), (buying, selling))
        check(work["order"], {"side": side, "order_id": first, "product_title": item["title"],
                              "phase": "active", "expires_at": info["expires_at"], "delivered": False})
    check(api(other, "/me/worklist?role=admin&user_id=" + str(ids["buyer"])),
          {"user_id": ids["other"], "buying": 0, "selling": 0, "order": None})
    check(api(buyer, "/inbox/unread")["unread_count"], 1)
    api(buyer, path + "/messages")
    check(api(buyer, "/inbox/unread")["unread_count"], 0)
    reason = {"reason": "商品与描述不符"}
    api(other, path + "/disputes", reason, 403)
    did = api(buyer, path + "/disputes", reason, 201)["dispute_id"]
    check(api(seller, path)["dispute"]["status"], "open")
    api(buyer, path + "/complete", {}, 409)
    api(seller, path + "/cancel", {}, 409)
    expire(first)
    check(sweep(), 0)
    work = api(buyer, "/me/worklist")["order"]
    check((work["phase"], work["expires_at"]), ("dispute", None))
    check(api(admin, "/me/worklist")["disputes"], api(admin, "/admin/cases?kind=dispute")["total"])
    check(balance(buyer), ("80.00", "20.00"))
    check(api(admin, "/admin/cases?kind=dispute")["items"][0]["case_id"], did)
    resolve = f"/admin/cases/dispute/{did}/resolve"
    refund = {"action": "refund", "resolution": "核实后退还冻结款"}
    api(buyer, resolve, refund, 403)
    api(admin, resolve, refund)
    api(admin, resolve, refund, 409)
    check(api(buyer, path)["dispute"]["action"], "refund")
    check(api(buyer, "/me/worklist")["order"], None)
    check(balance(buyer), ("100.00", "0.00"))
    check(balance(seller), ("0.00", "0.00"))
    check(api(buyer, product).get("negotiated_price"), None)
    api(buyer, "/orders", {**purchase, "request_key": "old-offer"}, 409)

    purchase.update(expected_price="25.00", request_key="backpack-2")
    second = api(buyer, "/orders", purchase)["order_id"]
    expire(second)
    check(sweep(), 1)
    check(sweep(), 0)
    details = api(buyer, f"/orders/{second}")
    check(details["payment_status"], "refunded")
    check(details["timeline"][-1]["actor_role"], "system")
    check(balance(buyer), ("100.00", "0.00"))
    report = {**reason, "product_id": pid}
    rid = api(buyer, "/reports", report, 201)["report_id"]
    api(buyer, "/reports", report, 409)
    check(api(buyer, "/me/reports?page_size=5")["items"][0]["status"], "open")
    check(api(other, "/me/reports")["total"], 0)
    api(buyer, "/favorites", {"product_id": pid})
    check(api(admin, "/admin/cases?kind=report")["items"][0]["case_id"], rid)
    check(api(admin, "/me/worklist")["reports"], api(admin, "/admin/cases?kind=report")["total"])
    api(admin, f"/admin/cases/report/{rid}/resolve", {"action": "takedown", "resolution": "修正信息"})
    decision = api(buyer, "/me/reports")["items"][0]
    check((decision["report_id"], decision["action"]), (rid, "takedown"))
    check("resolution" in decision, False)
    api(buyer, product, status=404)
    check(api(buyer, "/favorites")["total"], 0)
    api(other, "/favorites", {"product_id": pid}, 404)
    check(api(seller, product)["moderation_reason"], "修正信息")
    api(seller, product, {"status": "on_sale"}, 409, method="PATCH")
    api(admin, f"/admin/products/{pid}/release", {"reason": "允许卖家更新并重新发布"})
    api(seller, product, {"status": "on_sale"}, method="PATCH")
    purchase.update(request_key="backpack-3")
    third = api(buyer, "/orders", purchase)["order_id"]
    path = f"/orders/{third}"
    dispute = api(seller, path + "/disputes", {"reason": "面交需改期"}, 201)
    expire(third)
    api(admin, f"/admin/cases/dispute/{dispute['dispute_id']}/resolve",
        {"action": "dismiss", "resolution": "双方已协商一致"})
    check(sweep(), 0)
    api(buyer, path + "/complete", {})
    check(balance(buyer), ("75.00", "0.00"))
    check(balance(seller), ("25.00", "0.00"))
    after = api(admin, stats)
    check(after["completed_orders"], baseline["completed_orders"] + 1)
    check(Decimal(after["turnover"]), Decimal(baseline["turnover"]) + Decimal("25.00"))
    check(len(after["daily"]), 3)
    for key in ("daily", "categories", "campuses"):
        check(sum(r["completed_orders"] for r in after[key]), after["completed_orders"])
        check(sum(Decimal(r["turnover"]) for r in after[key]), Decimal(after["turnover"]))
    return count
