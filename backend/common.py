"""接口共用的参数检查和返回格式。"""
from datetime import timedelta, timezone

from flask import request


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "INVALID_BODY", "请提交 JSON 对象")
    return data


def positive_id(value, name="id"):
    # 浏览器的 JavaScript 整数必须能无损往返。
    if type(value) is not int or not 1 <= value <= 2**53 - 1:
        raise ApiError(400, "INVALID_ID", f"{name} 必须是正整数")
    return value


def pagination():
    def number(name, default, maximum):
        value = request.args.get(name, default)
        if (not value.isascii() or not value.isdigit() or len(value) > 16
                or not 1 <= int(value) <= maximum):
            raise ApiError(400, "INVALID_PAGE", f"{name} 必须是 1 至 {maximum} 的整数")
        return int(value)

    return number("page", "1", 2**53 - 1), number("page_size", "20", 100)


def page_result(items, total, page, size):
    return {"items": items, "total": total, "page": page, "page_size": size}


def money(value):
    return format(value, ".2f")


def timestamp(value):
    if value is None:
        return None
    local = timezone(timedelta(hours=8))
    if value.tzinfo is None:
        value = value.replace(tzinfo=local)
    return value.astimezone(local).isoformat(timespec="seconds")
