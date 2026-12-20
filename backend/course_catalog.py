"""课程内测用的在售商品。只复用演示素材，不创建用户或模拟交易。"""

from decimal import Decimal
from pathlib import Path
import re

from . import demo_catalog as catalog
from .demo_inventory import ITEMS


_PHOTOS = Path(__file__).resolve().parents[1] / "frontend" / "market" / "photos"
_NOTICE = "仅供课程内测，商品和面交信息均为虚构。请勿真实付款或线下面交。"


def _listing(category, campus, art, price, original, title, condition, location, text, tag, negotiable):
    # 照片表以原始标题为键，添加样例前缀之后就无法正确匹配。
    url = catalog._photo(art, title)
    if not re.fullmatch(r"/market/photos/[a-z0-9-]+\.jpg", url):
        raise ValueError(f"样例缺少本地商品照片：{title}")
    photo = _PHOTOS / Path(url).name
    if not photo.is_file() or photo.stat().st_size == 0:
        raise ValueError(f"未找到有效的商品照片：{url}")
    return {
        "category_name": category,
        "campus": campus,
        "title": "【样例】" + title,
        "description": _NOTICE + "\n\n" + text,
        "price": f"{Decimal(price):.2f}",
        "original_price": f"{Decimal(original):.2f}",
        "item_condition": condition,
        "listing_tag": tag,
        "meetup_location": location,
        "negotiable": negotiable,
        "image_url": url,
    }


def listings():
    """生成 2 件基础商品、30 件扩充商品、3 件议价练习和 72 件库存商品。"""
    rows = []
    # 原价表末尾的四项属于已成交的历史样例，不导入。
    for i, item in enumerate(catalog._PRESETS + catalog._LISTINGS):
        _, category, campus, art, price, tag, title, text = item
        rows.append(_listing(category, campus, art, price, catalog._ORIGINAL_PRICES[i],
                             title, catalog._details(text), campus + catalog._LOCATIONS[category],
                             text, tag, False))
    for item in catalog._PRACTICE:
        rows.append(_listing(*item, "可议价", True))
    for i, item in enumerate(ITEMS):
        campus = catalog._SITES[(i + i // 5) % len(catalog._SITES)]
        rows.append(_listing(item.category, campus, item.art, item.price, item.original,
                             item.title, item.condition, campus + item.location,
                             item.description, item.tag, i % 5 in (0, 2)))
    if len(rows) != 107 or any(len({r[key] for r in rows}) != 107 for key in ("title", "image_url")):
        raise ValueError("预期 107 件样例商品，标题和图片均不得重复")
    return rows


def import_listings(cur, seller_id):
    """向专用普通卖家名下添加商品，返回新商品编号。调用方负责事务和批次记录。"""
    if type(seller_id) is not int or seller_id <= 0:
        raise ValueError("请指定有效的卖家编号")
    rows = listings()
    cur.execute("SELECT role, is_suspended FROM users WHERE user_id=%s FOR UPDATE", (seller_id,))
    seller = cur.fetchone()
    if not seller or seller["role"] != "user" or seller["is_suspended"]:
        raise ValueError("样例卖家必须是未停用的普通用户")
    cur.execute("SELECT product_id FROM products WHERE seller_id=%s LIMIT 1 FOR UPDATE", (seller_id,))
    if cur.fetchone():
        raise ValueError("该卖家已有商品，已停止导入。请使用专门的空白内测账号")
    cur.execute("SELECT category_name, category_id FROM categories")
    categories = {r["category_name"]: r["category_id"] for r in cur.fetchall()}
    missing = {r["category_name"] for r in rows} - categories.keys()
    if missing:
        raise ValueError("缺少商品分类：" + "、".join(sorted(missing)))

    ids = []
    for row in rows:
        cur.execute("""
            INSERT INTO products (seller_id, category_id, campus, title, description, price,
                                  original_price, item_condition, listing_tag, meetup_location, negotiable)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (seller_id, categories[row["category_name"]], row["campus"], row["title"],
              row["description"], row["price"], row["original_price"], row["item_condition"],
              row["listing_tag"], row["meetup_location"], row["negotiable"]))
        product_id = cur.lastrowid
        cur.execute("INSERT INTO product_images (product_id, image_url) VALUES (%s,%s)",
                    (product_id, row["image_url"]))
        ids.append(product_id)
    return ids
