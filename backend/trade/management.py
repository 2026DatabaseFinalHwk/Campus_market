"""管理员检索、账号停用、商品下架及操作记录，不提供私信读取权限。"""
from pathlib import Path

from flask import current_app, request

from .. import email_verification, pilot
from ..auth import require_admin
from ..common import ApiError, body, money, page_result, pagination, positive_id, timestamp
from ..db import get_db, read_snapshot
from . import trade_bp


def validate_reason(reason):
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 255:
        raise ApiError(400, "INVALID_REASON", "请填写 1 至 255 个字的处理原因")
    try:
        reason.encode("utf-8")
    except UnicodeEncodeError:
        raise ApiError(400, "INVALID_REASON", "处理原因含有无效字符") from None
    return reason.strip()


def record_admin_action(cur, admin_id, action, reason, *, user_id=None, product_id=None, order_id=None):
    cur.execute("""
        INSERT INTO admin_actions (admin_id, action, reason, target_user_id, product_id, order_id)
        VALUES (%s,%s,%s,%s,%s,%s)
    """, (admin_id, action, validate_reason(reason), user_id, product_id, order_id))


def _update(operation, target_id, **options):
    """变更与记录必须同时提交，任意一步失败则回滚。"""
    admin_id = require_admin()["user_id"]
    data = body()
    if data.keys() - {"reason"}:
        raise ApiError(400, "INVALID_FIELDS", "只需填写处理原因")
    reason = validate_reason(data.get("reason"))
    db = get_db()
    db.begin()
    try:
        with db.cursor() as cur:
            result = operation(cur, admin_id, positive_id(target_id), reason, **options)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def _change_user(cur, admin_id, user_id, reason, *, suspend):
    # 下单过程共享锁定买家和卖家的 users 行。此处先取得排他锁，再查看待交付订单。
    cur.execute("SELECT role, is_suspended FROM users WHERE user_id=%s FOR UPDATE", (user_id,))
    user = cur.fetchone()
    if user is None:
        raise ApiError(404, "USER_NOT_FOUND", "找不到该用户")
    if user["role"] != "user" or user_id == admin_id:
        raise ApiError(403, "ADMIN_PROTECTED", "只能管理普通用户")
    if bool(int(user["is_suspended"])) == suspend:
        raise ApiError(409, "USER_STATUS_CONFLICT", "用户状态已变化，请刷新后重试")
    if suspend:
        cur.execute("""
            SELECT o.order_id FROM orders o JOIN products p ON p.product_id=o.product_id
            WHERE o.status='pending' AND (o.buyer_id=%s OR p.seller_id=%s) LIMIT 1
        """, (user_id, user_id))
        if cur.fetchone():
            raise ApiError(409, "PENDING_ORDERS", "该账号还有待交付订单，处理完订单后才能停用")
    cur.execute("""
        UPDATE users SET is_suspended=%s, session_version=session_version+1 WHERE user_id=%s
    """, (int(suspend), user_id))
    record_admin_action(cur, admin_id, "suspend" if suspend else "resume", reason, user_id=user_id)
    return {"user_id": user_id, "is_suspended": suspend}


@trade_bp.post("/admin/users/<int:user_id>/suspend")
def suspend_user(user_id):
    return _update(_change_user, user_id, suspend=True)


@trade_bp.post("/admin/users/<int:user_id>/resume")
def resume_user(user_id):
    return _update(_change_user, user_id, suspend=False)


def moderate_product(cur, admin_id, product_id, reason, *, release=False, report=False):
    """管理员直接处理和举报处理共用此函数，由调用方校验权限并开启、提交事务。"""
    reason = validate_reason(reason)
    cur.execute("SELECT status, moderation_reason FROM products WHERE product_id=%s FOR UPDATE",
                (product_id,))
    row = cur.fetchone()
    if not row:
        raise ApiError(404, "PRODUCT_NOT_FOUND", "找不到该商品")
    in_trade = row["status"] in ("reserved", "sold")
    if in_trade and not (report or release):
        raise ApiError(409, "PRODUCT_IN_TRADE", "已预订或已售出的商品不能强制下架")
    if report and row["moderation_reason"] is not None:
        # 两位用户可举报同一商品。后一个工单单独结案，不覆盖原依据、重复通知或记账。
        return {"product_id": product_id, **row}
    if (row["moderation_reason"] is not None) != release:
        raise ApiError(409, "MODERATION_CONFLICT", "商品处理状态已变化，请刷新后重试")
    # 举报影响公开展示。预订/已售商品的业务状态继续由原订单的结算或退款流程维护。
    status = row["status"] if in_trade else "offline"
    cur.execute("UPDATE products SET status=%s, moderation_reason=%s WHERE product_id=%s",
                (status, None if release else reason, product_id))
    if not release:
        cur.execute("""
            UPDATE product_offers SET status='expired'
            WHERE product_id=%s AND status IN ('pending','accepted')
        """, (product_id,))
    record_admin_action(cur, admin_id, "release" if release else "takedown", reason, product_id=product_id)
    return {"product_id": product_id, "status": status, "moderation_reason": None if release else reason}


@trade_bp.post("/admin/products/<int:product_id>/takedown")
def take_down_product(product_id):
    return _update(moderate_product, product_id)


@trade_bp.post("/admin/products/<int:product_id>/release")
def release_product(product_id):
    return _update(moderate_product, product_id, release=True)


def _listing(fields, source, key, search, statuses, id_columns):
    """所有表、列和排序表达式均来自下方的静态清单，查询参数单独绑定。"""
    require_admin()
    page, size = pagination()
    conditions, args = [], []
    q = request.args.get("q", "").strip()
    if len(q) > 120:
        raise ApiError(400, "INVALID_QUERY", "关键词最多 120 个字")
    if q:
        predicates = [f"INSTR({column}, %s)>0" for column in search]
        args.extend([q] * len(search))
        if q.lstrip("#").isascii() and q.lstrip("#").isdecimal():
            predicates.append(f"CAST({key} AS CHAR)=%s")
            args.append(q.lstrip("#"))
        conditions.append("(" + " OR ".join(predicates) + ")")
    status = request.args.get("status")
    if status:
        if status not in statuses:
            raise ApiError(400, "INVALID_STATUS", "筛选状态无效")
        conditions.append(statuses[status])
    for name in ("user_id", "product_id", "order_id"):
        if name not in request.args:
            continue
        raw = request.args[name]
        if name not in id_columns or not raw.isascii() or not raw.isdecimal() or len(raw) > 16:
            raise ApiError(400, "INVALID_ID", "请检查筛选编号")
        columns = id_columns[name]
        conditions.append("(" + " OR ".join(f"{column}=%s" for column in columns) + ")")
        args.extend([positive_id(int(raw))] * len(columns))
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    with read_snapshot() as cur:
        cur.execute("SELECT COUNT(*) AS total FROM " + source + where, args)
        total = cur.fetchone()["total"]
        cur.execute(f"SELECT {fields} FROM {source}{where} ORDER BY {key} DESC LIMIT %s OFFSET %s",
                    (*args, size, (page - 1) * size))
        items = cur.fetchall()
    for row in items:
        row["created_at"] = timestamp(row["created_at"])
        if pilot.enabled() and "is_verified" in row:
            row["is_test_account"] = pilot.is_trader(row)
        if "delivered_at" in row:
            row["delivered_at"] = timestamp(row["delivered_at"])
        for key in ("is_verified", "is_suspended"):
            if key in row:
                row[key] = bool(int(row[key]))
        for key in ("price", "deal_price"):
            if key in row:
                row[key] = money(row[key])
    return page_result(items, total, page, size)


@trade_bp.get("/admin/users")
def list_users():
    verification = ", u.verification_method" if email_verification.enabled() or current_app.config.get("SYSU_SSO") else ""
    return _listing(
        "u.user_id, u.username, u.nickname, u.role, u.is_verified, u.is_suspended, u.created_at" + verification,
        "users u", "u.user_id", ("u.nickname", "u.username"),
        {"active": "u.is_suspended=0", "suspended": "u.is_suspended=1",
         "unverified": "u.is_verified=0", "admin": "u.role='admin'"},
        {"user_id": ("u.user_id",)},
    )


@trade_bp.get("/admin/products")
def list_products():
    return _listing(
        """p.product_id, p.title, p.seller_id, s.nickname AS seller_nickname,
           p.price, p.status, p.moderation_reason, s.is_suspended, p.created_at""",
        "products p JOIN users s ON s.user_id=p.seller_id", "p.product_id",
        ("p.title", "s.nickname", "p.listing_tag"),
        {"on_sale": "p.status='on_sale' AND s.is_suspended=0", "offline": "p.status='offline'",
         "hidden": "p.status='on_sale' AND s.is_suspended=1",
         "reserved": "p.status='reserved'", "sold": "p.status='sold'",
         "moderated": "p.moderation_reason IS NOT NULL"},
        {"product_id": ("p.product_id",), "user_id": ("p.seller_id",)},
    )


@trade_bp.get("/admin/orders")
def list_orders():
    return _listing(
        """o.order_id, o.product_id, o.product_title, o.status, o.created_at, o.delivered_at, o.deal_price,
           o.buyer_id, b.nickname AS buyer_nickname, p.seller_id, s.nickname AS seller_nickname,
           pay.status AS payment_status, d.status AS dispute_status""",
        """orders o JOIN products p ON p.product_id=o.product_id
           JOIN users b ON b.user_id=o.buyer_id JOIN users s ON s.user_id=p.seller_id
           LEFT JOIN payments pay ON pay.order_id=o.order_id
           LEFT JOIN order_disputes d ON d.dispute_id=(
               SELECT MAX(dx.dispute_id) FROM order_disputes dx WHERE dx.order_id=o.order_id
           )""",
        "o.order_id", ("o.product_title", "b.nickname", "s.nickname"),
        {"pending": "o.status='pending'", "cancelled": "o.status='cancelled'",
         "completed": "o.status='completed'"},
        {"order_id": ("o.order_id",), "user_id": ("o.buyer_id", "p.seller_id"),
         "product_id": ("o.product_id",)},
    )


@trade_bp.get("/admin/actions")
def list_actions():
    return _listing(
        """a.action_id, a.action, a.admin_id, u.nickname AS admin_nickname, a.target_user_id,
           a.product_id, a.order_id, a.reason, a.created_at""",
        "admin_actions a JOIN users u ON u.user_id=a.admin_id", "a.action_id",
        ("a.reason", "u.nickname"),
        {name: f"a.action='{name}'" for name in ("suspend", "resume", "takedown", "release", "cancel_order")},
        {"user_id": ("a.target_user_id",), "product_id": ("a.product_id",), "order_id": ("a.order_id",)},
    )


@trade_bp.get("/admin/reconciliation")
def reconcile():
    """管理员按需核对模拟资金。只返回汇总和首个异常编号，不返回个人流水。"""
    require_admin()
    query = Path(__file__).resolve().parents[2] / "database" / "reconcile_wallets.sql"
    with get_db().cursor() as cur:
        cur.execute(query.read_text(encoding="utf-8-sig"))
        result = cur.fetchone()
    result["checked_at"] = timestamp(result["checked_at"])
    for name in ("entries_checked", "wallet_errors", "payment_errors"):
        result[name] = int(result[name])
    result["balanced"] = not (result["difference"] or result["wallet_errors"] or result["payment_errors"])
    for name in ("issued", "available", "frozen", "held", "difference"):
        result[name] = money(result[name])
    return result
