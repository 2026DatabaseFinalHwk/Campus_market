"""只扩充本机演示库，保留原来的账户、商品和交易。"""
import json
import secrets

from werkzeug.security import generate_password_hash

from .demo import DEMO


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


def _insert_product(cur, item, users, categories):
    seller, category, campus, art, price, tag, title, text = item
    cur.execute("""
        INSERT INTO products (seller_id,category_id,title,description,price,listing_tag)
        VALUES (%s,%s,%s,%s,%s,%s)
    """, (users[seller], categories[category], title, text + "\n\n交易校区：" + campus, price, tag))
    product_id = cur.lastrowid
    cur.execute("INSERT INTO product_images (product_id,image_url) VALUES (%s,%s)",
                (product_id, f"/market/assets/{art}.svg"))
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


def ensure_practice(db):
    """在已扩充的演示库追加可用 demo_seller 回复的练习商品，保留所有旧商品。"""
    examples = [
        ("生活用品", "东校园", "bag", "25.00", "89.00", "校园通勤双肩包", "几乎全新",
         "东校园图书馆正门", "可放 14 英寸电脑，带侧袋。上课用过两次，欢迎先聊价格。"),
        ("文体用品", "深圳校区", "racket", "19.00", "65.00", "体育课备用羽毛球拍", "轻微使用痕迹",
         "深圳校区体育馆门口", "拍框有两处小磨痕，已换手胶，面交时可以试打。"),
        ("数码产品", "南校园", "phones", "15.00", "59.00", "自习室有线耳机", "全新",
         "南校园图书馆入口", "活动奖品，未拆封。带收纳袋和转接头。"),
    ]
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
            for category, campus, art, price, original, title, condition, location, text in examples:
                if category not in groups:
                    raise ValueError("演示库缺少初始商品分类")
                pid = _insert_product(cur, ("demo", category, campus, art, price, "可议价", title, text),
                                      {"demo": seller_id}, groups)
                cur.execute("""UPDATE products SET negotiable=1, original_price=%s, item_condition=%s,
                               meetup_location=%s WHERE product_id=%s""", (original, condition, location, pid))
            db.commit()
            return len(examples)
        except Exception:
            db.rollback()
            raise
