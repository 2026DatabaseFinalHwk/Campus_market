"""本人钱包与分页流水。"""

from ..auth import require_verified_student
from ..common import ApiError, money, page_result, pagination, timestamp
from ..db import get_db, read_snapshot
from . import trade_bp


@trade_bp.get("/wallet")
def wallet():
    user_id = require_verified_student()["user_id"]
    with get_db().cursor() as cursor:
        cursor.execute("SELECT available_balance, frozen_balance FROM wallets WHERE user_id=%s", (user_id,))
        row = cursor.fetchone()
    if row is None:
        raise ApiError(404, "WALLET_NOT_FOUND", "钱包不存在")
    return {field: money(value) for field, value in row.items()}


@trade_bp.get("/wallet/transactions")
def transactions():
    user_id = require_verified_student()["user_id"]
    page, size = pagination()
    offset = (page - 1) * size
    with read_snapshot() as cursor:
        # 流水与付款记录是多对一，计数不需要视图为每笔流水再查订单编号。
        cursor.execute("SELECT COUNT(*) AS total FROM wallet_transactions WHERE user_id=%s", (user_id,))
        total = cursor.fetchone()["total"]
        if offset >= total:
            return page_result([], total, page, size)
        cursor.execute(
            """SELECT transaction_id, kind, order_id, available_delta, frozen_delta,
                      available_after, frozen_after, remark, created_at
                 FROM v_wallet_ledger WHERE user_id=%s
                 ORDER BY created_at DESC, transaction_id DESC LIMIT %s OFFSET %s""",
            (user_id, size, offset),
        )
        items = cursor.fetchall()
    for row in items:
        for field in ("available_delta", "frozen_delta", "available_after", "frozen_after"):
            row[field] = money(row[field])
        row["created_at"] = timestamp(row["created_at"])
    return page_result(items, total, page, size)
