"""仅供隔离实例验收课程账号、样例商品和一笔模拟交易。"""

from decimal import Decimal
from secrets import token_hex

from backend.app import create_app
from backend.pilot import validate_ids


def verify(app, ids, passwords):
    """由隔离测试启动器传入新建的三个账号；返回通过的 HTTP 请求数。"""
    cfg = app.config
    if not (app.testing is True and cfg.get("ISOLATED_TEST_DB") is True
            and cfg.get("DEMO_VERIFICATION") is False and cfg.get("DB_NAME") == "campus_market"
            and cfg.get("PILOT_IDS") == ids and set(passwords) == {"buyer", "seller", "admin"}):
        raise RuntimeError("仅允许在配置课程账号的独立测试实例中执行")
    ids = validate_ids(ids)
    count = 0

    def expect(actual, expected, step):
        if actual != expected:
            raise AssertionError(f"课程试用第 {count} 次请求：{step}，预期 {expected!r}，实际 {actual!r}")

    def api(client, path, payload=None, status=200, code=None):
        nonlocal count
        count += 1
        method = "GET" if payload is None else "POST"
        response = client.open("/api" + path, method=method, json=payload, base_url="https://localhost",
                               headers={"Origin": "https://localhost"})
        result = response.get_json(silent=True)
        expect(isinstance(result, dict), True, f"{method} {path} 返回 JSON 对象")
        expect(response.status_code, status, f"{method} {path} ({result.get('code', '')})")
        if code:
            expect(result.get("code"), code, path)
        return result

    def login(key):
        client = app.test_client()
        user = api(client, "/login", {"username": "demo_" + key, "password": passwords[key]})
        expect((user["user_id"], user["role"], user["is_test_account"]),
               (ids[key], "admin" if key == "admin" else "user", key != "admin"), "内测权限")
        expect((user["is_verified"], user["verification_method"], user["verified_at"],
                user["demo_verification"]), (False, None, None, False), "内测不冒充学生认证")
        return client

    guest = app.test_client()
    expect(api(guest, "/auth/options"), {"pilot": True, "demo": False}, "内测模式")
    trial_url = "/auth/options?include=public_trials"
    expect("public_trials" in api(guest, trial_url), False, "默认不展示口令")
    traders = {k: passwords[k] for k in ("buyer", "seller")}
    for invalid in ({"buyer": traders["buyer"]}, dict(traders, seller=token_hex(16)), passwords):
        disabled = create_app(dict(cfg, PUBLIC_PILOT_PASSWORDS=invalid)).test_client()
        expect("public_trials" in api(disabled, trial_url), False, "配置不完整、不匹配或夹带其他角色时不展示")
    shared = create_app(dict(cfg, PUBLIC_PILOT_PASSWORDS=traders)).test_client()
    expect("public_trials" in api(shared, "/auth/options"), False, "普通配置查询不含口令")
    response = api(shared, trial_url)
    expect(response.get("public_trials") == {"demo_" + k: v for k, v in traders.items()},
           True, "只有买卖双方可展示")
    for key in traders:
        profile = api(shared, "/login", {"username": "demo_" + key, "password": passwords[key]})
        expect(profile.get("shared_trial"), True, "共享交易体验")
        api(shared, "/me/password", {"old_password": passwords[key], "new_password": token_hex(12)},
            403, "SHARED_TRIAL")
        api(shared, "/logout", {})
    admin_profile = api(shared, "/login", {"username": "demo_admin", "password": passwords["admin"]})
    expect("shared_trial" in admin_profile, False, "管理身份保持私有")
    catalog = api(guest, "/products?q=【样例】&sort=price_desc")
    expect(catalog["total"], 107, "初始样例数量")
    item = next(p for p in catalog["items"] if p["seller_id"] == ids["seller"] and Decimal(p["price"]) > 0)
    pid, price = item["product_id"], Decimal(item["price"])
    product_url = f"/products/{pid}"
    detail = api(guest, product_url)
    expect(detail["title"].startswith("【样例】") and detail["image_url"].startswith("/market/photos/"),
           True, "访客浏览带图样例")
    api(guest, "/register", {}, 403, "REGISTRATION_DISABLED")
    api(guest, "/products", {}, 401, "UNAUTHENTICATED")
    api(guest, "/wallet", status=401, code="UNAUTHENTICATED")

    admin, seller, buyer = (login(key) for key in ("admin", "seller", "buyer"))
    api(buyer, "/verification/email/send", {"school_email": "buyer@campus.example"},
        403, "VERIFICATION_DISABLED")
    api(admin, "/products", {}, 403, "PILOT_TRADE_RESTRICTED")
    expect(api(admin, product_url)["can_purchase"], False, "管理员不参与交易")
    token = token_hex(12)
    purchase = {"product_id": pid, "expected_price": item["price"], "request_key": "order-" + token}
    api(guest, "/orders", purchase, 401, "UNAUTHENTICATED")
    api(admin, "/orders", purchase, 403, "PILOT_TRADE_RESTRICTED")
    api(seller, "/orders", purchase, 403, "PILOT_TRADE_RESTRICTED")

    def balances(buyer_available, buyer_frozen, seller_available, total):
        amounts = []
        for client in (buyer, seller):
            wallet = api(client, "/wallet")
            amounts.extend(Decimal(wallet[key]) for key in ("available_balance", "frozen_balance"))
        expect(amounts, [buyer_available, buyer_frozen, seller_available, 0], "双方钱包")
        expect(sum(amounts), total, "可用余额和冻结款总和守恒")

    balances(0, 0, 0, 0)
    credit = price + Decimal("10.00")
    recharge = {"user_id": ids["buyer"], "amount": f"{credit:.2f}", "request_key": "credit-" + token}
    api(buyer, "/admin/recharge", recharge, 403, "ADMIN_REQUIRED")
    topup = api(admin, "/admin/recharge", recharge)
    expect(api(admin, "/admin/recharge", recharge)["transaction_id"], topup["transaction_id"], "充值幂等")
    balances(credit, 0, 0, credit)
    order = api(buyer, "/orders", purchase)
    expect(order["payment_status"], "held", "下单冻结款项")
    oid = order["order_id"]
    expect(api(buyer, "/orders", purchase)["order_id"], oid, "下单幂等")
    path = f"/orders/{oid}"
    balances(credit - price, price, 0, credit)
    delivered = api(seller, path + "/deliver", {})
    expect(bool(delivered["delivered_at"]), True, "卖家申报交付")
    balances(credit - price, price, 0, credit)
    expect(api(buyer, path + "/complete", {})["payment_status"], "settled", "买家确认放款")
    api(buyer, "/reviews", {"order_id": oid, "rating": 5, "content": "课程内测，符合描述"}, 201)
    done = api(buyer, path)
    expect((done["status"], done["reviewed"], done["review"]["rating"]), ("completed", True, 5), "成交评价")
    expect(api(guest, product_url)["status"], "sold", "已售状态")
    balances(credit - price, 0, price, credit)
    for client, kinds in ((buyer, ["settle_out", "hold", "top_up"]), (seller, ["settle_in"])):
        ledger = api(client, "/wallet/transactions")
        expect([row["kind"] for row in ledger["items"]], kinds, "钱包流水")
        expect(api(client, "/me")["is_verified"], False, "交易后仍然没有学生认证")
    return count
