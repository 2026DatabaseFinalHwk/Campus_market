"""订单留言。先核对买卖双方，写入时锁住订单，避免在结算之后追加留言。"""
from flask import request

from . import trade_bp
from .. import pilot
from ..auth import require_user
from ..common import ApiError, body, pagination, positive_id, timestamp
from ..db import get_db
from ..inbox import mark_order_read


def _participant(cur, order_id, user_id, *, lock=False):
    sql = """SELECT o.buyer_id, p.seller_id, o.status, o.delivered_at
             FROM orders o JOIN products p ON o.product_id=p.product_id
             WHERE o.order_id=%s"""
    cur.execute(sql + (" FOR UPDATE OF o" if lock else ""), (order_id,))
    row = cur.fetchone()
    if not row:
        raise ApiError(404, "ORDER_NOT_FOUND", "订单不存在")
    if user_id not in (row["buyer_id"], row["seller_id"]):
        raise ApiError(403, "FORBIDDEN", "只有本单买卖双方可以使用留言")
    pilot.require_pair(row["buyer_id"], row["seller_id"])
    return row


def _message(row, order, user_id):
    return {
        "message_id": row["message_id"],
        "sender_role": "buyer" if row["sender_id"] == order["buyer_id"] else "seller",
        "is_mine": row["sender_id"] == user_id,
        "content": row["content"],
        "created_at": timestamp(row["created_at"]),
    }


@trade_bp.get("/orders/<int:order_id>/messages")
def messages(order_id):
    user_id = require_user()["user_id"]
    order_id = positive_id(order_id, "order_id")
    _, size = pagination()
    args = [order_id]
    boundary = ""
    if "before_id" in request.args and "after_id" in request.args:
        raise ApiError(400, "INVALID_ID", "不能同时查询更早和更新的留言")
    older = "before_id" in request.args
    if older or "after_id" in request.args:
        value = request.args["before_id" if older else "after_id"]
        if not (1 <= len(value) <= 16 and value.isascii() and value.isdecimal()):
            raise ApiError(400, "INVALID_ID", "留言编号无效")
        # 轮询只查当前窗口之后的增量，离线期间超过一页时仍返回最新一页。
        boundary = " AND message_id < %s" if older else " AND message_id > %s"
        args.append(positive_id(int(value), "before_id" if older else "after_id"))
    with get_db().cursor() as cur:
        order = _participant(cur, order_id, user_id)
        cur.execute("""SELECT message_id, sender_id, content, created_at
                       FROM order_messages WHERE order_id=%s""" + boundary +
                    " ORDER BY message_id DESC LIMIT %s", [*args, size + 1])
        rows = cur.fetchall()
        if rows and not older:
            mark_order_read(cur, order_id, user_id, rows[0]["message_id"])
    return {
        "items": [_message(r, order, user_id) for r in reversed(rows[:size])],
        "has_more": len(rows) > size,
        "order_status": order["status"],
        "delivered_at": timestamp(order["delivered_at"]),
    }


@trade_bp.post("/orders/<int:order_id>/messages")
def send_message(order_id):
    user_id = require_user()["user_id"]
    order_id = positive_id(order_id, "order_id")
    data = body()
    if set(data) != {"content"} or not isinstance(data["content"], str):
        raise ApiError(400, "INVALID_FIELDS", "只需提交留言正文")
    content = data["content"].strip()
    if not 1 <= len(content) <= 500 or not all(
        ch.isprintable() or ch in "\r\n\t" for ch in content
    ):
        raise ApiError(400, "INVALID_CONTENT", "请输入 1 至 500 个可显示字符")
    db = get_db()
    db.begin()
    try:
        with db.cursor() as cur:
            order = _participant(cur, order_id, user_id, lock=True)
            if order["status"] != "pending":
                raise ApiError(409, "ORDER_CLOSED", "订单已结束，留言仅可查看")
            cur.execute("INSERT INTO order_messages (order_id, sender_id, content) VALUES (%s,%s,%s)",
                        (order_id, user_id, content))
            cur.execute("SELECT message_id, sender_id, content, created_at FROM order_messages WHERE message_id=%s",
                        (cur.lastrowid,))
            saved = _message(cur.fetchone(), order, user_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return saved, 201
