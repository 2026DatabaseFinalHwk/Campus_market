import { ApiError } from "../../shared/api.js";
import { withCampus } from "../../market/campuses.js";
import { loadPhotos, retainPhotos, savePhotos } from "./photo-store.js";

const categories = ["教材书籍", "数码产品", "生活用品", "文体用品", "其他"].map(
  (category_name, i) => ({ category_id: i + 1, category_name }),
);
const samples = [
  [101, 1, "数据库教材", 30, "附笔记", "九成新，仅封面有轻微使用痕迹，内页无笔记。", "book"],
  [106, 2, "头戴式蓝牙耳机", 89, "九成新", "耳罩可折叠，附充电线和收纳袋。", "phones"],
  [107, 3, "复古绿阅读台灯", 45, "可调光", "暖白双色光，适合宿舍书桌。", "lamp"],
  [108, 4, "羽毛球拍双拍套装", 68, "含球包", "两支球拍，送三个练习球。", "racket"],
  [109, 2, "便携数码相机", 320, "含存储卡", "相机功能正常，附充电器和手绳。", "camera"],
  [105, 1, "英语四级真题", 20, "附笔记", "真题册共 12 套，前 3 套有铅笔做题痕迹。", "english"],
  [110, 5, "帆布单肩包", 0, "大容量", "可以放下 A4 文件夹，内袋有少量墨迹，提带完好。", "bag"],
  [111, 3, "陶瓷马克杯", 12, "全新", "奶油白釉面，容量约 350 ml。", "mug"],
];
const key = "cm-market-1";
// 仅给内置虚构商品分配示例地点，已有卖家商品不补填。
const sampleCampuses = {
  101: "东校园",
  106: "深圳校区",
  107: "南校园",
  108: "珠海校区",
  109: "北校园",
  105: "南校园",
  110: "东校园",
  111: "深圳校区",
};
function initial() {
  return {
    users: [
      {
        user_id: 1,
        username: "buyer",
        nickname: "小林",
        role: "user",
        is_verified: true,
        verification_method: "email",
      },
    ],
    current: null,
    favorites: {},
    codes: {},
    products: samples.map(
      ([product_id, category_id, title, price, listing_tag, description, art], i) => ({
        product_id,
        category_id,
        title,
        price: price.toFixed(2),
        listing_tag,
        description: withCampus(description, sampleCampuses[product_id]),
        image_urls: [],
        art,
        status: "on_sale",
        seller_id: [101, 105].includes(product_id) ? 2 : 10 + i,
        star_rating: i % 5 ? 4.8 : null,
        review_count: i % 5 ? i + 2 : 0,
      }),
    ),
  };
}
function fail(status, code, message) {
  throw new ApiError(status, code, message);
}
function publicUser(user) {
  const { digest, ...profile } = user;
  return profile;
}
async function hash(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf)).join(".");
}

// 仅在本标签页已访问过交易页面时同步两件示例商品。独立预览不依赖交易模块。
async function refreshTrade(db) {
  if (sessionStorage.getItem("market-trade-preview") !== "1") return;
  try {
    const trade = await import("/trade/mock-api.js");
    const fresh = await Promise.all([101, 105].map((id) => trade.getProduct("normal", id)));
    for (const { product_id, status, star_rating, review_count } of fresh) {
      const item = db.products.find((p) => p.product_id === product_id);
      if (item) Object.assign(item, { status, star_rating, review_count });
    }
  } catch {
    sessionStorage.removeItem("market-trade-preview");
  }
}

export async function simulate(
  path,
  { method = "GET", query = {}, body = {} } = {},
  previews = new Map(),
) {
  let db;
  try {
    const stored = sessionStorage.getItem(key);
    db = stored === null ? initial() : JSON.parse(stored);
    if (!Array.isArray(db?.users) || !Array.isArray(db.products) || !db.favorites || !db.codes)
      throw Error();
  } catch {
    throw Error("无法读取本页模拟数据，请检查站点存储权限或在新标签页重新开始预览。");
  }
  retainPhotos(db.products);
  const save = (result) => {
    try {
      sessionStorage.setItem(key, JSON.stringify(db));
    } catch {
      throw Error("无法保存本次模拟操作，请检查浏览器的站点存储权限和可用空间。");
    }
    return result;
  };
  const user = db.users.find((u) => u.user_id === db.current);
  const requireUser = () => {
    if (!user) fail(401, "UNAUTHORIZED", "请先登录");
  };
  const verify = () => {
    requireUser();
    if (!user.is_verified) fail(403, "STUDENT_VERIFICATION_REQUIRED", "请先完成校园邮箱认证");
  };
  if (path === "/api/categories") return categories;
  if (path === "/api/me") {
    requireUser();
    return publicUser(user);
  }
  if (path === "/api/logout") {
    db.current = null;
    return save({});
  }
  if (path === "/api/register") {
    if (db.users.some((u) => u.username === body.username)) fail(409, "TAKEN", "用户名已被占用");
    const entry = {
      user_id: db.users.length + 20,
      username: body.username,
      nickname: body.nickname,
      digest: await hash(body.username + "|" + body.password),
      role: "user",
      is_verified: false,
      verification_method: null,
    };
    db.users.push(entry);
    return save(publicUser(entry));
  }
  if (path === "/api/login") {
    const entry = db.users.find((u) => u.username === body.username);
    if (
      !entry ||
      (entry.user_id === 1
        ? body.password !== "demo"
        : entry.digest !== (await hash(entry.username + "|" + body.password)))
    )
      fail(401, "INVALID_LOGIN", "用户名或密码有误");
    db.current = entry.user_id;
    return save(publicUser(entry));
  }
  if (path.startsWith("/api/verification/email/")) {
    requireUser();
    if (!/^[^@\s]+@campus\.example$/.test(body.school_email) || body.school_email.length > 100)
      fail(400, "EMAIL", "模拟邮箱请使用 @campus.example");
    if (path.endsWith("/send")) {
      db.codes[user.user_id] = { email: body.school_email, expires: Date.now() + 300000 };
      return save({ sent: true });
    }
    const issued = db.codes[user.user_id];
    if (
      issued?.email !== body.school_email ||
      issued.expires < Date.now() ||
      body.code !== "123456"
    )
      fail(400, "INVALID_CODE", "请先获取验证码，并在五分钟内输入正确的演示码");
    if (db.users.some((u) => u.email === body.school_email && u !== user))
      fail(409, "TAKEN", "邮箱已绑定");
    delete db.codes[user.user_id];
    Object.assign(user, {
      email: body.school_email,
      is_verified: true,
      verification_method: "email",
      verified_at: new Date().toISOString(),
    });
    return save(publicUser(user));
  }
  if (method === "GET" && path !== "/api/me/products") await refreshTrade(db);
  const list = db.products;
  const id = Number(path.split("/").pop()) || body.product_id;
  const item = list.find((p) => p.product_id === id);
  const ids = db.favorites[db.current] || [];
  const decorate = (p) => ({
    ...p,
    image_url: p.image_urls[0] || null,
    is_favorite: ids.includes(p.product_id),
  });
  if (method === "GET" && path.startsWith("/api/products/")) {
    if (!item) fail(404, "NOT_FOUND", "商品不存在");
    await loadPhotos(item.image_urls, previews);
    return decorate(item);
  }
  if (method === "GET") {
    if (path !== "/api/products") requireUser();
    const rows = list.filter((p) => {
      if (path === "/api/favorites") return ids.includes(p.product_id);
      if (path === "/api/me/products") return p.seller_id === user.user_id;
      return (
        p.status === "on_sale" &&
        (!query.category_id || p.category_id === Number(query.category_id)) &&
        p.title.toLowerCase().includes((query.q || "").toLowerCase())
      );
    });
    const { page = 1, page_size = 20 } = query;
    const items = rows.slice((page - 1) * page_size, page * page_size).map(decorate);
    await loadPhotos(items.map((product) => product.image_url), previews);
    return {
      items,
      total: rows.length,
      page,
      page_size,
    };
  }
  requireUser();
  if (path.startsWith("/api/favorites")) {
    if (!item) fail(404, "NOT_FOUND", "商品不存在");
    db.favorites[db.current] =
      method === "DELETE" ? ids.filter((n) => n !== id) : [...new Set([...ids, id])];
    return save({});
  }
  if (path === "/api/products" && method === "POST") {
    verify();
    const product = {
      ...body,
      product_id: 200 + list.length,
      seller_id: user.user_id,
      status: "on_sale",
      star_rating: null,
      review_count: 0,
    };
    list.unshift(product);
    return savePhotos(product, [], list, save);
  }
  if (method === "PATCH" && item?.seller_id === user.user_id) {
    if (body.status === "on_sale") verify();
    if (!["on_sale", "offline"].includes(item.status)) fail(409, "STATUS", "商品状态已变化");
    const previous = item.image_urls;
    Object.assign(item, body);
    return body.image_urls ? savePhotos(item, previous, list, save) : save(item);
  }
  fail(403, "FORBIDDEN", "无法操作此商品");
}
