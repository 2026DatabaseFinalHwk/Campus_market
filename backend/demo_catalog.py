"""只扩充本机演示库，保留原来的账户、商品和交易。"""
import json
import secrets
from datetime import datetime, timedelta
from decimal import Decimal

from werkzeug.security import generate_password_hash

from .demo import DEMO
from .demo_inventory import GROUP_SIZE, ITEMS
from .demo_photos import photo_url


# 账号与演示者登录的三人分开，新账号只供脚本准备示例。不会保存或显示明文密码。
_ACTORS = {
    "lin": ("小林的书架", "user"),
    "fan": ("阿帆爱拍照", "user"),
    "ke": ("可可打羽球", "user"),
    "yu": ("小雨的宿舍", "user"),
    "reader": ("样例买家", "user"),
    "issuer": ("样例发放员", "admin"),
}

# 卖家、分类、校区、封面、价格（元）、标签、标题、说明。demo 对应可登录的 demo_seller。
_LISTINGS = [
    ("lin", "教材书籍", "东校园", "book", "22.00", "附习题", "数据库系统基础与习题册", "上下两册一起出。习题册前十页有铅笔字，答案页完整。"),
    ("yu", "生活用品", "珠海校区", "mug", "6.50", "带杯垫", "日落图案陶瓷杯", "约 350 毫升，釉面没有裂痕，送一张软木杯垫。"),
    ("fan", "数码产品", "南校园", "camera", "320.00", "双电池", "复古银黑数码相机", "出游拍照用，机顶有轻微划痕。带充电器和两块电池，欢迎自带 SD 卡试拍。"),
    ("ke", "文体用品", "北校园", "racket", "35.00", "入门双拍", "羽毛球双拍套装", "两支球拍和三只练习球，适合刚选羽毛球课的同学。"),
    ("demo", "其他", "北校园", "bag", "0.00", "免费自取", "社团活动剩余帆布袋", "活动结束多出一只，未使用。可装 A4 文件，带走就好。"),
    ("yu", "生活用品", "东校园", "lamp", "15.00", "夹式灯", "床头夹式阅读灯", "暖黄光，夹子适合两厘米以内的床板。带 USB 线，不附充电头。"),
    ("lin", "教材书籍", "南校园", "english", "10.00", "真题", "英语四级历年真题", "分册装，前两套写过，后六套空白。附听力原文。"),
    ("fan", "数码产品", "北校园", "phones", "58.00", "蓝牙", "可折叠蓝牙头戴耳机", "地铁通勤用了一学期，耳罩已更换，附便携收纳袋。"),
    ("ke", "文体用品", "深圳校区", "racket", "69.00", "轻量", "羽毛球拍 4U 平衡拍", "去年买的备用拍，拍框两处掉漆，球线是上个月穿的。"),
    ("demo", "生活用品", "珠海校区", "lamp", "26.00", "三色温", "折叠式自习台灯", "底座能放手机，三档色温均可调光，带原装线。"),
    ("lin", "教材书籍", "北校园", "book", "0.00", "毕业赠书", "数据库系统复习讲义", "纸质课堂讲义，有手写关系代数例题和几处勘误，送给需要复习的同学。"),
    ("yu", "其他", "南校园", "bag", "8.00", "手作", "植物图案手绘布袋", "社团手作课成品，背面留白，可继续画自己喜欢的图案。"),
    ("fan", "数码产品", "东校园", "camera", "138.00", "可试机", "入门卡片相机", "屏幕右侧有个小亮点，导出的照片不受影响，带手绳和读卡器。"),
    ("demo", "文体用品", "深圳校区", "racket", "24.00", "送手胶", "体育课羽毛球拍一对", "体育课结课转让，球线完整，额外送两卷未拆封的手胶。"),
    ("yu", "生活用品", "北校园", "mug", "12.00", "全新", "大容量早餐马克杯", "约 450 毫升，抽奖拿到后只拆盒检查过。杯口宽，方便冲燕麦。"),
    ("lin", "教材书籍", "珠海校区", "english", "16.80", "听力", "四级听力专项训练册", "听力场景词汇做过标记，十套模拟题中有八套没写，含解析册。"),
    ("fan", "数码产品", "深圳校区", "phones", "28.00", "有线", "机房练习用有线耳机", "3.5 毫米接口，线长 1.5 米，左右声道正常。可带笔记本现场试听。"),
    ("demo", "生活用品", "东校园", "bag", "9.90", "大容量", "厚帆布通勤手提袋", "加宽底部，能放 14 寸电脑和两本教材。内侧有拉链小袋。"),
    ("yu", "生活用品", "深圳校区", "lamp", "32.00", "定时关灯", "宿舍长臂桌灯", "支持 30 分钟定时，灯臂角度可调。底座稍重，建议在宿舍楼下拿。"),
    ("ke", "文体用品", "珠海校区", "racket", "18.00", "耐打球", "羽毛球训练用球半筒", "六只同型号羽毛球，筒身压了一下，里面的球没用过。"),
    ("lin", "教材书籍", "深圳校区", "book", "36.00", "九五新", "数据库系统原理课本", "书脊完整，只有扉页写过名字。夹着一张自己整理的 SQL 速查表。"),
    ("fan", "数码产品", "珠海校区", "camera", "88.00", "胶片", "旁轴胶片相机", "手动过片，快门和闪光灯可以现场试，需自备 35 毫米胶卷。"),
    ("yu", "其他", "北校园", "bag", "5.00", "收纳", "手提资料袋和文件夹", "整理毕业材料后闲置，一个手提袋加三个透明文件夹，整套一起拿。"),
    ("demo", "生活用品", "南校园", "mug", "0.00", "免费自取", "闲置陶瓷咖啡杯", "同款买重了，这个没有用过。请自带袋子，在食堂门口取。"),
    ("ke", "文体用品", "南校园", "racket", "46.00", "进阶拍", "羽毛球双打训练拍", "偏轻的进攻拍，适合前场。手柄刚换过吸汗带，送拍套。"),
    ("lin", "教材书籍", "东校园", "english", "13.50", "写作", "四级写作与翻译练习册", "主题分类的范文和翻译练习，目录贴了索引，练习页基本空白。"),
    ("fan", "数码产品", "南校园", "phones", "79.00", "降噪", "自习室头戴降噪耳机", "支持有线和无线，带转接线。头梁表面有一点磨损，耳垫完好。"),
    ("yu", "生活用品", "珠海校区", "lamp", "19.00", "可充电", "便携小夜灯", "触碰底座可以调亮度，适合晚上看书。充满一次低档能用两晚。"),
    ("ke", "其他", "深圳校区", "bag", "7.50", "纪念款", "校园跑纪念手提袋", "参加校园跑的纪念品，只用来装过号码布，清洗后收在柜子里。"),
    ("demo", "教材书籍", "东校园", "book", "18.00", "附笔记", "数据库系统实验指导书", "附自己整理的建表、事务和索引实验笔记，适合课后上机练习。图书馆门口面交。"),
]

# 单独创建四件历史商品，绝不购买 _LISTINGS 中的新商品或原有商品。
_HISTORY = [
    (("lin", "教材书籍", "东校园", "book", "15.00", "二手书", "数据库系统习题详解", "例题有铅笔批注。"),
     5, "习题详解没有缺页，书里还夹着整理好的目录，复习方便。"),
    (("fan", "数码产品", "南校园", "phones", "45.00", "有线", "头戴式监听耳机", "附转接头。"),
     4, "面交时试了两首歌，音质很好，线材有些旧，跟描述一致。"),
    (("ke", "文体用品", "深圳校区", "racket", "30.00", "带拍套", "羽毛球训练拍", "含替换手胶。"),
     5, "约在球场试打了一会儿，很顺手，送的手胶正好用上了。"),
    (("yu", "生活用品", "珠海校区", "mug", "10.00", "陶瓷", "白瓷牛奶杯", "带原装纸盒。"),
     5, "杯子包得很仔细，按约定时间送到了食堂门口。"),
]


def _validate(cur):
    cur.execute("SELECT DATABASE() AS db_name")
    if cur.fetchone()["db_name"] != DEMO:
        raise ValueError("扩充样例只允许连接 campus_market_demo")
    cur.execute("""
        SELECT user_id,username,role,school_email FROM users
        WHERE username IN ('demo_admin','demo_buyer','demo_seller')
    """)
    accounts = {row["username"]: row for row in cur.fetchall()}
    for name, role in (("demo_seller", "user"), ("demo_buyer", "user"), ("demo_admin", "admin")):
        row = accounts.get(name)
        if not row or row["role"] != role or row["school_email"] != name + "@campus.example":
            raise ValueError("找不到原始演示账号或账号信息不匹配，已停止添加样例")
    return accounts["demo_seller"]["user_id"]


def _photo(art, title):
    # 两个早期演示样例原先与同一分类的其它商品共用 SVG。
    if title == "校园通勤双肩包":
        art = "backpack"
    if title == "羽毛球训练用球半筒":
        art = "shuttle"
    return photo_url(art, title)


def _insert_product(cur, item, users, categories):
    seller, category, campus, art, price, tag, title, text = item
    cur.execute("""
        INSERT INTO products (seller_id,category_id,title,description,price,listing_tag,campus)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
    """, (users[seller], categories[category], title, text, price, tag, campus))
    product_id = cur.lastrowid
    cur.execute("INSERT INTO product_images (product_id,image_url) VALUES (%s,%s)",
                (product_id, _photo(art, title)))
    return product_id


def _create_batch(db, cur, seller_id):
    cur.execute("SELECT category_id,category_name FROM categories")
    categories = {r["category_name"]: r["category_id"] for r in cur.fetchall()}
    if not {item[1] for item in _LISTINGS}.issubset(categories):
        raise ValueError("演示库缺少初始分类，请先核对分类数据")
    # 随机名称并且只用 INSERT 新建，不使用按用户名找到的现存账号。
    suffix = secrets.token_hex(8)
    users = {"demo": seller_id}
    db.begin()
    try:
        for key, (nickname, role) in _ACTORS.items():
            name = f"sample_{key}_{suffix}"
            cur.execute("""
                INSERT INTO users (username, nickname, role, password_hash, is_verified,
                                   school_email, verification_method, verified_at)
                VALUES (%s,%s,%s,%s,1,%s,'email',NOW())
            """, (name, nickname, role, generate_password_hash(secrets.token_urlsafe(32)),
                  name + "@catalog.example"))
            users[key] = cur.lastrowid
        history = [_insert_product(cur, item, users, categories) for item, *_ in _HISTORY]
        for item in _LISTINGS:
            _insert_product(cur, item, users, categories)
        batch = {"users": users, "history": history, "suffix": suffix}
        cur.execute("INSERT INTO _demo_catalog (version_no,payload) VALUES (1,%s)",
                    (json.dumps(batch),))
        db.commit()
        return batch
    except Exception:
        db.rollback()
        raise


def _call(cur, sql, args):
    cur.execute(sql, args)
    row = cur.fetchone()
    while cur.nextset():
        pass
    return row


def _complete_history(cur, batch):
    users, suffix, history = batch["users"], batch["suffix"], batch["history"]
    if len(history) != len(_HISTORY):
        raise RuntimeError("演示批次记录不完整，已停止生成历史订单")
    # 首次运行中断后也要核对原批次的人员和商品编号，避免误用其他账号。
    for key, (_, role) in _ACTORS.items():
        name = f"sample_{key}_{suffix}"
        cur.execute("""SELECT user_id FROM users WHERE user_id=%s AND username=%s
                       AND school_email=%s AND role=%s""",
                    (users[key], name, name + "@catalog.example", role))
        if not cur.fetchone():
            raise RuntimeError("上次导入的样例账号已改变，已停止生成历史订单")
    for product_id, (item, _, _) in zip(history, _HISTORY):
        cur.execute("SELECT product_id FROM products WHERE product_id=%s AND seller_id=%s AND price=%s",
                    (product_id, users[item[0]], item[4]))
        if not cur.fetchone():
            raise RuntimeError("上次导入的样例商品已改变，已停止生成历史订单")

    # 过程各自提交。固定请求号保证重试不重复充值、扣款，确认过程自身可重试。
    buyer = users["reader"]
    _call(cur, "CALL sp_admin_top_up(%s,%s,100.00,%s,%s)",
          (users["issuer"], buyer, "catalog-v1-credit", "虚构样例交易"))
    added = 0
    for product_id, (item, rating, comment) in zip(history, _HISTORY):
        order = _call(cur, "CALL sp_purchase_product(%s,%s,%s,%s)",
                      (buyer, product_id, item[4], f"catalog-v1-{product_id}"))
        order_id = order["order_id"]
        _call(cur, "CALL sp_complete_order(%s,%s)", (buyer, order_id))
        cur.execute("SELECT review_id FROM reviews WHERE order_id=%s", (order_id,))
        if not cur.fetchone():
            _call(cur, "CALL sp_review_order(%s,%s,%s,%s)", (buyer, order_id, rating, comment))
            added += 1
    return added


def enrich(db):
    """在 --demo --enrich 时调用。返回本次新增的在售商品、样例用户和评价数。"""
    counts = {"products": 0, "users": 0, "reviews": 0}
    with db.cursor() as cur:
        seller_id = _validate(cur)
        # 应用锁跨越存储过程的 COMMIT。两个窗口同时启动也只导入一个批次。
        cur.execute("SELECT GET_LOCK('campus_market_demo.catalog',5) AS n")
        if cur.fetchone()["n"] != 1:
            raise RuntimeError("另一个窗口正在扩充演示库，请稍后重试")
        try:
            # 普通项目库不需要此表。标记和全部新账号、商品同一事务提交。
            cur.execute("""
                CREATE TABLE IF NOT EXISTS _demo_catalog (
                    version_no INT PRIMARY KEY,
                    payload JSON NOT NULL,
                    done BOOLEAN NOT NULL DEFAULT FALSE
                ) ENGINE=InnoDB
            """)
            cur.execute("SELECT payload, done AS n FROM _demo_catalog WHERE version_no=1")
            row = cur.fetchone()
            if row and row["n"]:
                return counts
            if row:
                batch = json.loads(row["payload"])
            else:
                batch = _create_batch(db, cur, seller_id)
                counts.update(products=len(_LISTINGS), users=len(_ACTORS))
            counts["reviews"] = _complete_history(cur, batch)
            cur.execute("UPDATE _demo_catalog SET done=1 WHERE version_no=1")
            return counts
        finally:
            cur.execute("SELECT RELEASE_LOCK('campus_market_demo.catalog')")


_PRACTICE = [
    ("生活用品", "东校园", "bag", "25.00", "89.00", "校园通勤双肩包", "几乎全新",
     "东校园图书馆正门", "可放 14 英寸电脑，带侧袋。上课用过两次，欢迎先聊价格。"),
    ("文体用品", "深圳校区", "racket", "19.00", "65.00", "体育课备用羽毛球拍", "轻微使用痕迹",
     "深圳校区体育馆门口", "拍框有两处小磨痕，已换手胶，面交时可以试打。"),
    ("数码产品", "南校园", "phones", "15.00", "59.00", "自习室有线耳机", "全新",
     "南校园图书馆入口", "活动奖品，未拆封。带收纳袋和转接头。"),
]


def ensure_practice(db):
    """在已扩充的演示库追加可用 demo_seller 回复的练习商品，保留所有旧商品。"""
    with db.cursor() as cur:
        seller_id = _validate(cur)
        db.begin()
        try:
            cur.execute("""INSERT IGNORE INTO _demo_catalog (version_no,payload,done)
                           VALUES (2,JSON_OBJECT(),1)""")
            if not cur.rowcount:
                db.rollback()
                return 0
            cur.execute("SELECT category_id,category_name FROM categories")
            groups = {g["category_name"]: g["category_id"] for g in cur.fetchall()}
            for category, campus, art, price, original, title, condition, location, text in _PRACTICE:
                if category not in groups:
                    raise ValueError("演示库缺少初始商品分类")
                pid = _insert_product(cur, ("demo", category, campus, art, price, "可议价", title, text),
                                      {"demo": seller_id}, groups)
                cur.execute("""UPDATE products SET negotiable=1, original_price=%s, item_condition=%s,
                               meetup_location=%s WHERE product_id=%s""", (original, condition, location, pid))
            db.commit()
            return len(_PRACTICE)
        except Exception:
            db.rollback()
            raise


# 批次 1、2 和初始账号的固定样例。补齐元数据时核对完整原文、卖家、价格与唯一图片。
_PRESETS = [
    ("demo", "教材书籍", "东校园", "book", "30.00", "附笔记", "数据库教材", "九成新，附课堂笔记。"),
    ("demo", "生活用品", "南校园", "lamp", "20.00", "可调光", "充电台灯", "三档调光，附充电线。"),
]
_ORIGINAL_PRICES = (
    72, 69,  # 最早的两件
    76, 26, 1280, 99, 19, 59, 38, 169, 228, 89, 20, 25, 599, 79, 39,
    52, 79, 35, 99, 45, 83, 380, 22, 32, 145, 38, 249, 56, 30, 48,
    48, 129, 85, 32,  # 旧成交记录对应的商品
)
_LOCATIONS = {"教材书籍": "图书馆门口", "生活用品": "食堂门口", "其他": "学生活动中心",
              "文体用品": "体育馆入口", "数码产品": "教学楼一楼"}


def _details(text):
    if any(word in text for word in ("未使用", "没有用过", "没有使用", "没用过", "只拆盒")):
        return "全新"
    if any(word in text for word in ("划痕", "磨损", "掉漆", "亮点", "批注", "铅笔", "写过")):
        return "轻微使用痕迹"
    return "几乎全新"


def _refresh(cur, users):
    """只补充未修改的样例，遇到同名副本或新增配图就保守跳过。"""
    items = [*_PRESETS, *_LISTINGS, *(entry[0] for entry in _HISTORY)]
    practice = [("demo", category, campus, art, price, "可议价", title, text)
                for category, campus, art, price, _, title, _, _, text in _PRACTICE]
    refreshed = 0
    for index, (seller, category, campus, art, price, tag, title, text) in enumerate(items + practice):
        cur.execute("""
            SELECT p.product_id,p.description,p.price,p.listing_tag,p.campus,p.item_condition,
                   p.original_price,p.meetup_location,p.negotiable, c.category_name
              FROM products p JOIN categories c ON c.category_id=p.category_id
             WHERE p.seller_id=%s AND p.title=%s AND p.status IN ('on_sale','sold')
             FOR UPDATE
        """, (users[seller], title))
        rows = cur.fetchall()
        if len(rows) != 1:
            continue
        p = rows[0]
        if (p["category_name"] != category or p["price"] != Decimal(price)
                or p["listing_tag"] != tag or p["campus"] != campus
                or p["description"] not in (text, text + "\n\n交易校区：" + campus)):
            continue
        pid = p["product_id"]
        cur.execute("SELECT image_id,image_url FROM product_images WHERE product_id=%s FOR UPDATE", (pid,))
        images = cur.fetchall()
        target = _photo(art, title)
        if len(images) != 1 or images[0]["image_url"] not in (f"/market/assets/{art}.svg", target):
            continue
        if index < len(items):
            if any(p[key] is not None for key in ("item_condition", "original_price", "meetup_location")) or p["negotiable"]:
                continue
            cur.execute("""
                UPDATE products SET item_condition=%s, original_price=%s, meetup_location=%s,
                                    updated_at=updated_at WHERE product_id=%s
            """, (_details(text), _ORIGINAL_PRICES[index], campus + _LOCATIONS[category], pid))
        elif images[0]["image_url"] == target:
            continue
        else:
            _, _, _, _, original, _, condition, location, _ = _PRACTICE[index - len(items)]
            if (p["item_condition"] != condition or p["original_price"] != Decimal(original)
                    or p["meetup_location"] != location or not p["negotiable"]):
                continue
        if images[0]["image_url"] != target:
            cur.execute("UPDATE product_images SET image_url=%s WHERE image_id=%s",
                        (target, images[0]["image_id"]))
        refreshed += 1
    return refreshed


# 用仅供样例的独立买卖双方和原存储过程回放历史，绝不手改余额、流水或已有订单。
_SELLERS = ("木棉同学", "向阳的书桌", "海风与咖啡", "蓝调时刻", "小叶的闲置")
_READERS = ("西门小周", "晨读的小齐", "小何去上课", "南亭拾光", "星湖夜跑")
_SITES = ("东校园", "南校园", "北校园", "珠海校区", "深圳校区")
# 从 29 天前到昨天，保留两个无成交日。当天只计入原有的四笔成交和实际操作。
_DAILY = (3, 6, 2, 4, 6, 3, 0, 6, 3, 5, 2, 6, 4, 5, 3, 2, 4, 7, 0, 6, 5, 3, 6, 4, 2, 3, 7, 5, 4)
_REVIEWS = (
    (5, "临时提前了十分钟到，对方也刚好下课，交易很顺利。"),
    (4, "成色和描述差不多，约在校内面交很方便。"),
    (5, "买之前问了好几次，卖家都很耐心地回复了。"),
    (5, "按约定时间送到了，东西也和照片里差不多，很满意。"),
    (4, "地点换了一次，好在提前沟通过，整体还不错。"),
    (5, "刚好是需要的东西，验完当天就用上了。"),
    (3, "比约定时间晚到了一会儿，商品本身没有问题。"),
    (5, "当面检查没有问题，卖家还介绍了几处使用细节。"),
    (5, "同校区取货很方便，省了不少时间。"),
    (4, "提前发消息确认了见面地点，价格也合适。"),
    (5, "比预期还新，带回来仔细看了一遍，很满意。"),
)
_FEEDBACK = {
    "book": "页码齐全，翻看了目录和课后习题。",
    "english": "内页印刷清晰，拿来备考正合适。",
    "keyboard": "逐键试打过，没有连击。",
    "mouse": "试了左右键和滚轮，都正常。",
    "monitor": "带电脑过去试过画面，正常点亮。",
    "camera": "当场拍了几张，照片导出也很顺利。",
    "phones": "两边都能正常听到声音。",
    "lamp": "试过开关和灯光，亮度足够。",
    "mug": "杯口没有磕碰，大小合适。",
    "bottle": "盖子拧紧后没有漏水。",
    "bag": "手提带的走线很结实。",
    "backpack": "拉链顺滑，肩带长度也合适。",
    "racket": "试挥过，重量很合手。",
    "shuttle": "带去球场练习正合适。",
    "basketball": "弹性不错，拿到就去打了半场。",
    "bike": "试骑了一圈，刹车灵敏。",
    "guitar": "现场试了几个和弦，音准没问题。",
    "calculator": "按键正常，试算了几道题。",
}


def _clock(cur, instant):
    # 仅影响此演示连接的 NOW 和 DEFAULT CURRENT_TIMESTAMP，保留真实账务过程及其触发器。
    cur.execute("SET SESSION timestamp=UNIX_TIMESTAMP(%s)", (instant,))


def _stock(cur, item, seller, category, campus, negotiable):
    cur.execute("""
        INSERT INTO products(seller_id,category_id,campus,title,description,price,listing_tag,
                             item_condition,original_price,meetup_location,negotiable)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """, (seller, category, campus, item.title, item.description, item.price, item.tag,
          item.condition, item.original, campus + item.location, int(negotiable)))
    pid = cur.lastrowid
    cur.execute("INSERT INTO product_images(product_id,image_url) VALUES (%s,%s)",
                (pid, _photo(item.art, item.title)))
    return pid


def _schedule(start):
    i = 0
    for day, total in enumerate(_DAILY):
        for slot in range(total):
            # 每天 8 点起，每两小时一单，取消重售和评价均在当天完成。
            time = start + timedelta(days=day, hours=8 + slot * 2, minutes=(i * 7) % 18)
            yield i, time, ITEMS[(i * 31 + 13) % len(ITEMS)]
            i += 1


def _prepare_month(db, cur, seller_id, old, counts):
    cur.execute("SELECT category_id,category_name FROM categories")
    groups = {r["category_name"]: r["category_id"] for r in cur.fetchall()}
    if any(item.category not in groups for item in ITEMS):
        raise ValueError("演示库缺少初始商品分类")
    cur.execute("SELECT CAST(CURRENT_DATE - INTERVAL 29 DAY AS DATETIME) AS first_day")
    start = cur.fetchone()["first_day"]
    suffix = secrets.token_hex(8)
    db.begin()
    try:
        counts["refreshed"] = _refresh(cur, old["users"])
        _clock(cur, start - timedelta(days=40))
        actors = []
        for i, nickname in enumerate(_SELLERS + _READERS + ("校园样例发放员",)):
            name = f"demo3_{i}_{suffix}"
            role = "admin" if i == len(_SELLERS) + len(_READERS) else "user"
            cur.execute("""
                INSERT INTO users(username,nickname,role,password_hash,is_verified,school_email,
                                  verification_method,verified_at,campus)
                VALUES (%s,%s,%s,%s,1,%s,'email',NOW(),%s)
            """, (name, nickname, role, generate_password_hash(secrets.token_urlsafe(32)),
                  name + "@catalog.example", _SITES[i % len(_SITES)]))
            actors.append(cur.lastrowid)
        # 历史商品单独建，演示者发布过的商品不会被购买。
        products = []
        for i, instant, item in _schedule(start):
            seller = (i * 3 + i // 7) % len(_SELLERS)
            _clock(cur, instant - timedelta(hours=3 + i % 63))
            products.append(_stock(cur, item, actors[seller], groups[item.category], _SITES[seller], False))
        # 议价商品均可向 demo_seller 询价。最新一组也混合不同卖家，便于展示评价。
        for i, item in enumerate(ITEMS):
            negotiable = i % 5 in (0, 2)
            idx = (i + i // 5) % len(_SITES)
            if negotiable or i >= len(ITEMS) - GROUP_SIZE:
                cur.execute("SET SESSION timestamp=DEFAULT")
            else:
                _clock(cur, start + timedelta(hours=29 * 24 - 1 - (i * 29) % 350))
            _stock(cur, item, seller_id if negotiable else actors[idx], groups[item.category],
                   _SITES[idx], negotiable)
        batch = {"first": start.isoformat(), "suffix": suffix, "actors": actors, "products": products}
        cur.execute("INSERT INTO _demo_catalog(version_no,payload) VALUES (3,%s)", (json.dumps(batch),))
        db.commit()
        counts.update(products=len(ITEMS), users=len(actors))
        return batch
    except Exception:
        db.rollback()
        raise


def _simulate_month(cur, batch, counts):
    start = datetime.fromisoformat(batch["first"])
    ids = batch["actors"]
    if len(ids) != len(_SELLERS) + len(_READERS) + 1 or len(batch["products"]) != sum(_DAILY):
        raise ValueError("历史样例导入进度异常")
    for idx, uid in enumerate(ids):
        name = f"demo3_{idx}_{batch['suffix']}"
        cur.execute("""SELECT user_id FROM users WHERE user_id=%s AND username=%s
                       AND school_email=%s AND role=%s""",
                    (uid, name, name + "@catalog.example", "admin" if idx == len(ids) - 1 else "user"))
        if not cur.fetchone():
            raise ValueError("历史样例账号不匹配，已停止导入")
    buyers = ids[len(_SELLERS):-1]
    # 发放每个样例买家整月模拟预算。固定请求号，断点续跑不会重复充值。
    _clock(cur, start - timedelta(days=1))
    budget = [0] * len(buyers)
    for i, _, item in _schedule(start):
        budget[i % len(buyers)] += item.price
    for j, buyer in enumerate(buyers):
        _call(cur, "CALL sp_admin_top_up(%s,%s,%s,%s,%s)",
              (ids[-1], buyer, budget[j] + 1000, f"cm3-credit-{buyer}", "演示库历史交易预算"))
    for i, instant, item in _schedule(start):
        pid = batch["products"][i]
        cur.execute("SELECT seller_id,title,price FROM products WHERE product_id=%s", (pid,))
        product = cur.fetchone()
        if (not product or product["seller_id"] != ids[(i * 3 + i // 7) % len(_SELLERS)]
                or product["title"] != item.title or product["price"] != item.price):
            raise ValueError("历史样例商品已改变，停止生成订单")
        if i % 8 == 0:
            # 第一位买家取消，另一人稍后下单并完成。退款不能计入成交额。
            buyer = buyers[(i + 1) % len(buyers)]
            _clock(cur, instant)
            order = _call(cur, "CALL sp_purchase_product(%s,%s,%s,%s)",
                          (buyer, pid, item.price, f"cm3-cancel-{pid}"))
            _clock(cur, instant + timedelta(minutes=10))
            _call(cur, "CALL sp_cancel_order(%s,%s)", (buyer, order["order_id"]))
            counts["cancelled"] += 1
        buyer = buyers[i % len(buyers)]
        _clock(cur, instant + timedelta(minutes=20))
        order = _call(cur, "CALL sp_purchase_product(%s,%s,%s,%s)",
                      (buyer, pid, item.price, f"cm3-sold-{pid}"))
        oid = order["order_id"]
        _clock(cur, instant + timedelta(minutes=47 + i % 24))
        _call(cur, "CALL sp_complete_order(%s,%s)", (buyer, oid))
        counts["completed"] += 1
        if i % 3:
            cur.execute("SELECT review_id FROM reviews WHERE order_id=%s", (oid,))
            if not cur.fetchone():
                rating, comment = _REVIEWS[(i * 3 + i // 7) % len(_REVIEWS)]
                _clock(cur, instant + timedelta(minutes=85))
                _call(cur, "CALL sp_review_order(%s,%s,%s,%s)",
                      (buyer, oid, rating, _FEEDBACK[item.art] + comment))
                counts["reviews"] += 1


def populate(db):
    """enrich 和 ensure_practice 后运行。批次 3 与历史订单均只写入演示库。"""
    counts = dict(products=0, users=0, completed=0, cancelled=0, reviews=0, refreshed=0)
    with db.cursor() as cur:
        seller_id = _validate(cur)
        cur.execute("SELECT GET_LOCK('campus_market_demo.catalog',5) AS n")
        if cur.fetchone()["n"] != 1:
            raise RuntimeError("另一个窗口正在扩充演示库，请稍后重试")
        try:
            cur.execute("SELECT version_no,payload,done FROM _demo_catalog WHERE version_no IN (1,2,3)")
            rows = {row["version_no"]: row for row in cur.fetchall()}
            if not all(rows.get(n, {}).get("done") for n in (1, 2)):
                raise ValueError("请先完成演示商品基础批次")
            if 3 in rows and rows[3]["done"]:
                return counts
            if 3 in rows:
                batch = json.loads(rows[3]["payload"])
            else:
                batch = _prepare_month(db, cur, seller_id, json.loads(rows[1]["payload"]), counts)
            _simulate_month(cur, batch, counts)
            cur.execute("UPDATE _demo_catalog SET done=1 WHERE version_no=3")
            return counts
        finally:
            cur.execute("SET SESSION timestamp=DEFAULT")
            cur.execute("SELECT RELEASE_LOCK('campus_market_demo.catalog')")
