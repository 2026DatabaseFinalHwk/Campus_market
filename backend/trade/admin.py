"""管理员发放模拟余额和查询已完成交易。"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from flask import request

from .. import pilot
from ..auth import require_admin
from ..common import ApiError, body, money, positive_id
from ..db import get_db
from . import trade_bp
from .procedures import amount, call, request_key


@trade_bp.post("/admin/recharge")
def recharge():
    admin = require_admin()
    data = body()
    if data.keys() - {"user_id", "amount", "request_key", "remark"}:
        raise ApiError(400, "INVALID_FIELDS", "充值只需收款人编号、金额、请求标识和可选备注")
    recipient = positive_id(data.get("user_id"), "user_id")
    if recipient == admin["user_id"]:
        raise ApiError(403, "SELF_RECHARGE_FORBIDDEN", "管理员不能给自己充值，请填写其他用户的编号")
    value = amount(data.get("amount"), top_up=True)
    key = request_key(data.get("request_key"))
    remark = data.get("remark")
    if remark is not None and (not isinstance(remark, str) or len(remark) > 255):
        raise ApiError(400, "INVALID_REMARK", "备注须为不超过 255 字的文本")

    with get_db().cursor() as cursor:
        cursor.execute("SELECT user_id, username, role, is_verified, verification_method, is_suspended FROM users WHERE user_id=%s",
                       (recipient,))
        target = cursor.fetchone()
    if target is None:
        raise ApiError(404, "USER_NOT_FOUND", "收款用户不存在")
    if pilot.restricted_market():
        if not pilot.can_trade(target) or target["is_suspended"]:
            raise ApiError(403, "PILOT_TRADE_RESTRICTED", "只能给有交易资格且未停用的用户充值")
    elif not target["is_verified"]:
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


# 先按三个维度压缩，再分别汇总。单条语句保证三个维度读取同一快照，避免联调时
# 另一位同学恰好确认收货而导致统计总计不一致。仅历史订单才回查当前商品资料。
STATISTICS_SQL = """
    WITH summary AS (
        SELECT DATE(o.completed_at) AS trade_day,
               COALESCE(o.category_snapshot,c.category_name,'未标注') AS category_label,
               COALESCE(o.campus_snapshot,p.campus,'未标注') AS campus_label,
               COUNT(*) AS n, SUM(o.deal_price) AS paid,
               SUM(o.category_snapshot IS NULL OR o.campus_snapshot IS NULL) AS legacy
          FROM orders AS o
          LEFT JOIN products p ON p.product_id=o.product_id
               AND (o.category_snapshot IS NULL OR o.campus_snapshot IS NULL)
          LEFT JOIN categories c ON c.category_id=p.category_id AND o.category_snapshot IS NULL
         WHERE o.status='completed' AND o.completed_at BETWEEN %s AND %s
         GROUP BY trade_day, category_label, campus_label
    )
    SELECT 'daily' AS dimension, CAST(trade_day AS CHAR) AS label,
           SUM(n) AS completed_orders, SUM(paid) AS turnover, SUM(legacy) AS legacy_orders
      FROM summary GROUP BY trade_day
    UNION ALL
    SELECT 'categories', category_label, SUM(n), SUM(paid), 0 FROM summary GROUP BY category_label
    UNION ALL
    SELECT 'campuses', campus_label, SUM(n), SUM(paid), 0 FROM summary GROUP BY campus_label
"""


# 上期只查订单表，沿用 (status, completed_at) 范围条件。半开区间避免重复计入本期零点。
STATISTICS_WITH_PREVIOUS_SQL = STATISTICS_SQL + """
    UNION ALL
    SELECT 'previous', '', COUNT(*), COALESCE(SUM(deal_price), 0), 0
      FROM orders
     WHERE status='completed' AND completed_at >= %s AND completed_at < %s
"""


def _totals(count, total):
    # 分母为零时没有均价，须与免费赠送的零元订单区分。
    average = (total / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if count else None
    return {
        "completed_orders": count, "turnover": money(total),
        "average_order_amount": money(average) if average is not None else None,
    }


@trade_bp.get("/admin/statistics")
def statistics():
    require_admin()
    start, end = _day("start_date"), _day("end_date")
    if start > end:
        raise ApiError(400, "INVALID_DATE_RANGE", "开始日期不能晚于结束日期")
    days = (end - start).days + 1
    if days > 366:
        raise ApiError(400, "INVALID_DATE_RANGE", "每次最多查看 366 个自然日，请缩小日期区间")
    # 以 +08:00 下的完成时间统计，含结束日当天。充值和取消订单不计入成交额。
    previous_start = start - timedelta(days=days)
    bounds = (datetime.combine(start, time.min), datetime.combine(end, time.max))
    with get_db().cursor() as cursor:
        if previous_start.year >= 1000:
            cursor.execute(STATISTICS_WITH_PREVIOUS_SQL, bounds + (
                datetime.combine(previous_start, time.min), bounds[0],
            ))
        else:
            cursor.execute(STATISTICS_SQL, bounds)
        rows = cursor.fetchall()
    daily = {
        (start + timedelta(days=offset)).isoformat(): {"completed_orders": 0, "turnover": Decimal("0")}
        for offset in range(days)
    }
    categories, campuses = {}, {}
    dimensions = {"daily": daily, "categories": categories, "campuses": campuses}
    legacy_orders = 0
    previous = None
    for row in rows:
        if row["dimension"] == "previous":
            previous = {
                "start_date": previous_start.isoformat(),
                "end_date": (start - timedelta(days=1)).isoformat(),
                **_totals(int(row["completed_orders"]), Decimal(str(row["turnover"]))),
            }
            continue
        dimensions[row["dimension"]][row["label"]] = {
            "completed_orders": int(row["completed_orders"]), "turnover": Decimal(str(row["turnover"]))
        }
        legacy_orders += int(row["legacy_orders"])
    total = sum((item["turnover"] for item in daily.values()), Decimal("0"))
    completed_orders = sum(item["completed_orders"] for item in daily.values())

    def share(value, denominator):
        if not denominator:
            return 0.0
        return float((Decimal(value) * 100 / Decimal(denominator)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP))

    def groups(data, name):
        return [{name: label, "completed_orders": item["completed_orders"],
                 "turnover": money(item["turnover"]),
                 "count_share": share(item["completed_orders"], completed_orders),
                 "turnover_share": share(item["turnover"], total)}
                for label, item in sorted(data.items(), key=lambda pair: (-pair[1]["turnover"], pair[0]))]

    return {
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        **_totals(completed_orders, total), "previous_period": previous,
        "daily": [{"date": day, "completed_orders": item["completed_orders"],
                   "turnover": money(item["turnover"])} for day, item in daily.items()],
        "categories": groups(categories, "category_name"), "campuses": groups(campuses, "campus"),
        "legacy_orders": legacy_orders,
        "grouping_note": "部分历史订单按商品当前分类和校区归组。" if legacy_orders else "按成交订单的分类和校区统计。",
    }
