"""管理员发放模拟余额和查询已完成交易。"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from flask import request

from ..auth import require_admin
from ..common import ApiError, body, money, positive_id
from ..db import get_db
from ..market.validation import campus_of
from . import trade_bp
from .procedures import amount, call, request_key


@trade_bp.post("/admin/recharge")
def recharge():
    admin = require_admin()
    data = body()
    if data.keys() - {"user_id", "amount", "request_key", "remark"}:
        raise ApiError(400, "INVALID_FIELDS", "充值只需收款人编号、金额、请求标识和可选备注")
    recipient = positive_id(data.get("user_id"), "user_id")
    value = amount(data.get("amount"), top_up=True)
    key = request_key(data.get("request_key"))
    remark = data.get("remark")
    if remark is not None and (not isinstance(remark, str) or len(remark) > 255):
        raise ApiError(400, "INVALID_REMARK", "备注须为不超过 255 字的文本")

    with get_db().cursor() as cursor:
        cursor.execute("SELECT is_verified FROM users WHERE user_id=%s", (recipient,))
        target = cursor.fetchone()
    if target is None:
        raise ApiError(404, "USER_NOT_FOUND", "收款用户不存在")
    if not target["is_verified"]:
        raise ApiError(409, "TARGET_NOT_VERIFIED", "收款用户尚未完成学生认证")
    result = call(
        "CALL sp_admin_top_up(%s,%s,%s,%s,%s)",
        (admin["user_id"], recipient, value, key, remark),
    )
    for field in ("available_balance", "frozen_balance"):
        result[field] = money(result[field])
    return result


def _day(name):
    raw = request.args.get(name, "")
    try:
        day = date.fromisoformat(raw)
        if day.isoformat() != raw or day.year < 1000:
            raise ValueError
        return day
    except ValueError:
        raise ApiError(400, "INVALID_DATE_RANGE", "请使用有效的 YYYY-MM-DD 格式日期") from None


@trade_bp.get("/admin/statistics")
def statistics():
    require_admin()
    start, end = _day("start_date"), _day("end_date")
    if start > end:
        raise ApiError(400, "INVALID_DATE_RANGE", "开始日期不能晚于结束日期")
    if (end - start).days >= 366:
        raise ApiError(400, "INVALID_DATE_RANGE", "每次最多查看 366 个自然日，请缩小日期区间")
    # 以 +08:00 下的完成时间统计，含结束日当天。充值和取消订单不计入成交额。
    with get_db().cursor() as cursor:
        cursor.execute(
            """SELECT o.deal_price, o.completed_at, o.campus_snapshot, o.category_snapshot,
                      p.description, c.category_name
                 FROM orders AS o
                 LEFT JOIN products AS p ON p.product_id=o.product_id
                 LEFT JOIN categories AS c ON c.category_id=p.category_id
                WHERE o.status='completed' AND o.completed_at BETWEEN %s AND %s
                ORDER BY o.completed_at, o.order_id""",
            (datetime.combine(start, time.min), datetime.combine(end, time.max)),
        )
        rows = cursor.fetchall()
    daily = {
        (start + timedelta(days=offset)).isoformat(): {"completed_orders": 0, "turnover": Decimal("0")}
        for offset in range((end - start).days + 1)
    }
    categories, campuses = {}, {}
    total = Decimal("0")
    legacy_orders = 0
    for row in rows:
        value = Decimal(str(row["deal_price"]))
        completed = row["completed_at"]
        day = completed.date().isoformat() if isinstance(completed, datetime) else str(completed)[:10]
        category = row["category_snapshot"] or row["category_name"] or "未标注"
        campus = row["campus_snapshot"] or campus_of(row["description"]) or "未标注"
        legacy_orders += int(row["category_snapshot"] is None or row["campus_snapshot"] is None)
        total += value
        for target, key in ((daily, day), (categories, category), (campuses, campus)):
            entry = target.setdefault(key, {"completed_orders": 0, "turnover": Decimal("0")})
            entry["completed_orders"] += 1
            entry["turnover"] += value

    def share(value, denominator):
        if not denominator:
            return 0.0
        return float((Decimal(value) * 100 / Decimal(denominator)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP))

    def groups(data, name):
        return [{name: label, "completed_orders": item["completed_orders"],
                 "turnover": money(item["turnover"]),
                 "count_share": share(item["completed_orders"], len(rows)),
                 "turnover_share": share(item["turnover"], total)}
                for label, item in sorted(data.items(), key=lambda pair: (-pair[1]["turnover"], pair[0]))]

    return {
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "completed_orders": len(rows), "turnover": money(total),
        "daily": [{"date": day, "completed_orders": item["completed_orders"],
                   "turnover": money(item["turnover"])} for day, item in daily.items()],
        "categories": groups(categories, "category_name"), "campuses": groups(campuses, "campus"),
        "legacy_orders": legacy_orders,
        "grouping_note": "部分历史订单按商品当前分类和校区归组。" if legacy_orders else "按成交订单的分类和校区统计。",
    }
