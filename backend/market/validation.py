"""商品发布与修改共用的字段规则。"""

import re
from decimal import Decimal
from urllib.parse import urlsplit

from ..common import ApiError, positive_id


# 与 frontend/market/campuses.js 保持一致。旧商品没有校区时不推测地点。
CAMPUSES = ("南校园", "北校园", "东校园", "深圳校区", "珠海校区")
CAMPUS_LABEL = "交易校区："
ITEM_CONDITIONS = ("全新", "几乎全新", "轻微使用痕迹", "明显使用痕迹", "需维修")


def campus_of(description):
    _, sep, name = (description or "").replace("\r\n", "\n").rstrip().rpartition("\n\n" + CAMPUS_LABEL)
    return name if sep and name in CAMPUSES else None


def price_bound(value):
    if value is None:
        return None
    if not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,2})?", value):
        raise ApiError(400, "INVALID_PRICE", "筛选价格必须为非负数，整数最多 8 位，小数最多 2 位")
    return Decimal(value)


def _image_url(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 1024:
        return False
    if "\\" in value or any(c.isspace() or ord(c) < 32 for c in value):
        return False
    if value.startswith("/"):
        return not value.startswith("//")
    try:
        url = urlsplit(value)
        return (
            url.scheme in ("http", "https") and bool(url.hostname)
            and url.username is None and url.port != 0
        )
    except ValueError:
        return False


def product_fields(data, *, creating):
    """返回可写的商品列及图片。修改时省略图片表示保留，空列表表示移除。"""
    required = {"title", "category_id", "description", "price"}
    allowed = required | {
        "campus", "image_urls", "listing_tag", "item_condition", "original_price", "negotiable", "meetup_location"
    }
    if not creating:
        allowed.add("status")
    if not data or data.keys() - allowed:
        raise ApiError(400, "INVALID_FIELDS", "请检查商品字段，卖家由当前登录账号确定")
    if creating and not required.issubset(data):
        raise ApiError(400, "MISSING_FIELDS", "请填写商品名称、分类、描述和价格")

    values = {}
    if "title" in data:
        title = data["title"]
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120:
            raise ApiError(400, "INVALID_TITLE", "商品名称需要 1 至 120 个字符")
        values["title"] = title.strip()
    if "category_id" in data:
        values["category_id"] = positive_id(data["category_id"], "category_id")
    if "campus" in data:
        campus = data["campus"]
        if campus is not None and campus not in CAMPUSES:
            raise ApiError(400, "INVALID_CAMPUS", "请选择有效的交易校区")
        values["campus"] = campus
    if "description" in data:
        text = data["description"]
        if not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > 65535:
            raise ApiError(400, "INVALID_DESCRIPTION", "商品描述不能为空或超过 65535 字节")
        # 只在兼容旧客户端时拆分末尾约定段落。普通 PATCH 不传校区即保留原值。
        legacy = campus_of(text)
        if legacy:
            values.setdefault("campus", legacy)
            text = text.replace("\r\n", "\n").rstrip().rpartition("\n\n" + CAMPUS_LABEL)[0]
            if not text.strip():
                raise ApiError(400, "INVALID_DESCRIPTION", "请填写商品描述")
        values["description"] = text.strip()
    for name in ("price", "original_price"):
        if name not in data:
            continue
        price = data[name]
        if name == "original_price" and price is None:
            values[name] = None
            continue
        if not isinstance(price, str) or not re.fullmatch(r"[0-9]{1,8}\.[0-9]{2}", price):
            raise ApiError(400, "INVALID_PRICE", "请传入非负金额，保留两位小数，如 30.00")
        values[name] = Decimal(price)
    if "item_condition" in data:
        condition = data["item_condition"]
        if condition is not None and condition not in ITEM_CONDITIONS:
            raise ApiError(400, "INVALID_CONDITION", "请选择有效的商品成色")
        values["item_condition"] = condition
    if "negotiable" in data:
        if not isinstance(data["negotiable"], bool):
            raise ApiError(400, "INVALID_NEGOTIABLE", "是否接受议价应为布尔值")
        values["negotiable"] = data["negotiable"]
    if "meetup_location" in data:
        location = data["meetup_location"]
        if location is not None and (not isinstance(location, str) or not 1 <= len(location.strip()) <= 100):
            raise ApiError(400, "INVALID_LOCATION", "面交地点需要 1 至 100 个字符")
        values["meetup_location"] = location.strip() if location is not None else None
    if "listing_tag" in data:
        tag = data["listing_tag"]
        if tag is not None and (not isinstance(tag, str) or len(tag.strip()) > 50):
            raise ApiError(400, "INVALID_TAG", "商品标签最多 50 个字符")
        values["listing_tag"] = (tag or "").strip() or None
    if "status" in data:
        if data["status"] not in ("on_sale", "offline"):
            raise ApiError(400, "INVALID_STATUS", "卖家只能上架或下架商品")
        values["status"] = data["status"]

    images = data.get("image_urls")
    if "image_urls" in data:
        if not isinstance(images, list) or len(images) > 9 or not all(map(_image_url, images)):
            raise ApiError(400, "INVALID_IMAGES", "最多 9 张图片，请使用 HTTP(S) 地址或以 / 开头的站内路径")
    return values, images
