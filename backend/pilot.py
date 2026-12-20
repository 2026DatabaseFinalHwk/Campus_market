"""课程试用权限由服务器配置决定，不修改学生认证记录。"""

import json
import unicodedata

from flask import current_app

from .common import ApiError


def validate_ids(ids):
    if (type(ids) is not dict or set(ids) != {"admin", "seller", "buyer"}
            or any(type(number) is not int or not 1 <= number < 2**53 for number in ids.values())
            or len(set(ids.values())) != 3):
        raise ValueError("CM_COURSE_PILOT 必须包含 admin、seller、buyer 三个不同的有效正整数编号")
    return dict(ids)


def parse_ids(raw):
    def unique_keys(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("CM_COURSE_PILOT 中存在重复字段")
        return result

    try:
        return validate_ids(json.loads(raw, object_pairs_hook=unique_keys))
    except json.JSONDecodeError as exc:
        raise ValueError("CM_COURSE_PILOT 必须为完整的 JSON 对象") from exc


def matches(ids, row):
    return any(row["user_id"] == uid and row["username"] == "demo_" + key
               and row["role"] == ("admin" if key == "admin" else "user")
               for key, uid in ids.items())


def enabled():
    return "PILOT_IDS" in current_app.config


def reserved_username(name):
    return unicodedata.normalize("NFKC", name).strip().casefold().startswith("demo_")


def restricted_market():
    return enabled() or bool(current_app.config.get("SYSU_SSO"))


def can_login(row):
    ids = current_app.config.get("PILOT_IDS", {})
    if matches(ids, row):
        return True
    mode = current_app.config.get("SYSU_SSO")
    if mode:
        return (mode == "enabled" and row["role"] == "user" and row.get("is_verified")
                and row.get("verification_method") == "sso" and row["user_id"] not in ids.values()
                and not reserved_username(row["username"]))
    if not enabled():
        return True
    # 老用户可先登录、再核验邮箱。冒用内测名、名单编号异常或额外管理员一律不放行。
    return (current_app.config.get("EMAIL_REGISTRATION") is True
            and row["role"] == "user" and row["user_id"] not in ids.values()
            and not reserved_username(row["username"]))


def is_trader(row):
    """仅用于识别名单内的两个测试交易账号，不能用来给普通用户打测试标记。"""
    return enabled() and row["role"] == "user" and matches(current_app.config["PILOT_IDS"], row)


def can_trade(row):
    """交易资格与测试身份分离。账号停用、商品状态仍由各操作单独检查。"""
    return is_trader(row) or (bool(row["is_verified"]) and row["role"] == "user" and can_login(row))


def require_pair(buyer_id, seller_id):
    """限制纯内测配对。开放邮箱或统一认证后在新交易入口核验双方，保留历史订单结算与退款。"""
    if not enabled():
        return
    ids = current_app.config["PILOT_IDS"]
    if current_app.config.get("EMAIL_REGISTRATION") is True or current_app.config.get("SYSU_SSO") == "enabled":
        if ids["admin"] in (buyer_id, seller_id):
            raise ApiError(403, "PILOT_TRADE_RESTRICTED", "内测管理员不能参与交易")
    elif {buyer_id, seller_id} != {ids["buyer"], ids["seller"]}:
        raise ApiError(403, "PILOT_TRADE_RESTRICTED", "课程试用期间仅限两个测试账号互相交易")
