"""交易写入只调用 004、006、013 的存储过程，事务、行锁、请求去重由 MySQL 负责。"""

import re
from decimal import Decimal

import pymysql

from ..common import ApiError
from ..db import get_db


def request_key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", value):
        raise ApiError(400, "INVALID_REQUEST_KEY", "请求标识格式不正确")
    return value


def amount(value, *, top_up=False):
    # 商品支持免费赠送。充值上限与钱包 DECIMAL(12,2) 一致。
    if top_up:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,10}\.[0-9]{2}", value) or Decimal(value) <= 0:
            raise ApiError(400, "INVALID_AMOUNT", "充值金额须大于零，最多十位整数和两位小数")
    elif not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,8}\.[0-9]{2}", value):
        raise ApiError(400, "INVALID_PRICE", "确认价格须为非负金额，最多八位整数和两位小数")
    return Decimal(value)


# 只转译已知业务错误，避免把 SQL 语句或数据库内部信息发给浏览器。
_KEY_CONFLICT = (409, "REQUEST_KEY_CONFLICT", "同一请求标识已用于其他参数")
_BUSINESS_ERRORS = {
    "Request key was already used with different purchase data": _KEY_CONFLICT,
    "Request key was already used with different top-up data": _KEY_CONFLICT,
    "Product does not exist": (404, "PRODUCT_NOT_FOUND", "商品不存在"),
    "A seller cannot buy their own product": (409, "OWN_PRODUCT", "不能购买自己发布的商品"),
    "Product is no longer available": (409, "PRODUCT_NOT_AVAILABLE", "商品当前不可购买"),
    "Product price changed; refresh before purchasing": (409, "PRICE_CHANGED", "价格已变化，请重新确认"),
    "Insufficient available balance": (409, "INSUFFICIENT_BALANCE", "可用余额不足"),
    "Order does not exist": (404, "ORDER_NOT_FOUND", "订单不存在"),
    "Only the buyer can confirm receipt": (403, "FORBIDDEN", "只有买家可以确认收货"),
    "Only buyer, seller or administrator can cancel this order": (403, "FORBIDDEN", "无权取消此订单"),
    "Only a pending order with held payment can be completed": (409, "ORDER_STATUS_CONFLICT", "当前订单无法确认收货"),
    "Only a pending order with held payment can be cancelled": (409, "ORDER_STATUS_CONFLICT", "当前订单无法取消"),
    "Legacy order has no wallet payment; cannot settle it": (409, "ORDER_STATUS_CONFLICT", "旧订单没有钱包付款记录，无法结算"),
    "Legacy order has no wallet payment; cannot refund it": (409, "ORDER_STATUS_CONFLICT", "旧订单没有钱包付款记录，无法退款"),
    "Order dispute pending": (409, "DISPUTE_OPEN", "争议处理期间暂停确认收货和取消订单"),
    "Order already reviewed": (409, "ALREADY_REVIEWED", "该订单已经评价过"),
    "Only an administrator can top up a wallet": (403, "ADMIN_REQUIRED", "只有管理员可以充值"),
    "Target wallet does not exist": (404, "WALLET_NOT_FOUND", "收款钱包不存在"),
    "Buyer or seller wallet does not exist": (404, "WALLET_NOT_FOUND", "买家或卖家钱包不存在"),
    "Wallet capacity exceeded": (409, "WALLET_CAPACITY_EXCEEDED", "钱包余额超过上限"),
    "Seller wallet capacity exceeded": (409, "WALLET_CAPACITY_EXCEEDED", "卖家余额超过上限"),
}


def call(sql, params):
    """sql 只能取自后端固定的 CALL 语句，所有参数均单独绑定。"""
    try:
        with get_db().cursor() as cursor:
            cursor.execute(sql, params)
            result = cursor.fetchone()
            # CALL 末尾还有一个空结果集，读完再复用连接。
            while cursor.nextset():
                pass
            return result
    except pymysql.MySQLError as exc:
        number, message = exc.args[:2]
        if number == 1644 and message in _BUSINESS_ERRORS:
            raise ApiError(*_BUSINESS_ERRORS[message]) from exc
        # 同一管理员同时用同一标识给不同钱包充值时，两个事务可能同时
        # 通过查重，最终只有一个能写入唯一索引。
        if number == 1062 and "uk_wallet_transactions_top_up" in message:
            raise ApiError(*_KEY_CONFLICT) from exc
        raise
