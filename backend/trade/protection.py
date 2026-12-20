"""面交超时、订单争议与商品举报。资金变化统一交给已有钱包过程。"""

from contextlib import contextmanager

import pymysql
from flask import current_app, request

from .. import pilot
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
                SELECT o.order_id, o.buyer_id, p.seller_id, o.status, o.delivered_at,
                       o.expires_at <= NOW() AS expired, pay.status AS payment_status,
                       d.dispute_id, d.post_delivery, d.status AS dispute_status
                  FROM orders o JOIN products p ON p.product_id=o.product_id
                  LEFT JOIN payments pay ON pay.order_id=o.order_id
                  LEFT JOIN order_disputes d ON d.dispute_id=(
                      SELECT MAX(dx.dispute_id) FROM order_disputes dx WHERE dx.order_id=o.order_id
                  )
                 WHERE o.order_id=%s
            """, (order_id,))
            row = cur.fetchone()
            if not row:
                raise ApiError(404, "ORDER_NOT_FOUND", "订单不存在")
            pilot.require_pair(row["buyer_id"], row["seller_id"])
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
        if order["delivered_at"]:
            # 以申报交付的卖家作为关联方，系统发起的案件单独标记，前端不归因给卖家。
            cur.execute("""
                INSERT INTO order_disputes(order_id, reporter_id, reason, post_delivery, system_opened)
                VALUES (%s,%s,'卖家已申报交付，买家未在 48 小时内确认。请双方补充面交情况。',1,1)
            """, (order["order_id"], order["seller_id"]))
            return {"dispute_id": cur.lastrowid, "status": "open"}
        return _cancel(cur, order["order_id"], order["buyer_id"], expiry=True)
    return None


def _check_expiry(cur, order):
    result = _expire(cur, order)
    if result and order["delivered_at"]:
        raise ApiError(409, "DISPUTE_OPEN", "收货确认已超时，款项继续冻结，请在争议中补充说明")
    return result


def sweep_expired(limit=50):
    """未交付订单超时退款，已申报交付订单超时进入管理员队列。"""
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
                current_app.logger.exception("超时检查未完成，订单 %s", candidate["order_id"])
        except pymysql.MySQLError:
            current_app.logger.exception("超时检查未完成，订单 %s", candidate["order_id"])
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
        expired = _check_expiry(cur, order)
        if expired:
            if complete:
                raise ApiError(409, "ORDER_EXPIRED", "订单已超时，冻结款项已退回")
            return expired
        if complete:
            return call("CALL sp_complete_order(%s,%s)", (user_id, order_id))
        if order["status"] == "pending" and order["delivered_at"]:
            raise ApiError(409, "DELIVERY_REPORTED", "卖家已申报交付，无法直接取消。如有异议，请申请管理员介入")
        return _cancel(cur, order_id, user_id, admin_reason=reason)


@trade_bp.post("/orders/<int:order_id>/deliver")
def report_delivery(order_id):
    """卖家标记交付，不放款。相同请求重试不会重置期限。"""
    user_id = require_user()["user_id"]
    order_id = positive_id(order_id, "order_id")
    if request.get_data() and body():
        raise ApiError(400, "INVALID_FIELDS", "申报交付不需要额外参数")
    with _locked_order(order_id) as (cur, order):
        if user_id != order["seller_id"]:
            raise ApiError(403, "FORBIDDEN", "只有卖家可以申报交付")
        if order["status"] != "pending" or order["payment_status"] != "held":
            raise ApiError(409, "ORDER_STATUS_CONFLICT", "仅能对冻结中的订单申报交付")
        if order["dispute_status"] == "open":
            raise ApiError(409, "DISPUTE_OPEN", "争议处理期间无法申报交付")
        if _check_expiry(cur, order):
            raise ApiError(409, "ORDER_EXPIRED", "订单已超时，冻结款项已退回，请勿继续交付")
        if not order["delivered_at"]:
            cur.execute("""
                UPDATE orders SET delivered_at=NOW()
                 WHERE order_id=%s AND status='pending' AND delivered_at IS NULL
                   AND (expires_at IS NULL OR expires_at>NOW())
            """, (order_id,))
            if not cur.rowcount:
                raise ApiError(409, "ORDER_STATUS_CONFLICT", "交付期限或订单状态已变化，请刷新订单")
        cur.execute("SELECT delivered_at,expires_at FROM orders WHERE order_id=%s", (order_id,))
        row = cur.fetchone()
        return {"order_id": order_id, "delivered_at": timestamp(row["delivered_at"]),
                "expires_at": timestamp(row["expires_at"])}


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
        if _check_expiry(cur, order):
            raise ApiError(409, "ORDER_EXPIRED", "订单已超时，冻结款项已退回")
        delivered = int(order["delivered_at"] is not None)
        if order["dispute_id"] and (order["post_delivery"] == delivered or order["dispute_status"] == "open"):
            raise ApiError(409, "DISPUTE_EXISTS", "每个交付阶段只允许发起一次争议")
        cur.execute("INSERT INTO order_disputes(order_id, reporter_id, reason, post_delivery) VALUES (%s,%s,%s,%s)",
                    (order_id, user_id, reason, delivered))
        return {"dispute_id": cur.lastrowid, "status": "open"}, 201


@trade_bp.post("/orders/<int:order_id>/disputes/statement")
def add_statement(order_id):
    user_id = require_user()["user_id"]
    order_id = positive_id(order_id, "order_id")
    data = body()
    if set(data) != {"statement", "dispute_id"}:
        raise ApiError(400, "INVALID_FIELDS", "请提交争议编号和说明")
    disputed = positive_id(data["dispute_id"], "dispute_id")
    statement = _text(data["statement"], 500, "争议说明")
    with _locked_order(order_id) as (cur, order):
        if user_id not in (order["buyer_id"], order["seller_id"]):
            raise ApiError(403, "FORBIDDEN", "只有交易双方可以提交说明")
        if order["dispute_id"] != disputed or order["dispute_status"] != "open":
            raise ApiError(409, "CASE_RESOLVED", "当前争议已处理或不存在，请刷新")
        field = "buyer_statement" if user_id == order["buyer_id"] else "seller_statement"
        cur.execute(f"SELECT {field} AS previous FROM order_disputes WHERE dispute_id=%s", (disputed,))
        previous = cur.fetchone()["previous"]
        if previous is not None and previous != statement:
            raise ApiError(409, "STATEMENT_EXISTS", "每位参与人仅可补充一次说明")
        if previous is None:
            cur.execute(f"UPDATE order_disputes SET {field}=%s WHERE dispute_id=%s AND status='open'",
                        (statement, disputed))
        return {"dispute_id": disputed, field: statement}


@trade_bp.post("/reports")
def report_product():
    user_id = require_user()["user_id"]
    data = body()
    if set(data) != {"product_id", "reason"}:
        raise ApiError(400, "INVALID_FIELDS", "只需提交商品编号和举报原因")
    product_id = positive_id(data["product_id"], "product_id")
    reason = _text(data["reason"], 500, "举报原因")
    with get_db().cursor() as cur:
        cur.execute("""SELECT seller_id FROM products
                       WHERE product_id=%s AND status<>'offline' AND moderation_reason IS NULL""",
                    (product_id,))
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
    admin_id = require_admin()["user_id"]
    kind = request.args.get("kind", "dispute")
    status = request.args.get("status", "open")
    if kind not in ("dispute", "report") or status not in ("open", "resolved"):
        raise ApiError(400, "INVALID_FILTER", "请检查事项类型和处理状态")
    page, size = pagination()
    # 只读取工单、交易快照和公开昵称。管理员没有订单私信权限。
    if kind == "dispute":
        table = "order_disputes"
        party = "o.buyer_id"
        fields = """c.dispute_id AS case_id, c.dispute_id, o.order_id, o.product_title,
                    o.deal_price, o.status AS order_status, b.nickname AS buyer_nickname,
                    IF(c.post_delivery,o.delivered_at,NULL) AS delivered_at,
                    c.buyer_statement, c.seller_statement,
                    CASE WHEN c.system_opened THEN 'system' WHEN c.reporter_id=o.buyer_id THEN 'buyer'
                         ELSE 'seller' END AS reporter_role"""
        joins = """JOIN orders o ON o.order_id=c.order_id
                   JOIN products p ON p.product_id=o.product_id
                   JOIN users b ON b.user_id=o.buyer_id"""
    else:
        table = "product_reports"
        party = "c.reporter_id"
        fields = "c.report_id AS case_id, c.report_id, p.title AS product_title, p.moderation_reason"
        joins = "JOIN products p ON p.product_id=c.product_id"
    date_sort = "c.created_at ASC, case_id ASC" if status == "open" else "c.resolved_at DESC, case_id DESC"
    with get_db().cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM {table} WHERE status=%s", (status,))
        total = cur.fetchone()["total"]
        cur.execute(f"""
            SELECT {fields}, p.product_id, p.status AS product_status, s.nickname AS seller_nickname,
                   p.moderation_reason IS NOT NULL AS product_hidden,
                   %s NOT IN (p.seller_id,{party}) AS independent_admin,
                   r.nickname AS reporter_nickname, c.reason, c.created_at, c.status,
                   c.action, c.resolution, c.resolved_at, a.nickname AS resolver_nickname
              FROM {table} c {joins}
              JOIN users s ON s.user_id=p.seller_id
              JOIN users r ON r.user_id=c.reporter_id
              LEFT JOIN users a ON a.user_id=c.resolved_by
             WHERE c.status=%s ORDER BY {date_sort} LIMIT %s OFFSET %s
        """, (admin_id, status, size, (page - 1) * size))
        rows = cur.fetchall()
    for row in rows:
        row["created_at"] = timestamp(row["created_at"])
        row["resolved_at"] = timestamp(row["resolved_at"])
        row["product_hidden"] = bool(row["product_hidden"])
        row["independent_admin"] = bool(row["independent_admin"])
        if kind == "dispute":
            row["deal_price"] = money(row["deal_price"])
            row["delivered_at"] = timestamp(row["delivered_at"])
            if row["reporter_role"] == "system":
                row["reporter_nickname"] = "系统"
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
        if order["dispute_id"] != case_id or order["dispute_status"] != "open" or order["status"] != "pending":
            raise ApiError(409, "CASE_RESOLVED", "该争议已处理，请刷新")
        if action == "refund":
            _cancel(cur, order_id, admin_id, resolution=resolution)
        elif order["delivered_at"]:
            if action != "settle":
                raise ApiError(409, "INVALID_ACTION", "已申报交付的争议须明确裁决退款或结算")
            # 004 要求传买家编号。015 的触发器将账本、状态日志与裁决归属实际处理的管理员。
            cur.execute("SET @cm_settle_order=%s, @cm_settle_admin=%s, @cm_resolution=%s",
                        (order_id, admin_id, resolution))
            try:
                call("CALL sp_complete_order(%s,%s)", (order["buyer_id"], order_id))
            finally:
                cur.execute("SET @cm_settle_order=NULL, @cm_settle_admin=NULL, @cm_resolution=NULL")
        elif action != "dismiss":
            raise ApiError(409, "INVALID_ACTION", "未申报交付的争议不能直接放款")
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
            cur.execute("SELECT seller_id,status,moderation_reason FROM products WHERE product_id=%s FOR UPDATE",
                        (report["product_id"],))
            product = cur.fetchone()
            if admin_id in (product["seller_id"], report["reporter_id"]):
                raise ApiError(403, "FORBIDDEN", "不能处理与本人有关的举报")
            if action in ("takedown", "hide"):
                from .management import moderate_product
                # 按锁定后的状态处理。核查期间可能已经下单、成交，或有另一条举报先结案。
                if product["status"] in ("reserved", "sold") or product["moderation_reason"] is not None:
                    action = "hide"
                moderate_product(cur, admin_id, report["product_id"], resolution, report=True)
            cur.execute("""
                UPDATE product_reports SET status='resolved', action=%s, resolution=%s,
                       resolved_by=%s, resolved_at=NOW() WHERE report_id=%s
            """, (action, resolution, admin_id, case_id))
        db.commit()
        return action
    except Exception:
        db.rollback()
        raise


@trade_bp.post("/admin/cases/<kind>/<int:case_id>/resolve")
def resolve_case(kind, case_id):
    admin_id = require_admin()["user_id"]
    case_id = positive_id(case_id, "case_id")
    data = body()
    allowed = {"dispute": ("refund", "dismiss", "settle"), "report": ("takedown", "hide", "dismiss")}
    if kind not in allowed or set(data) != {"action", "resolution"} or data["action"] not in allowed[kind]:
        raise ApiError(400, "INVALID_ACTION", "请提供有效处理方式和处理说明")
    action = data["action"]
    resolution = _text(data["resolution"], 255, "处理说明")
    if kind == "dispute":
        _resolve_dispute(case_id, admin_id, action, resolution)
    else:
        action = _resolve_report(case_id, admin_id, action, resolution)
    return {"case_id": case_id, "status": "resolved", "action": action}
