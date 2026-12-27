"""一件商品与一位买家形成一则私信。议价与通知在同一事务提交。"""
from contextlib import contextmanager
from decimal import Decimal
import re

from flask import Blueprint, request

from . import pilot
from .auth import require_user, require_verified_student
from .common import ApiError, body, money, positive_id, timestamp
from .db import get_db

inbox_bp = Blueprint("inbox", __name__)

EVENT_LABELS = {
    "sale": "收到新订单", "delivered": "等待确认收货", "completed": "交易完成",
    "cancelled": "订单取消", "top_up": "充值到账", "report": "举报结果",
    "takedown": "商品限制展示", "release": "商品解除限制", "dispute": "订单争议",
    "resumed": "恢复交易", "expires": "即将到期", "confirm_due": "请核实交付",
}


def remind_expiring():
    """在到期检查后调用。每单在交付前、交付后分别至多提醒双方一次。"""
    with get_db().cursor() as cur:
        cur.execute("""
            INSERT INTO notifications (user_id, event_type, source_id, order_id, content)
            SELECT IF(side.is_buyer,p.buyer_id,p.seller_id),
                   IF(o.delivered_at IS NULL,'expires','confirm_due'), o.order_id, o.order_id,
                   IF(o.delivered_at IS NULL,
                      '距离订单到期不足两小时，请及时面交。已交付时请卖家立即标记交付。',
                      '距离确认期限不足两小时，请核实交付情况。逾期将转人工处理。')
              FROM orders o JOIN payments p ON o.order_id=p.order_id AND p.status='held'
              CROSS JOIN (SELECT 1 AS is_buyer UNION ALL SELECT 0) side
             WHERE o.status='pending' AND o.expires_at>NOW() AND o.expires_at<=NOW()+INTERVAL 2 HOUR
               AND NOT EXISTS (SELECT 1 FROM order_disputes d
                                WHERE d.order_id=o.order_id AND d.status='open')
               AND NOT EXISTS (SELECT 1 FROM notifications n
                                WHERE n.user_id=IF(side.is_buyer,p.buyer_id,p.seller_id)
                                  AND n.event_type=IF(o.delivered_at IS NULL,'expires','confirm_due')
                                  AND n.source_id=o.order_id)
            ON DUPLICATE KEY UPDATE notification_id=notifications.notification_id
        """)
        return cur.rowcount


def mark_order_read(cur, order_id, user_id, last_message_id):
    """调用者已校验订单参与人。旧标签页的响应不能使已读位置倒退。"""
    cur.execute("""
        INSERT INTO order_message_reads (order_id, user_id, last_message_id)
        VALUES (%s, %s, %s)
        ON DUPLICATE KEY UPDATE last_message_id=GREATEST(last_message_id, %s)
    """, (order_id, user_id, last_message_id, last_message_id))


@inbox_bp.get("/me/worklist")
def worklist():
    """个人中心按需读取。与订单列表的归属和状态筛选一致，不影响消息已读位置。"""
    user = require_user()
    uid = user["user_id"]
    with get_db().cursor() as cur:
        if user["role"] == "admin":
            cur.execute("""
                SELECT (SELECT COUNT(*) FROM order_disputes WHERE status='open') AS disputes,
                       (SELECT COUNT(*) FROM product_reports WHERE status='open') AS reports
            """)
            return {"user_id": uid, **cur.fetchone()}

        # 分开利用买家和卖家索引。窗口计数和首条提醒共用快照，历史无付款订单也计入。
        cur.execute("""
            WITH pending AS (
                SELECT 'buyer' AS side, o.order_id
                  FROM orders o WHERE o.buyer_id=%s AND o.status='pending'
                UNION ALL
                SELECT 'seller', o.order_id
                  FROM products p JOIN orders o ON o.product_id=p.product_id
                 WHERE p.seller_id=%s AND o.status='pending'
            ), tasks AS (
                SELECT pending.side, o.order_id, o.product_title, o.expires_at,
                       o.delivered_at IS NOT NULL AS delivered,
                       CASE WHEN COALESCE(pay.status,'')<>'held' THEN 'history'
                            WHEN EXISTS (SELECT 1 FROM order_disputes d
                                         WHERE d.order_id=o.order_id AND d.status='open') THEN 'dispute'
                            WHEN o.expires_at<=NOW() THEN 'expired'
                            ELSE 'active' END AS phase
                  FROM pending JOIN orders o ON o.order_id=pending.order_id
                  LEFT JOIN payments pay ON pay.order_id=o.order_id
            )
            SELECT tasks.*,
                   COUNT(CASE WHEN side='buyer' THEN 1 END) OVER () AS buying,
                   COUNT(CASE WHEN side='seller' THEN 1 END) OVER () AS selling
              FROM tasks
             ORDER BY CASE phase WHEN 'active' THEN 0 WHEN 'dispute' THEN 1
                                 WHEN 'expired' THEN 2 ELSE 3 END,
                      expires_at IS NULL, expires_at, order_id
             LIMIT 1
        """, (uid, uid))
        row = cur.fetchone()
    if not row:
        return {"user_id": uid, "buying": 0, "selling": 0, "order": None}
    row["delivered"] = bool(row["delivered"])
    row["expires_at"] = timestamp(row["expires_at"]) if row["phase"] == "active" else None
    return {"user_id": uid, "buying": row.pop("buying"), "selling": row.pop("selling"), "order": row}


@inbox_bp.get("/inbox/unread")
def unread():
    uid = require_user()["user_id"]
    with get_db().cursor() as cur:
        cur.execute("""
            SELECT
              (SELECT COUNT(*) FROM inquiry_threads t
               JOIN products p ON p.product_id=t.product_id
               JOIN inquiry_messages m ON m.thread_id=t.thread_id
               WHERE %s IN (t.buyer_id,p.seller_id) AND m.sender_id<>%s AND m.read_at IS NULL)
            + (SELECT COUNT(*) FROM orders o
               JOIN products p ON p.product_id=o.product_id
               JOIN order_messages m ON m.order_id=o.order_id
               LEFT JOIN order_message_reads r ON r.order_id=o.order_id AND r.user_id=%s
               WHERE %s IN (o.buyer_id,p.seller_id) AND m.sender_id<>%s
                 AND m.message_id>COALESCE(r.last_message_id,0))
            + (SELECT COUNT(*) FROM notifications WHERE user_id=%s AND read_at IS NULL) AS unread_count
        """, (uid,) * 6)
        return cur.fetchone()


@inbox_bp.post("/inbox/notifications/read")
def read_notifications():
    """只确认本次点击或看到的通知，不对刚刚到达的通知或私信进行提前确认。"""
    uid = require_user()["user_id"]
    data = body()
    ids = data.get("ids")
    if set(data) != {"ids"} or not isinstance(ids, list) or not 1 <= len(ids) <= 100:
        raise ApiError(400, "INVALID_IDS", "每次可确认 1 至 100 条通知")
    ids = sorted({positive_id(n, "notification_id") for n in ids})
    with get_db().cursor() as cur:
        cur.execute("""
            UPDATE notifications SET read_at=NOW(6) WHERE user_id=%s AND read_at IS NULL
              AND notification_id IN (""" + ",".join(["%s"] * len(ids)) + ")", (uid, *ids))
        return {"marked": cur.rowcount}


@inbox_bp.get("/inbox")
def inbox():
    uid = require_user()["user_id"]
    with get_db().cursor() as cur:
        # 未发送第一条消息的空会话只在发起人的消息中心展示。
        cur.execute("""
            SELECT 'inquiry' AS kind, t.thread_id, p.product_id, p.title, peer.nickname AS peer_nickname,
                   COALESCE(m.created_at,t.created_at) AS updated_at, m.content AS last_message,
                   m.sender_id=%s AS is_mine,
                   (SELECT COUNT(*) FROM inquiry_messages im WHERE im.thread_id=t.thread_id
                    AND im.read_at IS NULL AND im.sender_id<>%s) AS unread_count
              FROM inquiry_threads t JOIN products p ON p.product_id=t.product_id
              JOIN users peer ON peer.user_id=IF(t.buyer_id=%s,p.seller_id,t.buyer_id)
              LEFT JOIN inquiry_messages m ON m.message_id=(
                  SELECT MAX(im.message_id) FROM inquiry_messages im WHERE im.thread_id=t.thread_id)
             WHERE t.buyer_id=%s OR (p.seller_id=%s AND m.message_id IS NOT NULL)
        """, (uid,) * 5)
        items = list(cur.fetchall())
        cur.execute("""
            SELECT 'order' AS kind, o.order_id, o.product_id, o.product_title AS title,
                   peer.nickname AS peer_nickname, m.created_at AS updated_at, m.content AS last_message,
                   m.sender_id=%s AS is_mine,
                   (SELECT COUNT(*) FROM order_messages om WHERE om.order_id=o.order_id
                    AND om.sender_id<>%s AND om.message_id>COALESCE(r.last_message_id,0)) AS unread_count
              FROM orders o JOIN products p ON p.product_id=o.product_id
              JOIN users peer ON peer.user_id=IF(o.buyer_id=%s,p.seller_id,o.buyer_id)
              JOIN order_messages m ON m.message_id=(
                  SELECT MAX(om.message_id) FROM order_messages om WHERE om.order_id=o.order_id)
              LEFT JOIN order_message_reads r ON r.order_id=o.order_id AND r.user_id=%s
             WHERE %s IN (o.buyer_id,p.seller_id)
        """, (uid,) * 5)
        items.extend(cur.fetchall())
        cur.execute("""
            SELECT 'notification' AS kind, n.notification_id, n.event_type,
                   n.order_id, n.product_id, COALESCE(o.product_title,p.title) AS title,
                   n.created_at AS updated_at, n.content AS last_message, 0 AS is_mine,
                   n.read_at IS NULL AS unread_count
              FROM notifications n
              LEFT JOIN orders o ON n.order_id=o.order_id
              LEFT JOIN products p ON n.product_id=p.product_id
             WHERE n.user_id=%s ORDER BY n.notification_id DESC
        """, (uid,))
        for row in cur.fetchall():
            row["peer_nickname"] = EVENT_LABELS[row["event_type"]]
            items.append(row)
    items.sort(key=lambda x: x["updated_at"], reverse=True)
    for item in items:
        item["updated_at"] = timestamp(item["updated_at"])
        item["is_mine"] = bool(item["is_mine"])
    return {"items": items, "unread_count": sum(x["unread_count"] for x in items)}


@contextmanager
def _write():
    db = get_db()
    db.begin()
    try:
        with db.cursor() as cur:
            yield cur
        db.commit()
    except Exception:
        db.rollback()
        raise


_PARTICIPANTS = """
    s.user_id AS seller_id, s.username AS seller_login, s.role AS seller_role,
    s.is_verified AS seller_verified, s.verification_method AS seller_method, s.is_suspended AS seller_disabled,
    b.user_id AS buyer_id, b.username AS buyer_login, b.role AS buyer_role,
    b.is_verified AS buyer_verified, b.verification_method AS buyer_method, b.is_suspended AS buyer_disabled
"""


def _check_participants(row):
    pilot.require_pair(row["buyer_id"], row["seller_id"])
    if pilot.restricted_market():
        for side in ("buyer", "seller"):
            party = {"user_id": row[side + "_id"], "username": row[side + "_login"],
                     "role": row[side + "_role"], "is_verified": row[side + "_verified"],
                     "verification_method": row[side + "_method"]}
            if not pilot.can_trade(party):
                raise ApiError(403, "STUDENT_VERIFICATION_REQUIRED", "会话双方须先取得交易资格")


def _available(row):
    return (row["status"] == "on_sale" and row["moderation_reason"] is None
            and not row["seller_disabled"] and not row["buyer_disabled"])


def _must_be_available(row):
    if not _available(row):
        raise ApiError(409, "INQUIRY_CLOSED", "商品已不在售或账号不可用，暂时无法沟通")


@inbox_bp.post("/inbox/threads")
def contact():
    uid = require_user()["user_id"]
    data = body()
    if set(data) != {"product_id"}:
        raise ApiError(400, "INVALID_FIELDS", "只需提交商品编号")
    pid = positive_id(data["product_id"], "product_id")
    with _write() as cur:
        cur.execute(f"""
            SELECT p.status,p.moderation_reason,{_PARTICIPANTS}
              FROM products p JOIN users s ON s.user_id=p.seller_id
              JOIN users b ON b.user_id=%s WHERE p.product_id=%s FOR UPDATE
        """, (uid, pid))
        product = cur.fetchone()
        if not product:
            raise ApiError(404, "PRODUCT_NOT_FOUND", "商品不存在")
        if uid == product["seller_id"]:
            raise ApiError(403, "OWN_PRODUCT", "不能联系自己发布的商品")
        _check_participants(product)
        cur.execute("SELECT thread_id FROM inquiry_threads WHERE product_id=%s AND buyer_id=%s",
                    (pid, uid))
        existing = cur.fetchone()
        if existing:
            return existing
        _must_be_available(product)
        cur.execute("INSERT INTO inquiry_threads(product_id,buyer_id) VALUES (%s,%s)", (pid, uid))
        return {"thread_id": cur.lastrowid}


def _thread(cur, thread_id, uid, *, lock=False):
    cur.execute(f"""
        SELECT t.thread_id,p.product_id,p.title,p.price,p.status,
               p.negotiable,p.moderation_reason,b.nickname AS buyer,s.nickname AS seller,
               {_PARTICIPANTS}
          FROM inquiry_threads t JOIN products p ON p.product_id=t.product_id
          JOIN users s ON s.user_id=p.seller_id JOIN users b ON b.user_id=t.buyer_id
         WHERE t.thread_id=%s
    """ + (" FOR UPDATE" if lock else ""), (positive_id(thread_id),))
    row = cur.fetchone()
    if not row or uid not in (row["seller_id"], row["buyer_id"]):
        raise ApiError(404, "THREAD_NOT_FOUND", "未找到会话")
    _check_participants(row)
    if lock:
        _must_be_available(row)
    return row


def _negotiable(row):
    return bool(row["negotiable"] and row["price"] > Decimal("0.01") and _available(row))


@inbox_bp.get("/inbox/threads/<int:thread_id>")
def conversation(thread_id):
    uid = require_user()["user_id"]
    before = request.args.get("before_id")
    if before is not None and not re.fullmatch(r"[1-9][0-9]{0,15}", before):
        raise ApiError(400, "INVALID_ID", "无效的留言编号")
    with get_db().cursor() as cur:
        row = _thread(cur, thread_id, uid)
        buyer = uid == row["buyer_id"]
        cur.execute("""
            SELECT m.message_id,m.sender_id,m.content,m.created_at,m.offer_id,
                   po.status AS offer_status
              FROM inquiry_messages m LEFT JOIN product_offers po ON po.offer_id=m.offer_id
             WHERE m.thread_id=%s""" + (" AND m.message_id<%s" if before else "") +
            " ORDER BY m.message_id DESC LIMIT 51",
            (thread_id, positive_id(int(before))) if before else (thread_id,))
        messages = cur.fetchall()
        if messages and not before:
            cur.execute("""
                UPDATE inquiry_messages SET read_at=NOW(6)
                WHERE thread_id=%s AND message_id<=%s AND sender_id<>%s AND read_at IS NULL
            """, (thread_id, messages[0]["message_id"], uid))
        cur.execute("""
            SELECT offer_id,amount,status FROM product_offers
            WHERE product_id=%s AND buyer_id=%s AND active_slot=1 AND listed_price=%s
        """, (row["product_id"], row["buyer_id"], row["price"]))
        offer = cur.fetchone() if _negotiable(row) else None
        if offer:
            offer["amount"] = money(offer["amount"])
        # 同一商品可能重新上架。只向本次会话双方展示他们之间的进行中订单。
        cur.execute("""
            SELECT order_id FROM orders WHERE product_id=%s AND buyer_id=%s AND status='pending'
        """, (row["product_id"], row["buyer_id"]))
        active = cur.fetchone()
    items = list(reversed(messages[:50]))
    for msg in items:
        msg["created_at"] = timestamp(msg["created_at"])
        msg["is_mine"] = msg.pop("sender_id") == uid
    return {
        "thread_id": thread_id, "product_id": row["product_id"], "title": row["title"],
        "price": money(row["price"]), "status": row["status"], "is_buyer": buyer,
        "peer_nickname": row["seller"] if buyer else row["buyer"],
        "can_message": _available(row), "negotiable": _negotiable(row),
        "active_offer": offer, "active_order_id": active["order_id"] if active else None,
        "items": items, "has_more": len(messages) > 50,
    }


def _send(cur, thread_id, uid, text, offer_id=None):
    cur.execute("""
        INSERT INTO inquiry_messages(thread_id,sender_id,content,offer_id) VALUES (%s,%s,%s,%s)
    """, (thread_id, uid, text, offer_id))
    return cur.lastrowid


@inbox_bp.post("/inbox/threads/<int:thread_id>/messages")
def send_message(thread_id):
    uid = require_user()["user_id"]
    data = body()
    text = data.get("content")
    if (set(data) != {"content"} or not isinstance(text, str) or not 1 <= len(text.strip()) <= 500
            or not all(c.isprintable() or c in "\n\r\t" for c in text)):
        raise ApiError(400, "INVALID_CONTENT", "请填写 1 至 500 个可显示字符")
    with _write() as cur:
        _thread(cur, thread_id, uid, lock=True)
        return {"message_id": _send(cur, thread_id, uid, text.strip())}, 201


@inbox_bp.post("/inbox/threads/<int:thread_id>/offers")
def offer_price(thread_id):
    uid = require_verified_student()["user_id"]
    data = body()
    raw = data.get("amount")
    if (set(data) != {"amount"} or not isinstance(raw, str)
            or not re.fullmatch(r"[0-9]{1,8}\.[0-9]{2}", raw)):
        raise ApiError(400, "INVALID_PRICE", "报价须保留两位小数")
    amount = Decimal(raw)
    with _write() as cur:
        row = _thread(cur, thread_id, uid, lock=True)
        if uid != row["buyer_id"] or (not pilot.enabled() and not row["buyer_verified"]):
            raise ApiError(403, "FORBIDDEN", "只有本会话中已认证的买家可以报价")
        if not _negotiable(row):
            raise ApiError(409, "NOT_NEGOTIABLE", "这件商品不支持议价")
        if not 0 < amount < row["price"]:
            raise ApiError(400, "INVALID_PRICE", "报价必须大于零且低于标价")
        pair = (row["product_id"], uid)
        cur.execute("""SELECT offer_id FROM product_offers
                       WHERE product_id=%s AND buyer_id=%s AND active_slot=1 FOR UPDATE""", pair)
        if cur.fetchone():
            raise ApiError(409, "OFFER_EXISTS", "当前已有待回复或已同意的报价")
        cur.execute("""INSERT INTO product_offers(product_id,buyer_id,listed_price,amount)
                       VALUES (%s,%s,%s,%s)""", (*pair, row["price"], amount))
        offer_id = cur.lastrowid
        _send(cur, thread_id, uid, f"买家出价 ¥{money(amount)}", offer_id)
        return {"offer_id": offer_id, "amount": money(amount), "status": "pending"}, 201


@inbox_bp.post("/inbox/offers/<int:offer_id>/<decision>")
def decide(offer_id, decision):
    uid = require_user()["user_id"]
    if decision not in ("accept", "reject", "withdraw") or (request.get_data() and body()):
        raise ApiError(400, "INVALID_DECISION", "请选择同意、拒绝或撤回此报价")
    with _write() as cur:
        # 先定位会话，随后按与下单相同的顺序锁定商品，最后重新检查并锁定报价。
        cur.execute("""SELECT t.thread_id FROM product_offers po
                       JOIN inquiry_threads t ON po.product_id=t.product_id AND po.buyer_id=t.buyer_id
                       WHERE po.offer_id=%s""", (positive_id(offer_id),))
        ref = cur.fetchone()
        if not ref:
            raise ApiError(404, "OFFER_NOT_FOUND", "报价不存在")
        thread_id = ref["thread_id"]
        row = _thread(cur, thread_id, uid, lock=True)
        if decision == "withdraw" and uid != row["buyer_id"]:
            raise ApiError(403, "FORBIDDEN", "只有出价买家可以撤回报价")
        if decision != "withdraw" and uid != row["seller_id"]:
            raise ApiError(403, "FORBIDDEN", "只有卖家能答复报价")
        cur.execute("""SELECT amount,status,listed_price FROM product_offers
                       WHERE offer_id=%s FOR UPDATE""", (offer_id,))
        offer = cur.fetchone()
        if (offer["status"] != "pending" or not _negotiable(row)
                or offer["listed_price"] != row["price"] or (not pilot.enabled() and not row["buyer_verified"])):
            raise ApiError(409, "OFFER_INACTIVE", "报价已处理或失效，请刷新会话")
        status, text = {
            "accept": ("accepted", "卖家同意了报价"),
            "reject": ("rejected", "卖家拒绝了报价"),
            "withdraw": ("withdrawn", "买家撤回了报价"),
        }[decision]
        cur.execute("UPDATE product_offers SET status=%s WHERE offer_id=%s", (status, offer_id))
        _send(cur, thread_id, uid, f"{text} ¥{money(offer['amount'])}", offer_id)
        return {"offer_id": offer_id, "amount": money(offer["amount"]), "status": status}
