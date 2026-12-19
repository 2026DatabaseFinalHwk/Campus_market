"""以独立的交易验证举报成立、保护历史订单及受限商品退款时的可见性。"""
import re
from secrets import token_hex, token_urlsafe

from werkzeug.security import generate_password_hash

from backend.db import get_db


def verify(app):
    name = app.config.get("DB_NAME", "")
    if not (app.testing and app.config.get("ISOLATED_TEST_DB")
            and re.fullmatch(r"cm_api_test_[a-f0-9]{32}", name)):
        raise RuntimeError("举报测试仅允许使用隔离测试库")
    count = 0

    def check(actual, expected):
        if actual != expected:
            raise AssertionError(f"举报测试第 {count} 次请求，预期 {expected!r}，实际 {actual!r}")

    def api(client, path, data=None, status=200, method=None):
        nonlocal count
        count += 1
        response = client.open("/api" + path, json=data,
                               method=method or ("GET" if data is None else "POST"))
        if response.status_code != status:
            raise AssertionError((path, status, response.status_code, response.json))
        return response.json

    prefix = "case_" + token_hex(5)
    secret = token_urlsafe(20)
    password_hash = generate_password_hash(secret)
    with app.app_context(), get_db().cursor() as cur:
        cur.execute("SELECT DATABASE() AS db_name")
        check(cur.fetchone()["db_name"], name)
        for role in ("admin", "seller", "buyer", "other"):
            user = prefix + role
            cur.execute("""INSERT INTO users (username, nickname, role, password_hash, is_verified,
                                           school_email, verification_method, verified_at)
                           VALUES (%s,%s,%s,%s,1,%s,'email',NOW())""",
                        (user, user, "admin" if role == "admin" else "user", password_hash,
                         user + "@campus.example"))
    admin, seller, buyer, other = (app.test_client() for _ in range(4))
    ids = {who: api(client, "/login", {"username": prefix + who, "password": secret})["user_id"]
           for who, client in zip(("admin", "seller", "buyer", "other"), (admin, seller, buyer, other))}
    api(admin, "/admin/recharge", {"user_id": ids["buyer"], "amount": "50.00", "request_key": prefix})
    category = api(seller, "/categories")["items"][0]["category_id"]

    def listing():
        return api(seller, "/products", {"title": "校内自取教材", "description": "两本笔记",
                   "category_id": category, "price": "10.00", "campus": "东校园"}, 201)["product_id"]

    def purchase(pid):
        return api(buyer, "/orders", {"product_id": pid, "expected_price": "10.00",
                   "request_key": prefix + str(pid)})["order_id"]

    def report(client, pid):
        rid = api(client, "/reports", {"product_id": pid, "reason": "描述包含违规内容"}, 201)["report_id"]
        return f"/admin/cases/report/{rid}/resolve"

    # 已售商品仍可举报。隐藏公开内容不能撤销成交或变更成交快照。
    pid = listing()
    oid = purchase(pid)
    order = f"/orders/{oid}"
    api(buyer, order + "/complete", {})
    case = report(buyer, pid)
    hide = {"action": "hide", "resolution": "已核实违规"}
    api(other, case, hide, 403)
    check(api(admin, case, hide)["action"], "hide")
    api(admin, case, hide, 409)
    api(other, f"/products/{pid}", status=404)
    api(other, "/reports", {"product_id": pid, "reason": "不可见的商品"}, 404)
    check(api(seller, f"/products/{pid}")["status"], "sold")
    check(api(buyer, order)["status"], "completed")
    check(api(seller, "/wallet")["available_balance"], "10.00")
    outcome = api(buyer, "/me/reports")["items"][0]
    check((outcome["action"], outcome["product_title"], "resolution" in outcome), ("hide", None, False))
    release = {"reason": "复核解除限制"}
    check(api(admin, f"/admin/products/{pid}/release", release)["status"], "sold")
    check(api(other, f"/products/{pid}")["can_purchase"], False)

    # 先举报后下单的并发边界。旧页面的“下架”在处理时转为隐藏，退款不回架。
    pid = listing()
    first, second = report(other, pid), report(buyer, pid)
    oid = purchase(pid)
    check(api(admin, first, {**hide, "action": "takedown"})["action"], "hide")
    check(api(seller, f"/products/{pid}")["status"], "reserved")
    check(api(buyer, "/wallet")["frozen_balance"], "10.00")
    api(buyer, f"/orders/{oid}/cancel", {})
    check(api(buyer, "/wallet")["available_balance"], "40.00")
    check(api(admin, second, {**hide, "resolution": "与前次同一违规"})["action"], "hide")
    check(api(admin, f"/admin/actions?product_id={pid}&status=takedown")["total"], 1)
    item = api(seller, f"/products/{pid}")
    check((item["status"], item["moderation_reason"]), ("offline", hide["resolution"]))
    api(seller, f"/products/{pid}", {"status": "on_sale"}, 409, method="PATCH")
    api(other, f"/products/{pid}", status=404)

    # 已预订商品被隐藏后，持有订单的买家仍能完成交易。
    pid = listing()
    oid = purchase(pid)
    api(admin, report(other, pid), hide)
    api(buyer, f"/orders/{oid}/complete", {})
    check(api(seller, f"/products/{pid}")["status"], "sold")
    check(api(seller, "/wallet")["available_balance"], "20.00")
    api(buyer, f"/products/{pid}", status=404)
    return count
