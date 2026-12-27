"""订单和评价。老用户即使还未认证，也能处理本人已有的订单。"""

from flask import request

from .. import pilot
from ..auth import require_new_trade, require_user
from ..common import ApiError, body, money, page_result, pagination, positive_id, timestamp
from ..db import get_db, read_snapshot
from . import trade_bp
from .procedures import amount, call, request_key
from .protection import change_order


@trade_bp.post("/orders")
def purchase():
    buyer = require_new_trade()
    data = body()
    if data.keys() - {"product_id", "expected_price", "request_key"}:
        raise ApiError(400, "INVALID_FIELDS", "下单只需商品编号、确认价格和请求标识")
    product_id = positive_id(data.get("product_id"), "product_id")
    price = amount(data.get("expected_price"))
    key = request_key(data.get("request_key"))
    if pilot.restricted_market():
        with get_db().cursor() as cur:
            cur.execute("""SELECT u.user_id, u.username, u.role, u.is_verified, u.verification_method
                           FROM products p JOIN users u ON u.user_id=p.seller_id
                           WHERE p.product_id=%s""", (product_id,))
            seller = cur.fetchone()
        if seller is None:
            raise ApiError(404, "PRODUCT_NOT_FOUND", "商品不存在")
        if not pilot.can_trade(seller):
            raise ApiError(403, "PILOT_TRADE_RESTRICTED", "该卖家目前无法参与交易")
        pilot.require_pair(buyer["user_id"], seller["user_id"])
    if buyer["demo_verification"]:
        # 旧演示库可能仍有管理员发布的商品。阻止新交易，已提交订单的原请求可重试。
        with get_db().cursor() as cur:
            cur.execute("""
                SELECT 1 FROM products p JOIN users u ON u.user_id=p.seller_id
                 WHERE p.product_id=%s AND u.role='admin'
                   AND NOT EXISTS (SELECT 1 FROM payments WHERE buyer_id=%s AND request_key=%s)
            """, (product_id, buyer["user_id"], key))
            if cur.fetchone():
                raise ApiError(409, "DEMO_ADMIN_LISTING", "演示管理员的历史商品不接受新订单，请选购其他商品")
    # 重试时商品可能已预订，交给存储过程先按买家和请求标识查重。
    return call("CALL sp_purchase_product(%s,%s,%s,%s)", (buyer["user_id"], product_id, price, key))


# 成交标题、标签和价格取订单快照。旧订单可能没有付款记录，要保留在查询结果中。
_ORDERS = """
    SELECT o.order_id, o.product_id, o.buyer_id, p.seller_id, o.product_title,
           p.campus AS product_campus, o.expires_at, o.delivered_at, o.campus_snapshot,
           o.category_snapshot, o.meetup_snapshot, c.category_name, p.meetup_location,
           d.dispute_id, d.reason AS dispute_reason, d.status AS dispute_status,
           d.created_at AS disputed_at, d.action AS dispute_action, d.resolution,
           d.resolved_at, d.post_delivery, d.buyer_statement, d.seller_statement,
           CASE WHEN d.system_opened THEN 'system' WHEN d.reporter_id=o.buyer_id THEN 'buyer'
                ELSE 'seller' END AS reporter_role,
           o.status='pending' AND o.expires_at<=NOW()
               AND COALESCE(d.status,'')<>'open' AS expiry_due,
           o.status='cancelled' AND EXISTS (
               SELECT 1 FROM order_status_logs history_row
                WHERE history_row.order_id=o.order_id AND history_row.remark='system:expired'
           ) AS timed_out,
           o.product_tag_snapshot, o.deal_price, o.status, o.created_at,
           o.updated_at, o.completed_at, o.cancelled_at,
           b.nickname AS buyer_nickname, s.nickname AS seller_nickname,
           pay.payment_id, pay.status AS payment_status,
           r.review_id, r.rating, r.content, r.created_at AS reviewed_at
      FROM orders o
      JOIN products p ON p.product_id=o.product_id
      JOIN categories c ON c.category_id=p.category_id
      LEFT JOIN order_disputes d ON d.dispute_id=(
          SELECT MAX(dx.dispute_id) FROM order_disputes dx WHERE dx.order_id=o.order_id
      )
      JOIN users b ON b.user_id=o.buyer_id
      JOIN users s ON s.user_id=p.seller_id
      LEFT JOIN payments pay ON pay.order_id=o.order_id
      LEFT JOIN reviews r ON r.order_id=o.order_id
"""


def _format_order(row):
    # 新订单使用下单时的面交信息，未保存快照的旧订单用当前商品资料补充。
    current_campus = row.pop("product_campus")
    row["campus"] = row["campus_snapshot"] or current_campus
    if row["campus"] == "未标注":
        row["campus"] = None
    row["category_name"] = row["category_snapshot"] or row["category_name"]
    # 新订单下单时未填地点也要保留空值，只有升级前的订单才回退到当前商品。
    if row["category_snapshot"] is not None:
        row["meetup_location"] = row["meetup_snapshot"]
    row["expires_at"] = timestamp(row["expires_at"])
    row["delivered_at"] = timestamp(row["delivered_at"])
    row["expiry_due"] = bool(row["expiry_due"])
    row["timed_out"] = bool(row["timed_out"])
    dispute = {
        "dispute_id": row.pop("dispute_id"), "status": row.pop("dispute_status"),
        "post_delivery": bool(row.pop("post_delivery")),
        "buyer_statement": row.pop("buyer_statement"), "seller_statement": row.pop("seller_statement"),
        "reason": row.pop("dispute_reason"), "reporter_role": row.pop("reporter_role"),
        "created_at": timestamp(row.pop("disputed_at")), "action": row.pop("dispute_action"),
        "resolution": row.pop("resolution"), "resolved_at": timestamp(row.pop("resolved_at")),
    }
    row["dispute"] = dispute if dispute["dispute_id"] is not None else None
    row["deal_price"] = money(row["deal_price"])
    for field in ("created_at", "updated_at", "completed_at", "cancelled_at"):
        row[field] = timestamp(row[field])
    review = {
        "review_id": row.pop("review_id"),
        "rating": row.pop("rating"),
        "content": row.pop("content"),
        "created_at": timestamp(row.pop("reviewed_at")),
    }
    row["reviewed"] = review["review_id"] is not None
    row["review"] = review if row["reviewed"] else None
    return row


@trade_bp.get("/orders")
def orders():
    user_id = require_user()["user_id"]
    side = request.args.get("side", "buyer")
    if side not in ("buyer", "seller"):
        raise ApiError(400, "INVALID_SIDE", "side 只能是 buyer 或 seller")
    status = request.args.get("status")
    if status is not None and status not in ("pending", "completed", "cancelled"):
        raise ApiError(400, "INVALID_STATUS", "status 只能是 pending、completed 或 cancelled")
    page, size = pagination()
    # 买家筛选只读订单索引。卖家按商品归属筛选，保留没有付款记录的历史订单。
    source = " FROM orders o WHERE o.buyer_id=%s" if side == "buyer" else (
        " FROM orders o JOIN products p ON p.product_id=o.product_id WHERE p.seller_id=%s"
    )
    params = [user_id]
    if status:
        source += " AND o.status=%s"
        params.append(status)
    offset = (page - 1) * size
    with read_snapshot() as cursor:
        cursor.execute("SELECT COUNT(*) AS total" + source, params)
        total = cursor.fetchone()["total"]
        if offset >= total:
            return page_result([], total, page, size)
        # 先确定本页编号，仅为当前页关联支付、评价、争议及用户资料。
        # 派生表内的顺序不保证传到外层，两个排序都以唯一编号打破同秒并列。
        ordering = " ORDER BY o.created_at DESC, o.order_id DESC"
        cursor.execute(
            _ORDERS + " JOIN (SELECT o.order_id" + source + ordering +
            " LIMIT %s OFFSET %s) AS page_ids ON page_ids.order_id=o.order_id" + ordering,
            (*params, size, offset),
        )
        rows = cursor.fetchall()
    return page_result([_format_order(row) for row in rows], total, page, size)


@trade_bp.get("/orders/<int:order_id>")
def order_detail(order_id):
    user_id = require_user()["user_id"]
    # 订单、进度日志和两阶段争议信息取同一快照，仅公开操作角色。
    with read_snapshot() as cursor:
        cursor.execute(_ORDERS + " WHERE o.order_id=%s", (positive_id(order_id, "order_id"),))
        row = cursor.fetchone()
        if row is None:
            raise ApiError(404, "ORDER_NOT_FOUND", "订单不存在")
        if user_id not in (row["buyer_id"], row["seller_id"]):
            raise ApiError(403, "FORBIDDEN", "只能查看本人参与的订单")
        cursor.execute(
            """
            SELECT l.to_status AS status, l.changed_at,
                   CASE WHEN l.remark='system:expired' THEN 'system'
                        WHEN l.actor_id=%s THEN 'buyer'
                        WHEN l.actor_id=%s THEN 'seller'
                        WHEN u.role='admin' THEN 'admin'
                        ELSE 'system' END AS actor_role
              FROM order_status_logs l
              LEFT JOIN users u ON u.user_id=l.actor_id
             WHERE l.order_id=%s AND l.to_status IN ('pending', %s)
             ORDER BY l.changed_at, l.log_id
            """,
            (row["buyer_id"], row["seller_id"], order_id, row["status"]),
        )
        row["timeline"] = [
            {**event, "changed_at": timestamp(event["changed_at"])}
            for event in cursor.fetchall()
        ]
        if row["post_delivery"]:
            cursor.execute(
                """SELECT created_at, resolved_at, reason, resolution,
                          IF(reporter_id=%s,'buyer','seller') AS reporter_role
                     FROM order_disputes WHERE order_id=%s AND post_delivery=0""",
                (row["buyer_id"], order_id),
            )
            previous = cursor.fetchone()
            if previous:
                row["prior_dispute"] = {**previous, "created_at": timestamp(previous["created_at"]),
                                        "resolved_at": timestamp(previous["resolved_at"])}
    return _format_order(row)


def _change(order_id, *, complete):
    actor = require_user()
    data = body() if request.get_data() else {}
    return change_order(positive_id(order_id, "order_id"), actor, complete=complete, data=data)


@trade_bp.post("/orders/<int:order_id>/complete")
def complete(order_id):
    return _change(order_id, complete=True)


@trade_bp.post("/orders/<int:order_id>/cancel")
def cancel(order_id):
    return _change(order_id, complete=False)


@trade_bp.post("/reviews")
def review():
    user_id = require_user()["user_id"]
    data = body()
    if data.keys() - {"order_id", "rating", "content"}:
        raise ApiError(400, "INVALID_FIELDS", "评价只需订单编号、星级和可选正文")
    order_id = positive_id(data.get("order_id"), "order_id")
    rating, content = data.get("rating"), data.get("content")
    if type(rating) is not int or not 1 <= rating <= 5:
        raise ApiError(400, "INVALID_RATING", "评分必须是 1 到 5 的整数")
    if content is not None and (not isinstance(content, str) or len(content.encode("utf-8")) > 65535):
        raise ApiError(400, "INVALID_CONTENT", "评价须为文本且不超过 65535 字节")

    # 过程对这三种情形使用同一条错误，先查询以给页面准确提示。
    with get_db().cursor() as cursor:
        cursor.execute("""SELECT o.buyer_id, o.status, p.seller_id FROM orders o
                          JOIN products p ON o.product_id=p.product_id WHERE o.order_id=%s""", (order_id,))
        order = cursor.fetchone()
    if order is None:
        raise ApiError(404, "ORDER_NOT_FOUND", "订单不存在")
    if order["buyer_id"] != user_id:
        raise ApiError(403, "FORBIDDEN", "只有买家可以评价")
    pilot.require_pair(order["buyer_id"], order["seller_id"])
    if order["status"] != "completed":
        raise ApiError(409, "ORDER_NOT_COMPLETED", "订单完成后才能评价")
    return call("CALL sp_review_order(%s,%s,%s,%s)", (user_id, order_id, rating, content)), 201
