"""在只导入 001–008 的临时库中，用独立的浏览器会话验收完整交易。"""

from io import BytesIO
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

from PIL import Image
from unittest.mock import patch

from backend.db import get_db


def verify(app):
    """由隔离测试启动器调用，成功时返回已验证的 HTTP 请求数。"""
    if not (app.testing and app.config.get("ISOLATED_TEST_DB") and app.config.get("DEMO_VERIFICATION")):
        raise RuntimeError("只允许在开启演示认证的隔离测试库中运行")
    with app.app_context(), get_db().cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS n FROM users")
        if cursor.fetchone()["n"]:
            raise RuntimeError("测试库中已有账号，停止执行，未写入任何数据")

    count = 0

    def expect(actual, expected, step):
        if actual != expected:
            raise AssertionError(f"{step}，预期 {expected!r}，实际 {actual!r}")

    def api(client, path, data=None, status=200, *, method=None, code=None):
        nonlocal count
        method = method or ("GET" if data is None else "POST")
        res = client.open("/api" + path, method=method, json=data)
        result = res.get_json(silent=True)
        step = f"第 {count + 1} 次请求 {method} /api{path}"
        if not isinstance(result, dict):
            raise AssertionError(f"{step} 应返回 JSON 对象，收到 HTTP {res.status_code}")
        expect(res.status_code, status, f"{step} ({result.get('code', '')})")
        if status >= 400:
            expect(bool(result.get("code") and result.get("message")), True, f"{step} 错误信息")
        if code:
            expect(result["code"], code, step)
        count += 1
        return result

    def register(name):
        client = app.test_client()
        login = {"username": name, "password": token_urlsafe(18)}
        api(client, "/register", {**login, "nickname": name}, 201)
        api(client, "/login", login)
        me = api(client, "/me")
        expect((me["role"], me["is_verified"]), ("user", False), "注册后身份")
        return client, me["user_id"]

    def verify_email(client, name):
        email = {"school_email": name + "@campus.example"}
        with patch("backend.auth._new_code", return_value="012345"), patch("backend.auth.print"):
            sent = api(client, "/verification/email/send", email)
        expect(sent, {"sent": True}, "发送回执不含验证码")
        api(client, "/verification/email/send", email, 429)
        api(client, "/verification/email/confirm", {**email, "code": "999999"}, 400)
        expect(api(client, "/me")["is_verified"], False, "验证码错误后仍未认证")
        api(client, "/verification/email/confirm", {**email, "code": "012345"})
        me = api(client, "/me")
        expect((me["is_verified"], me["verification_method"]), (True, "email"), "校园邮箱认证")

    def wallet(client, available, frozen):
        row = api(client, "/wallet")
        expect((row["available_balance"], row["frozen_balance"]), (available, frozen), "可用和冻结余额")

    def check_timeline(record, statuses):
        events = record["timeline"]
        expect([e["status"] for e in events], statuses, "订单状态按发生顺序排列")
        for event in events:
            expect(set(event), {"status", "actor_role", "changed_at"}, "时间线仅展示状态、角色和时间")
            expect(event["actor_role"], "buyer", "本次下单、确认和取消由买家执行")
            expect(event["changed_at"].endswith("+08:00"), True, "时间线采用东八区")

    def check_orders(client, side, status, ids):
        result = api(client, f"/orders?side={side}&status={status}")
        expect(result["total"], len(ids), f"{side} 按 {status} 统计数量")
        expect([o["order_id"] for o in result["items"]], ids, f"{side} 按 {status} 筛选订单")

    visitor = app.test_client()
    api(visitor, "/me", status=401)
    groups = api(visitor, "/categories")["items"]
    expect(len(groups), 5, "初始商品分类")
    books = next(c for c in groups if c["category_name"] == "教材书籍")
    admin, admin_id = register("flow_admin")
    seller, seller_id = register("flow_seller")
    buyer, buyer_id = register("flow_buyer")
    # 管理员角色只在隔离库的测试准备阶段通过 SQL 赋予。
    with app.app_context(), get_db().cursor() as cursor:
        cursor.execute("UPDATE users SET role='admin' WHERE user_id=%s", (admin_id,))
    expect(api(admin, "/me")["role"], "admin", "读取最新角色")

    item = {"category_id": books["category_id"], "title": "数据库教材", "price": "30.00",
            "description": "九成新\n\n交易校区：东校园", "listing_tag": "附笔记", "image_urls": []}
    required = "STUDENT_VERIFICATION_REQUIRED"
    api(seller, "/products", item, 403, code=required)
    verify_email(seller, "seller")
    with TemporaryDirectory() as folder, patch.dict(app.config, UPLOAD_DIR=folder):
        photo = BytesIO()
        Image.new("RGB", (24, 24), "green").save(photo, format="JPEG")
        def upload(client):
            return client.post("/api/images", data=photo.getvalue(), content_type="image/jpeg")
        expect(upload(visitor).status_code, 401, "访客不能上传")
        expect(upload(buyer).status_code, 403, "未认证不能上传")
        res = upload(seller)
        expect(res.status_code, 201, "已认证卖家上传图片")
        image_url = res.get_json()["image_url"]
        with visitor.get(image_url) as image:
            expect((image.status_code, image.mimetype), (200, "image/jpeg"), "跨会话加载上传的图片")
        count += 4
    first = api(seller, "/products", item, 201)["product_id"]
    # 第二件沿用没有校区字段的旧商品格式，正文提及地名也不应误判为交易校区。
    legacy = {**item, "title": "数学练习册", "description": "在东校园购入", "price": "20.00", "listing_tag": None}
    second = api(seller, "/products", legacy, 201)["product_id"]
    expect(api(seller, "/me/products")["total"], 2, "卖家查看自己的发布")
    product_url = f"/products/{first}"
    api(buyer, product_url, {"status": "offline"}, 403, method="PATCH")
    api(seller, product_url, {"status": "offline"}, method="PATCH")
    expect(api(visitor, "/products?q=教材")["total"], 0, "下架后搜索不到")
    related_url = f"/products/{second}?include=related"
    expect(api(visitor, related_url)["related"], [], "不推荐下架商品和当前商品")
    api(seller, product_url, {"status": "on_sale"}, method="PATCH")
    found = api(visitor, "/products?q=教材&page=1&page_size=12")
    expect([p["product_id"] for p in found["items"]], [first], "访客关键词搜索")
    card = api(visitor, "/products?q=教材&page_size=1&view=card")
    expect(card["items"], [{k: v for k, v in found["items"][0].items()
                            if k not in {"description", "meetup_location"}}], "卡片不传正文和面交地点")
    expect(card["total"], 1, "刚好一页的商品数量")
    beyond = api(visitor, "/products?q=教材&page=3&page_size=1&view=card")
    expect((beyond["total"], beyond["items"]), (1, []), "越界空页保留总数")
    for query, expected in [
        ("campus=东校园&min_price=0.00&max_price=50.00&sort=latest", [first]),
        ("q=附笔记", [first]), ("min_price=30.00", [first]), ("max_price=20.00", [second]),
        ("sort=price_asc", [second, first]), ("sort=price_desc", [first, second]),
    ]:
        result = api(visitor, "/products?" + query)
        expect(result["total"], len(expected), f"筛选总数 {query}")
        expect([p["product_id"] for p in result["items"]], expected, f"筛选和排序 {query}")
    for invalid in ("campus=无此校区", "min_price=30&max_price=20", "max_price=1.001", "sort=unknown"):
        api(visitor, "/products?" + invalid, status=400)
    detail = api(visitor, f"/products/{first}")
    expect((detail["seller_id"], detail["price"], detail["image_urls"]), (seller_id, "30.00", []), "商品详情")
    expect((detail["seller_nickname"], detail["recent_reviews"]), ("flow_seller", []), "新卖家暂无评价")
    private = {"username", "password", "password_hash", "student_id", "school_email"}
    expect(private.intersection(detail), set(), "公开详情不含卖家登录和认证资料")
    expect("related" in detail, False, "默认详情不附带推荐")
    expect(api(visitor, related_url)["related"], card["items"], "推荐与集市共用公开卡片字段")
    expect(api(seller, related_url)["related"], [], "不向卖家推荐自己的商品")
    api(buyer, "/favorites", {"product_id": first})
    expect(api(buyer, related_url)["related"][0]["is_favorite"], True, "推荐保留买家收藏状态")
    expect(api(buyer, "/favorites")["items"][0]["product_id"], first, "未认证也可收藏")
    api(buyer, f"/favorites/{first}", method="DELETE")
    expect(api(buyer, "/favorites")["total"], 0, "取消收藏")
    photos = ["/market/assets/english.svg", "/market/assets/book.svg"]
    edited = api(seller, product_url, {"image_urls": photos}, method="PATCH")
    expect(edited["image_urls"], photos, "图片按封面顺序保存")
    expect("related" in edited, False, "修改商品不附带推荐")
    expect(api(visitor, "/products?q=教材")["items"][0]["image_url"], photos[0], "首页封面")

    buy = {"product_id": first, "expected_price": "30.00", "request_key": "test-buy-1"}
    recharge = {"user_id": buyer_id, "amount": "100.00", "request_key": "test-recharge", "remark": "演示"}
    api(buyer, "/wallet", status=403, code=required)
    api(buyer, "/orders", buy, 403, code=required)
    api(admin, "/admin/recharge", recharge, 409, code="TARGET_NOT_VERIFIED")
    verify_email(buyer, "buyer")
    api(buyer, "/orders", buy, 409, code="INSUFFICIENT_BALANCE")
    api(buyer, "/admin/recharge", recharge, 403)
    wallet(buyer, "0.00", "0.00")
    top_up = api(admin, "/admin/recharge", recharge)
    retry = api(admin, "/admin/recharge", recharge)
    expect(retry["transaction_id"], top_up["transaction_id"], "重复充值返回同一流水")
    api(admin, "/admin/recharge", {**recharge, "amount": "10.00"}, 409)
    wallet(buyer, "100.00", "0.00")

    # 第一笔完成，重试下单不应再次冻结，只有买家确认后卖家才能收到余额。
    order = api(buyer, "/orders", buy)
    expect(order["payment_status"], "held", "下单冻结")
    expect(api(buyer, "/orders", buy)["order_id"], order["order_id"], "重复下单返回同一订单")
    expect(api(visitor, product_url)["status"], "reserved", "下单后预留商品")
    wallet(buyer, "70.00", "30.00")
    wallet(seller, "0.00", "0.00")
    order_url = f"/orders/{order['order_id']}"
    expect(api(seller, "/orders?side=seller")["total"], 1, "卖家收到订单")
    check_orders(buyer, "buyer", "pending", [order["order_id"]])
    check_orders(seller, "seller", "completed", [])
    api(buyer, "/orders?side=buyer&status=unknown", status=400)
    api(visitor, order_url, status=401)
    api(admin, order_url, status=403)
    current = api(seller, order_url)
    expect((current["buyer_nickname"], current["seller_nickname"], current["campus"]),
           ("flow_buyer", "flow_seller", "东校园"), "买卖双方昵称与交易校区")
    expect(private.intersection(current), set(), "订单不展示账号认证资料")
    check_timeline(current, ["pending"])

    # 同一条留言在买卖双方的视角不同。分页应从最新一条向前翻，页内按时间正序。
    messages = order_url + "/messages"
    question = {"content": "周三在图书馆门口见？"}
    answer = {"content": "可以，下午两点见。"}
    for outsider, status in ((visitor, 401), (admin, 403)):
        api(outsider, messages, status=status)
        api(outsider, messages, question, status)
    for invalid in ("   ", "字" * 501):
        api(buyer, messages, {"content": invalid}, 400)
    sent = api(buyer, messages, question, 201)
    replied = api(seller, messages, answer, 201)
    for msg in (sent, replied):
        expect(set(msg), {"message_id", "content", "sender_role", "is_mine", "created_at"}, "仅返回留言展示字段")
        expect(msg["is_mine"] is True, True, "发言人自己的留言")
    expect((sent["sender_role"], replied["sender_role"]), ("buyer", "seller"), "留言角色")
    expect((sent["content"], replied["content"]), (question["content"], answer["content"]), "双方留言内容")
    conversation = api(buyer, messages)
    expect(conversation["items"], [sent, {**replied, "is_mine": False}], "买家看到的消息顺序与归属")
    newest = api(seller, messages + "?page_size=1")
    expect((newest["items"], newest["has_more"]), ([replied], True), "卖家先看到最新回复")
    previous = api(seller, messages + f"?page_size=1&before_id={replied['message_id']}")
    expect((previous["items"], previous["has_more"]), ([{**sent, "is_mine": False}], False), "向前翻页无重复")
    api(seller, order_url + "/complete", method="POST", status=403)
    done = api(buyer, order_url + "/complete", method="POST")
    expect(done["payment_status"], "settled", "确认收货")
    expect(api(visitor, product_url)["status"], "sold", "收货后标记已售")
    wallet(buyer, "70.00", "0.00")
    wallet(seller, "30.00", "0.00")
    review = {"order_id": order["order_id"], "rating": 5, "content": "符合描述"}
    api(buyer, "/reviews", review, 201)
    api(buyer, "/reviews", review, 409)
    completed = api(buyer, order_url)
    expect((completed["status"], completed["reviewed"], completed["review"]["rating"]),
           ("completed", True, 5), "订单完成且评价唯一")
    check_timeline(completed, ["pending", "completed"])
    api(seller, messages, answer, 409)
    history = api(buyer, messages)
    expect((history["order_status"], history["items"]), ("completed", conversation["items"]), "成交后只读留言")

    # 第二笔取消，商品恢复在售，第一次完成的订单仍是唯一成交额。
    other = {"product_id": second, "expected_price": "20.00", "request_key": "test-buy-2"}
    pending = api(buyer, "/orders", other)
    wallet(buyer, "50.00", "20.00")
    other_url = f"/orders/{pending['order_id']}"
    expect(api(seller, other_url + "/messages")["items"], [], "同一买卖双方的两笔订单各自保存留言")
    cancelled = api(buyer, f"/orders/{pending['order_id']}/cancel", method="POST")
    expect(cancelled["payment_status"], "refunded", "取消后解冻")
    check_timeline(api(seller, other_url), ["pending", "cancelled"])
    api(buyer, other_url + "/messages", question, 409)
    for client, side in ((buyer, "buyer"), (seller, "seller")):
        check_orders(client, side, "completed", [order["order_id"]])
        check_orders(client, side, "cancelled", [pending["order_id"]])
        check_orders(client, side, "pending", [])
    wallet(buyer, "70.00", "0.00")
    wallet(seller, "30.00", "0.00")
    remaining = api(visitor, "/products")["items"]
    expect([p["product_id"] for p in remaining], [second], "仅取消的商品恢复在售")
    other_detail = api(visitor, f"/products/{second}")
    expect(other_detail["review_count"], 1, "卖家评价数")
    expect(other_detail["campus"], None, "旧商品无交易校区")
    public_reviews = other_detail["recent_reviews"]
    expect(len(public_reviews), 1, "卖家最近的已完成订单评价")
    expect(set(public_reviews[0]), {"rating", "content", "created_at"}, "公开评价不含买家和订单身份")
    expect((public_reviews[0]["rating"], public_reviews[0]["content"]), (5, "符合描述"), "其他商品展示卖家评价")
    ledger = api(buyer, "/wallet/transactions")
    expect(sorted(t["kind"] for t in ledger["items"]),
           ["hold", "hold", "refund", "settle_out", "top_up"], "买家流水核账")
    day = completed["completed_at"][:10]
    stats = api(admin, f"/admin/statistics?start_date={day}&end_date={day}")
    expect((stats["completed_orders"], stats["turnover"]), (1, "30.00"), "仅计已完成订单")
    expect(api(visitor, related_url)["related"], [], "不推荐已售商品")

    # 从已售详情继续找同类。旧校区为空时不猜位置，同秒发布时用编号保证顺序。
    local = api(seller, "/products", {**item, "title": "东校园旧书"}, 201)["product_id"]
    others = [api(seller, "/products", {**legacy, "title": f"南校园旧书{i}", "campus": "南校园"},
                  201)["product_id"] for i in range(4)]
    different = next(c["category_id"] for c in groups if c["category_id"] != books["category_id"])
    api(seller, "/products", {**item, "category_id": different, "title": "台灯"}, 201)
    related = api(visitor, product_url + "?include=related")["related"]
    newest = list(reversed(others))
    expect([p["product_id"] for p in related], [local, *newest[:3]], "同类同校区优先，按最新补满四件")
    unlocated = api(visitor, related_url)["related"]
    expect([p["product_id"] for p in unlocated], newest, "无校区时按同类最新推荐")

    # 混合可议价、赠送、定价与其他成色。筛选应在翻页前执行，卡片数量和总数须一致。
    test_book = {**item, "title": "线性代数", "item_condition": "全新", "negotiable": True}
    expensive, gift, cheaper, fixed, used = [
        api(seller, "/products", {**test_book, **changes}, 201)["product_id"] for changes in (
            {}, {"price": "0.00"}, {"price": "12.00"}, {"negotiable": False}, {"item_condition": "几乎全新"},
        )
    ]
    filters = "/products?q=线性代数&campus=东校园&item_condition=全新"
    for query, expected in (
        ("&free=1", [gift]), ("&free=1&negotiable=1", []), ("&free=1&min_price=1", []),
        ("&negotiable=1&max_price=12", [cheaper]), ("&negotiable=1&sort=price_desc", [expensive, cheaper]),
        ("&free=0&negotiable=0&sort=price_asc", [gift, cheaper, fixed, expensive]),
    ):
        result = api(visitor, filters + query)
        expect(result["total"], len(expected), f"组合筛选总数 {query}")
        expect([p["product_id"] for p in result["items"]], expected, f"组合筛选结果 {query}")
    for page, expected in enumerate(([cheaper], [expensive], []), start=1):
        result = api(buyer, filters + f"&negotiable=1&sort=price_asc&view=card&page_size=1&page={page}")
        expect((result["total"], [p["product_id"] for p in result["items"]]), (2, expected), "组合筛选分页")
    result = api(visitor, "/products?item_condition=几乎全新&negotiable=1")
    expect([p["product_id"] for p in result["items"]], [used], "成色精确匹配，不包含未标注的旧商品")
    for query in ("free=-1", "negotiable=true", "item_condition=九成新"):
        api(visitor, "/products?" + query, status=400)
    api(buyer, "/logout", method="POST")
    api(buyer, "/me", status=401)
    return count
