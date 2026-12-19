"""面交超时、订单争议与商品举报。资金变化统一交给已有钱包过程。"""

from contextlib import contextmanager

import pymysql
from flask import current_app, request

from ..auth import require_admin, require_user
from ..common import ApiError, body, money, page_result, pagination, positive_id, timestamp
from ..db import get_db
from . import trade_bp
from .procedures import call


def _text(value, limit, label):
    if isinstance(value, str):
        value = value.strip()
        if 1 <= len(value) <= limit and all(c.isprintable() or c in "\r\n\t" for c in value):
            return value
    raise ApiError(400, "INVALID_REASON", f"{label}需为 1 至 {limit} 个可显示字符")


@contextmanager
def _locked_order(order_id, *, wait=4):
    """命名锁跨越存储过程内部的 COMMIT，串行化同一订单的检查和处理。"""
    with get_db().cursor() as cur:
        cur.execute("SELECT GET_LOCK(CONCAT(LEFT(DATABASE(),40),':order:',%s),%s) AS acquired",
                    (order_id, wait))
        if cur.fetchone()["acquired"] != 1:
            raise ApiError(409, "ORDER_BUSY", "订单正在处理中，请稍后刷新")
        try:
            cur.execute("""
                SELECT o.order_id, o.buyer_id, p.seller_id, o.status,
                       o.expires_at <= NOW() AS expired, pay.status AS payment_status,
                       d.dispute_id, d.status AS dispute_status
                  FROM orders o JOIN products p ON p.product_id=o.product_id
                  LEFT JOIN payments pay ON pay.order_id=o.order_id
                  LEFT JOIN order_disputes d ON d.order_id=o.order_id
                 WHERE o.order_id=%s
            """, (order_id,))
            row = cur.fetchone()
            if not row:
                raise ApiError(404, "ORDER_NOT_FOUND", "订单不存在")
            yield cur, row
        finally:
            cur.execute("SELECT RELEASE_LOCK(CONCAT(LEFT(DATABASE(),40),':order:',%s))", (order_id,))


def _cancel(cur, order_id, actor_id, *, expiry=False, resolution=None, admin_reason=None):
    # 011 的触发器在同一笔退款事务中标识超时记录或结案。变量仅限本连接、本次操作。
    cur.execute("SET @cm_expiry_order=%s, @cm_refund_order=%s, "
                "@cm_resolution=%s, @cm_admin_cancel_reason=%s",
                (order_id if expiry else None, order_id if resolution else None, resolution, admin_reason))
    try:
        return call("CALL sp_cancel_order(%s,%s)", (actor_id, order_id))
    finally:
        cur.execute("SET @cm_expiry_order=NULL, @cm_refund_order=NULL, "
                    "@cm_resolution=NULL, @cm_admin_cancel_reason=NULL")


def _expire(cur, order):
    if order["status"] == "pending" and order["expired"] and order["dispute_status"] != "open":
        return _cancel(cur, order["order_id"], order["buyer_id"], expiry=True)
    return None


def sweep_expired(limit=50):
    """在 Flask 应用上下文内调用。每笔交易独立核对、独立退款，返回处理数。"""
    with get_db().cursor() as cur:
        cur.execute("""
            SELECT o.order_id FROM orders o
              JOIN payments p ON p.order_id=o.order_id AND p.status='held'
             WHERE o.status='pending' AND o.expires_at<=NOW()
               AND NOT EXISTS (SELECT 1 FROM order_disputes d
                                WHERE d.order_id=o.order_id AND d.status='open')
             ORDER BY o.expires_at,o.order_id LIMIT %s
        """, (limit,))
        candidates = cur.fetchall()
    count = 0
    for candidate in candidates:
        try:
            with _locked_order(candidate["order_id"], wait=0) as (cur, order):
                if _expire(cur, order):
                    count += 1
        except ApiError as exc:
            if exc.code != "ORDER_BUSY":
                current_app.logger.exception("超时退款未完成，订单 %s", candidate["order_id"])
        except pymysql.MySQLError:
            current_app.logger.exception("超时退款未完成，订单 %s", candidate["order_id"])
    return count


def change_order(order_id, actor, *, complete, data):
    """确认、取消和管理员取消遵守相同的争议及超时规则。"""
    user_id = actor["user_id"]
    with _locked_order(order_id) as (cur, order):
        outsider = user_id not in (order["buyer_id"], order["seller_id"])
        if (complete and user_id != order["buyer_id"]) or (outsider and actor["role"] != "admin"):
            raise ApiError(403, "FORBIDDEN", "无权执行此订单操作")
        reason = None
        if outsider and not complete:
            if set(data) != {"reason"}:
                raise ApiError(400, "INVALID_FIELDS", "管理员取消订单需提供原因")
            reason = _text(data["reason"], 255, "取消原因")
        elif data:
            raise ApiError(400, "INVALID_FIELDS", "订单操作不需要额外参数")
        if order["dispute_status"] == "open":
            raise ApiError(409, "DISPUTE_OPEN", "争议处理期间暂停确认收货和取消订单")
        expired = _expire(cur, order)
        if expired:
            if complete:
                raise ApiError(409, "ORDER_EXPIRED", "订单已超时，冻结款项已退回")
            return expired
        if complete:
            return call("CALL sp_complete_order(%s,%s)", (user_id, order_id))
        return _cancel(cur, order_id, user_id, admin_reason=reason)


@trade_bp.post("/orders/<int:order_id>/disputes")
def open_dispute(order_id):
    user_id = require_user()["user_id"]
    order_id = positive_id(order_id, "order_id")
    data = body()
    if set(data) != {"reason"}:
        raise ApiError(400, "INVALID_FIELDS", "只需提交争议原因")
    reason = _text(data["reason"], 500, "争议原因")
    with _locked_order(order_id) as (cur, order):
        if user_id not in (order["buyer_id"], order["seller_id"]):
            raise ApiError(403, "FORBIDDEN", "只有交易双方可以发起争议")
        if order["status"] != "pending" or order["payment_status"] != "held":
            raise ApiError(409, "ORDER_STATUS_CONFLICT", "仅能对款项冻结中的待交付订单发起争议")
        if _expire(cur, order):
            raise ApiError(409, "ORDER_EXPIRED", "订单已超时，冻结款项已退回")
        if order["dispute_id"]:
            raise ApiError(409, "DISPUTE_EXISTS", "每笔订单只允许发起一次争议")
        cur.execute("INSERT INTO order_disputes(order_id, reporter_id, reason) VALUES (%s,%s,%s)",
                    (order_id, user_id, reason))
        return {"dispute_id": cur.lastrowid, "status": "open"}, 201


@trade_bp.post("/reports")
def report_product():
    user_id = require_user()["user_id"]
    data = body()
    if set(data) != {"product_id", "reason"}:
        raise ApiError(400, "INVALID_FIELDS", "只需提交商品编号和举报原因")
    product_id = positive_id(data["product_id"], "product_id")
    reason = _text(data["reason"], 500, "举报原因")
    with get_db().cursor() as cur:
        cur.execute("SELECT seller_id FROM products WHERE product_id=%s AND status<>'offline'", (product_id,))
        product = cur.fetchone()
        if not product:
            raise ApiError(404, "PRODUCT_NOT_FOUND", "商品不存在或已下架")
        if product["seller_id"] == user_id:
            raise ApiError(403, "FORBIDDEN", "不能举报自己发布的商品")
        try:
            cur.execute("INSERT INTO product_reports(product_id, reporter_id, reason) VALUES (%s,%s,%s)",
                        (product_id, user_id, reason))
        except pymysql.IntegrityError as exc:
            if exc.args[0] == 1062:
                raise ApiError(409, "REPORT_EXISTS", "你的举报正在处理中，请勿重复提交") from None
            raise
        return {"report_id": cur.lastrowid, "status": "open"}, 201


@trade_bp.get("/me/reports")
def my_reports():
    """只展示本人举报的进度。内部处理说明和管理员身份留在工作台。"""
    uid = require_user()["user_id"]
    page, size = pagination()
    with get_db().cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM product_reports WHERE reporter_id=%s", (uid,))
        total = cur.fetchone()["n"]
        cur.execute("""
            SELECT r.report_id, r.product_id, r.status, r.reason, r.action, r.created_at,
                   r.resolved_at, IF(p.moderation_reason IS NULL, p.title, NULL) AS product_title
              FROM product_reports r JOIN products p ON p.product_id=r.product_id
             WHERE r.reporter_id=%s ORDER BY r.report_id DESC LIMIT %s OFFSET %s
        """, (uid, size, (page - 1) * size))
        rows = cur.fetchall()
    for row in rows:
        row["created_at"] = timestamp(row["created_at"])
        row["resolved_at"] = timestamp(row["resolved_at"])
    return page_result(rows, total, page, size)


@trade_bp.get("/admin/cases")
def cases():
    require_admin()
    kind = request.args.get("kind", "dispute")
    status = request.args.get("status", "open")
    if kind not in ("dispute", "report") or status not in ("open", "resolved"):
        raise ApiError(400, "INVALID_FILTER", "请检查事项类型和处理状态")
    page, size = pagination()
    # 只读取工单、交易快照和公开昵称。管理员没有订单私信权限。
    if kind == "dispute":
        table = "order_disputes"
        fields = """c.dispute_id AS case_id, c.dispute_id, o.order_id, o.product_title,
                    o.deal_price, o.status AS order_status, b.nickname AS buyer_nickname,
                    IF(c.reporter_id=o.buyer_id,'buyer','seller') AS reporter_role"""
        joins = """JOIN orders o ON o.order_id=c.order_id
                   JOIN products p ON p.product_id=o.product_id
                   JOIN users b ON b.user_id=o.buyer_id"""
    else:
        table = "product_reports"
        fields = "c.report_id AS case_id, c.report_id, p.title AS product_title"
        joins = "JOIN products p ON p.product_id=c.product_id"
    date_sort = "c.created_at ASC, case_id ASC" if status == "open" else "c.resolved_at DESC, case_id DESC"
    with get_db().cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM {table} WHERE status=%s", (status,))
        total = cur.fetchone()["total"]
        cur.execute(f"""
            SELECT {fields}, p.product_id, p.status AS product_status, s.nickname AS seller_nickname,
                   r.nickname AS reporter_nickname, c.reason, c.created_at, c.status,
                   c.action, c.resolution, c.resolved_at, a.nickname AS resolver_nickname
              FROM {table} c {joins}
              JOIN users s ON s.user_id=p.seller_id
              JOIN users r ON r.user_id=c.reporter_id
              LEFT JOIN users a ON a.user_id=c.resolved_by
             WHERE c.status=%s ORDER BY {date_sort} LIMIT %s OFFSET %s
        """, (status, size, (page - 1) * size))
        rows = cur.fetchall()
    for row in rows:
        row["created_at"] = timestamp(row["created_at"])
        row["resolved_at"] = timestamp(row["resolved_at"])
        if kind == "dispute":
            row["deal_price"] = money(row["deal_price"])
    return page_result(rows, total, page, size)


def _resolve_dispute(case_id, admin_id, action, resolution):
    with get_db().cursor() as cur:
        cur.execute("SELECT order_id FROM order_disputes WHERE dispute_id=%s", (case_id,))
        dispute = cur.fetchone()
    if not dispute:
        raise ApiError(404, "CASE_NOT_FOUND", "争议不存在")
    order_id = dispute["order_id"]
    with _locked_order(order_id) as (cur, order):
        if admin_id in (order["buyer_id"], order["seller_id"]):
            raise ApiError(403, "FORBIDDEN", "不能处理自己参与的交易争议")
        if order["dispute_status"] != "open" or order["status"] != "pending":
            raise ApiError(409, "CASE_RESOLVED", "该争议已处理，请刷新")
        if action == "refund":
            _cancel(cur, order_id, admin_id, resolution=resolution)
        else:
            # 一条多表更新，让恢复计时和结案不可分割。旧订单没有超时限制，继续沿用。
            cur.execute("""
                UPDATE order_disputes d JOIN orders o ON d.order_id=o.order_id
                   SET d.status='resolved', d.action='dismiss', d.resolution=%s,
                       d.resolved_by=%s, d.resolved_at=NOW(),
                       o.expires_at=IF(o.expires_at IS NULL,NULL,NOW() + INTERVAL 48 HOUR)
                 WHERE d.dispute_id=%s AND d.status='open' AND o.status='pending'
            """, (resolution, admin_id, case_id))
            if not cur.rowcount:
                raise ApiError(409, "CASE_RESOLVED", "该争议已处理，请刷新")


def _resolve_report(case_id, admin_id, action, resolution):
    db = get_db()
    db.begin()
    try:
        with db.cursor() as cur:
            cur.execute("SELECT * FROM product_reports WHERE report_id=%s FOR UPDATE", (case_id,))
            report = cur.fetchone()
            if not report:
                raise ApiError(404, "CASE_NOT_FOUND", "举报不存在")
            if report["status"] != "open":
                raise ApiError(409, "CASE_RESOLVED", "举报已处理，请刷新")
            cur.execute("SELECT seller_id FROM products WHERE product_id=%s FOR UPDATE",
                        (report["product_id"],))
            seller_id = cur.fetchone()["seller_id"]
            if admin_id in (seller_id, report["reporter_id"]):
                raise ApiError(403, "FORBIDDEN", "不能处理与本人有关的举报")
            if action == "takedown":
                from .management import moderate_product
                moderate_product(cur, admin_id, report["product_id"], resolution)
            cur.execute("""
                UPDATE product_reports SET status='resolved', action=%s, resolution=%s,
                       resolved_by=%s, resolved_at=NOW() WHERE report_id=%s
            """, (action, resolution, admin_id, case_id))
        db.commit()
    except Exception:
        db.rollback()
        raise


@trade_bp.post("/admin/cases/<kind>/<int:case_id>/resolve")
def resolve_case(kind, case_id):
    admin_id = require_admin()["user_id"]
    case_id = positive_id(case_id, "case_id")
    data = body()
    allowed = {"dispute": ("refund", "dismiss"), "report": ("takedown", "dismiss")}
    if kind not in allowed or set(data) != {"action", "resolution"} or data["action"] not in allowed[kind]:
        raise ApiError(400, "INVALID_ACTION", "请提供有效处理方式和处理说明")
    action = data["action"]
    resolution = _text(data["resolution"], 255, "处理说明")
    if kind == "dispute":
        _resolve_dispute(case_id, admin_id, action, resolution)
    else:
        _resolve_report(case_id, admin_id, action, resolution)
    return {"case_id": case_id, "status": "resolved", "action": action}
