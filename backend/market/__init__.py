"""商品、分类和收藏接口。应用入口统一加 /api 前缀。"""

from flask import Blueprint, current_app, request
from pymysql.err import IntegrityError

from .. import pilot
from ..auth import current_user, require_new_trade, require_user
from ..common import ApiError, body, money, page_result, pagination, positive_id, timestamp
from ..db import get_db, read_snapshot
from .validation import CAMPUSES, ITEM_CONDITIONS, price_bound, product_fields

market_bp = Blueprint("market", __name__)


@market_bp.get("/categories")
def categories():
    with get_db().cursor() as cur:
        cur.execute("SELECT category_id, category_name FROM categories ORDER BY category_id")
        items = cur.fetchall()
    return page_result(items, len(items), 1, len(items) or 1)


_CARD_FIELDS = """
    p.product_id, p.seller_id, p.category_id, p.title, p.campus,
    p.listing_tag, p.price, p.status, p.created_at, p.updated_at,
    p.item_condition, p.original_price, p.negotiable,
    p.moderation_reason, u.is_suspended AS seller_suspended, u.role AS seller_role,
    u.username AS seller_username, u.is_verified AS seller_verified, u.verification_method AS seller_method,
    EXISTS(SELECT 1 FROM favorites f
           WHERE f.product_id=p.product_id AND f.user_id=%s) AS is_favorite
"""
_FIELDS = _CARD_FIELDS + ", p.description, p.meetup_location"


def _product(row, user_id):
    blocked = row.pop("seller_suspended") or row["moderation_reason"] is not None
    if user_id != row["seller_id"]:
        row.pop("moderation_reason")
    if blocked and row["status"] == "on_sale":
        row["status"] = "offline"
    # 仅在服务端核对卖家身份，不向访客披露登录名和核验信息。
    seller = {"user_id": row["seller_id"], "role": row.pop("seller_role"),
              "username": row.pop("seller_username"), "is_verified": row.pop("seller_verified"),
              "verification_method": row.pop("seller_method")}
    row["can_purchase"] = row["status"] == "on_sale" and not (
        current_app.config["DEMO_VERIFICATION"] and seller["role"] == "admin"
    )
    if pilot.restricted_market():
        row["can_purchase"] = (row["can_purchase"] and pilot.can_trade(seller)
                               and (not pilot.enabled() or user_id != current_app.config["PILOT_IDS"]["admin"]))
    row["negotiable"] = bool(row["negotiable"])
    if row["original_price"] is not None:
        row["original_price"] = money(row["original_price"])
    row["is_favorite"] = bool(row["is_favorite"])
    row["price"] = money(row["price"])
    row["created_at"] = timestamp(row["created_at"])
    row["updated_at"] = timestamp(row["updated_at"])
    return row


def _public_listings():
    clause = """FROM products p JOIN users u ON u.user_id=p.seller_id
                WHERE p.status='on_sale' AND p.moderation_reason IS NULL AND u.is_suspended=0"""
    if current_app.config["DEMO_VERIFICATION"]:
        clause += " AND u.role<>'admin'"
    return clause


def _filter_enabled(name):
    value = request.args.get(name, "")
    if value not in ("", "0", "1"):
        raise ApiError(400, "INVALID_FILTER", f"{name} 筛选参数只能是 0 或 1")
    return value == "1"


def _market_query():
    order = {
        "latest": "p.created_at DESC, p.product_id DESC",
        "price_asc": "p.price ASC, p.created_at DESC, p.product_id DESC",
        "price_desc": "p.price DESC, p.created_at DESC, p.product_id DESC",
    }.get(request.args.get("sort", "latest"))
    if not order:
        raise ApiError(400, "INVALID_SORT", "请选择最新发布、价格从低到高或从高到低")
    clause = _public_listings()
    args = []
    if "category_id" in request.args:
        category = request.args["category_id"]
        if not (category.isascii() and category.isdecimal() and 1 <= len(category) <= 16):
            raise ApiError(400, "INVALID_CATEGORY", "分类编号必须是正整数")
        clause += " AND p.category_id=%s"
        args.append(positive_id(int(category), "category_id"))
    keyword = request.args.get("q", "").strip()
    if len(keyword) > 120:
        raise ApiError(400, "INVALID_QUERY", "搜索关键词最多 120 个字符")
    if keyword:
        clause += """ AND (INSTR(p.title,%s)>0 OR INSTR(p.description,%s)>0
                       OR INSTR(p.listing_tag,%s)>0 OR INSTR(p.campus,%s)>0)"""
        args.extend([keyword] * 4)
    if "campus" in request.args:
        campus = request.args["campus"]
        if campus not in CAMPUSES:
            raise ApiError(400, "INVALID_CAMPUS", "请选择有效的交易校区")
        clause += " AND p.campus=%s"
        args.append(campus)
    condition = request.args.get("item_condition")
    if condition:
        if condition not in ITEM_CONDITIONS:
            raise ApiError(400, "INVALID_CONDITION", "请选择有效的商品成色")
        clause += " AND p.item_condition=%s"
        args.append(condition)
    if _filter_enabled("negotiable"):
        # 与卡片上的可议价标记一致，零元赠送商品不接受报价。
        clause += " AND p.negotiable=1 AND p.price>0"
    if _filter_enabled("free"):
        clause += " AND p.price=0"
    low = price_bound(request.args.get("min_price"))
    high = price_bound(request.args.get("max_price"))
    if low is not None and high is not None and low > high:
        raise ApiError(400, "INVALID_PRICE_RANGE", "最低价不能高于最高价")
    if low is not None:
        clause += " AND p.price>=%s"
        args.append(low)
    if high is not None:
        clause += " AND p.price<=%s"
        args.append(high)
    return clause, args, order


def _page_keys(source, clause, order):
    # 列表由商品驱动，允许 MySQL 沿在售时间、价格或校区索引读够一页即停。
    # 只固定集市分页的连接顺序，精确计数及收藏列表仍由优化器选择驱动表。
    select = "SELECT STRAIGHT_JOIN" if source == "market" else "SELECT"
    sort_time = "fav.created_at" if source == "favorites" else "p.created_at"
    return (f"{select} p.product_id, {sort_time} AS sort_time {clause} "
            f"ORDER BY {order} LIMIT %s OFFSET %s")


def _cards_sql(fields, keys, page_order):
    return f"""SELECT {fields},
                  (SELECT i.image_url FROM product_images i WHERE i.product_id=p.product_id
                   ORDER BY i.sort_order, i.image_id LIMIT 1) AS image_url
              FROM ({keys}) selected
              JOIN products p ON p.product_id=selected.product_id
              JOIN users u ON u.user_id=p.seller_id
              ORDER BY {page_order}"""


def _list(source):
    user = current_user() if source == "market" else require_user()
    user_id = user["user_id"] if user else None
    page, size = pagination()
    order = "p.created_at DESC, p.product_id DESC"
    if source == "mine":
        clause = "FROM products p JOIN users u ON u.user_id=p.seller_id WHERE p.seller_id=%s"
        args = [user_id]
    elif source == "favorites":
        clause = """FROM favorites fav JOIN products p ON fav.product_id=p.product_id
                    JOIN users u ON u.user_id=p.seller_id WHERE fav.user_id=%s
                      AND p.moderation_reason IS NULL AND u.is_suspended=0"""
        args = [user_id]
        order = "fav.created_at DESC, p.product_id DESC"
    else:
        clause, args, order = _market_query()

    # LIMIT 先限定本页商品编号，再读取长描述和封面，避免大字段参与深分页排序。
    # 收藏的排序时间来自 fav，外层保留相同的次序以及同秒发布时的编号裁决。
    page_order = order.replace("fav.created_at", "selected.sort_time")
    # 列表卡片不传长正文和面交地点，原接口和详情仍保留完整字段。
    fields = _CARD_FIELDS if request.args.get("view") == "card" else _FIELDS
    sql = _cards_sql(fields, _page_keys(source, clause, order), page_order)
    offset = (page - 1) * size
    with read_snapshot() as cur:
        cur.execute(sql, [user_id, *args, size + 1, offset])
        rows = cur.fetchall()
        # 最后一页可以直接推导总数。越界的空页仍需查真实总数。
        if len(rows) <= size and (rows or not offset):
            total = offset + len(rows)
        else:
            cur.execute("SELECT COUNT(*) AS total " + clause, args)
            total = cur.fetchone()["total"]
    items = [_product(row, user_id) for row in rows[:size]]
    return page_result(items, total, page, size)


@market_bp.get("/products")
def products():
    return _list("market")


@market_bp.get("/me/products")
def my_products():
    return _list("mine")


@market_bp.get("/favorites")
def favorites():
    return _list("favorites")


def _detail(cur, product_id, user_id):
    # 收藏和交易页需要重新读取已下架、已预订或已售商品的当前状态。
    cur.execute(f"""
        SELECT {_FIELDS}, u.nickname AS seller_nickname, r.star_rating, r.review_count
        FROM products p JOIN users u ON u.user_id=p.seller_id
        JOIN v_seller_ratings r ON r.seller_id=p.seller_id
        WHERE p.product_id=%s
    """, (user_id, product_id))
    row = cur.fetchone()
    if not row or (user_id != row["seller_id"] and
                   (row["moderation_reason"] is not None or row["seller_suspended"])):
        raise ApiError(404, "PRODUCT_NOT_FOUND", "商品不存在或已被平台下架")
    cur.execute("""
        SELECT image_url FROM product_images
        WHERE product_id=%s ORDER BY sort_order, image_id
    """, (product_id,))
    images = [i["image_url"] for i in cur.fetchall()]
    row["image_urls"] = images
    row["image_url"] = images[0] if images else None
    if row["star_rating"] is not None:
        row["star_rating"] = float(row["star_rating"])
    # 与 v_seller_ratings 使用相同的已成交订单范围，不公开评价人或订单编号。
    cur.execute("""
        SELECT r.rating, r.content, r.created_at
        FROM products p JOIN orders o ON o.product_id=p.product_id
        JOIN reviews r ON r.order_id=o.order_id
        WHERE p.seller_id=%s AND o.status='completed'
        ORDER BY r.created_at DESC, r.review_id DESC LIMIT 3
    """, (row["seller_id"],))
    row["recent_reviews"] = [
        {**review, "created_at": timestamp(review["created_at"])} for review in cur.fetchall()
    ]
    product = _product(row, user_id)
    # 议价只影响该买家的结算价，公开标价和目录排序不变。
    product["negotiated_price"] = None
    if (user_id is not None and user_id != product["seller_id"]
            and product["negotiable"] and product["can_purchase"]):
        cur.execute("""
            SELECT amount FROM product_offers
            WHERE product_id=%s AND buyer_id=%s AND listed_price=%s AND status='accepted'
            ORDER BY offer_id DESC LIMIT 1
        """, (product_id, user_id, product["price"]))
        offer = cur.fetchone()
        if offer:
            product["negotiated_price"] = money(offer["amount"])
    return product


def _related(cur, product, user_id):
    # 只在同类在售商品中挑选。旧商品未填校区时 IF(NULL, 1, 0) 同样排在普通组。
    clause = _public_listings() + " AND p.category_id=%s AND p.product_id<>%s"
    args = [product["campus"], product["category_id"], product["product_id"]]
    if user_id is not None:
        clause += " AND p.seller_id<>%s"
        args.append(user_id)
    order = "local_rank DESC, p.created_at DESC, p.product_id DESC"
    keys = f"""SELECT p.product_id, IF(p.campus=%s, 1, 0) AS local_rank
               {clause} ORDER BY {order} LIMIT 4"""
    cur.execute(_cards_sql(_CARD_FIELDS, keys, order), [user_id, *args])
    cards = [_product(row, user_id) for row in cur.fetchall()]
    return [card for card in cards if card["can_purchase"]]


@market_bp.get("/products/<int:product_id>")
def detail(product_id):
    user = current_user()
    user_id = user["user_id"] if user else None
    with read_snapshot() as cur:
        product = _detail(cur, positive_id(product_id), user_id)
        if request.args.get("include") == "related":
            product["related"] = _related(cur, product, user_id)
        return product


@market_bp.post("/products")
@market_bp.patch("/products/<int:product_id>")
def save_product(product_id=None):
    creating = product_id is None
    user = require_new_trade() if creating or pilot.enabled() else require_user()
    fields, images = product_fields(body(), creating=creating)
    if not creating:
        positive_id(product_id)
        if fields.get("status") == "on_sale":
            require_new_trade()
    seller_id = user["user_id"]
    db = get_db()
    # 商品和全部配图必须一起提交。修改时先锁定商品，和下单过程按同一顺序加锁。
    db.begin()
    try:
        with db.cursor() as cur:
            if "category_id" in fields:
                cur.execute("SELECT 1 FROM categories WHERE category_id=%s", (fields["category_id"],))
                if not cur.fetchone():
                    raise ApiError(400, "INVALID_CATEGORY", "商品分类不存在")
            if creating:
                cur.execute("""
                    INSERT INTO products (seller_id, category_id, title, description, price, listing_tag,
                                          item_condition, original_price, negotiable, meetup_location, campus)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (seller_id, fields["category_id"], fields["title"], fields["description"],
                      fields["price"], fields.get("listing_tag"), fields.get("item_condition"),
                      fields.get("original_price"), fields.get("negotiable", False), fields.get("meetup_location"),
                      fields.get("campus")))
                product_id = cur.lastrowid
            else:
                cur.execute("""
                    SELECT seller_id, status, price, moderation_reason FROM products
                    WHERE product_id=%s FOR UPDATE
                """, (product_id,))
                current = cur.fetchone()
                if not current:
                    raise ApiError(404, "PRODUCT_NOT_FOUND", "商品不存在")
                if current["seller_id"] != seller_id:
                    raise ApiError(403, "FORBIDDEN", "只能编辑自己发布的商品")
                if current["moderation_reason"] is not None:
                    raise ApiError(409, "PRODUCT_MODERATED", "管理员已限制展示此商品，暂时不能编辑或重新上架")
                if current["status"] not in ("on_sale", "offline"):
                    raise ApiError(409, "PRODUCT_UNAVAILABLE", "已预订或已售商品不可修改")
                if fields:
                    # 列名只能来自 product_fields 的固定字段，所有值都使用参数传入。
                    changes = ", ".join(f"{name}=%s" for name in fields)
                    cur.execute(f"UPDATE products SET {changes} WHERE product_id=%s",
                                [*fields.values(), product_id])
                    if (fields.get("status") == "offline" or fields.get("negotiable") is False
                            or fields.get("price", current["price"]) != current["price"]):
                        cur.execute("""
                            UPDATE product_offers SET status='expired'
                            WHERE product_id=%s AND status IN ('pending','accepted')
                        """, (product_id,))
                if images is not None:
                    cur.execute("DELETE FROM product_images WHERE product_id=%s", (product_id,))
            if images:
                cur.executemany("""
                    INSERT INTO product_images (product_id, image_url, sort_order)
                    VALUES (%s, %s, %s)
                """, [(product_id, url, i) for i, url in enumerate(images)])
            product = _detail(cur, product_id, seller_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return product, 201 if creating else 200


@market_bp.post("/favorites")
def add_favorite():
    user_id = require_user()["user_id"]
    data = body()
    if set(data) != {"product_id"}:
        raise ApiError(400, "INVALID_FIELDS", "收藏只需提供商品编号")
    product_id = positive_id(data["product_id"], "product_id")
    with get_db().cursor() as cur:
        try:
            cur.execute("""INSERT INTO favorites (user_id, product_id)
                           SELECT %s, p.product_id FROM products p JOIN users u ON u.user_id=p.seller_id
                            WHERE p.product_id=%s AND p.moderation_reason IS NULL AND u.is_suspended=0""",
                        (user_id, product_id))
            if not cur.rowcount:
                raise ApiError(404, "PRODUCT_NOT_FOUND", "商品不存在或已被平台下架")
        except IntegrityError as exc:
            if exc.args[0] == 1452:
                raise ApiError(404, "PRODUCT_NOT_FOUND", "商品不存在") from exc
            if exc.args[0] != 1062:  # 同一用户重复收藏同一商品，仍视为成功。
                raise
    return {"product_id": product_id, "is_favorite": True}


@market_bp.delete("/favorites/<int:product_id>")
def remove_favorite(product_id):
    user_id = require_user()["user_id"]
    with get_db().cursor() as cur:
        cur.execute("DELETE FROM favorites WHERE user_id=%s AND product_id=%s",
                    (user_id, positive_id(product_id)))
    return {"product_id": product_id, "is_favorite": False}
