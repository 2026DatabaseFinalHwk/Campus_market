import { campuses } from "./campuses.js";
import { amountOf, conditions } from "./listing.js";

const limit = 8;
const storageError = "无法访问本机保存的搜索，请检查浏览器的存储权限和剩余空间。";

function validId(id) {
  return (typeof id === "number" || typeof id === "string") &&
    /^[1-9]\d*$/.test(id) && Number.isSafeInteger(Number(id));
}

function keyFor(user) {
  if (user != null && !validId(user.user_id)) throw Error("账号信息不完整，请重新登录。");
  return "campus-market:saved-searches:v1:" + (user == null ? "guest" : user.user_id);
}

// 只保存明确选择的筛选条件。读回时也走同一白名单，不信任存储中的页码或整条 URL。
function normalize(state) {
  if (state?.source !== "index") return null;
  const result = {};
  if (typeof state.q === "string" && state.q.trim()) result.q = state.q.trim().slice(0, 120);
  if (validId(state.category_id)) result.category_id = String(state.category_id);
  if (campuses.has(state.campus)) result.campus = state.campus;
  if (conditions.includes(state.item_condition)) result.item_condition = state.item_condition;
  if (state.free === "1") {
    if (state.negotiable === "1") return null;
    result.free = "1";
  } else {
    if (state.negotiable === "1") result.negotiable = "1";
    for (const name of ["min_price", "max_price"]) {
      const price = amountOf(state[name]);
      if (price) result[name] = String(Number(price));
    }
    const { min_price: low, max_price: high } = result;
    if (low && high && Number(low) > Number(high)) return null;
  }
  if (!Object.keys(result).length) return null;
  if (["price_asc", "price_desc"].includes(state.sort)) result.sort = state.sort;
  return { source: "index", page: 1, ...result };
}

function indexOfSearch(entries, clean) {
  const key = JSON.stringify(clean);
  return entries.findIndex(entry => JSON.stringify(normalize(entry)) === key);
}

export function isSaved(entries, state) {
  const clean = normalize(state);
  return clean !== null && indexOfSearch(entries, clean) >= 0;
}

function load(key) {
  let raw;
  try {
    raw = localStorage.getItem(key);
  } catch {
    throw Error(storageError);
  }
  if (!raw) return [];
  let entries;
  try {
    entries = JSON.parse(raw);
  } catch {
    return [];
  }
  const result = [];
  if (!Array.isArray(entries)) return result;
  for (const entry of entries) {
    const clean = normalize(entry);
    if (clean && indexOfSearch(result, clean) < 0) result.push(clean);
    if (result.length === limit) break;
  }
  return result;
}

export function readSaved(user, { strict = false } = {}) {
  // 首页角标可降级为空，主动打开列表时应区分存储不可用和暂无记录。
  try {
    return load(keyFor(user));
  } catch (error) {
    if (strict) throw error;
    return [];
  }
}

function update(user, state, remove) {
  const clean = normalize(state);
  if (!clean) throw Error("请先输入关键词或选择有效的筛选条件。");
  const key = keyFor(user);
  const entries = load(key);
  const index = indexOfSearch(entries, clean);
  if (index >= 0) entries.splice(index, 1);
  else if (remove) return entries;
  else {
    if (entries.length === limit) throw Error(`最多保存 ${limit} 条搜索，请先删除一条。`);
    entries.unshift(clean);
  }
  try {
    if (entries.length) localStorage.setItem(key, JSON.stringify(entries));
    else localStorage.removeItem(key);
  } catch {
    throw Error(storageError);
  }
  return entries;
}

export const toggleSaved = (user, state) => update(user, state, false);
export const removeSaved = (user, state) => update(user, state, true);

export function savedLabel(state, groups = []) {
  const item = normalize(state);
  if (!item) return "";
  const { category_id: id, min_price: low, max_price: high } = item;
  const category = id && (groups.find(g => String(g.category_id) === id)?.category_name || "分类 #" + id);
  const price = low && high ? low === high ? "¥" + low : "¥" + low + "–" + high
    : low ? "¥" + low + " 起" : high ? "¥" + high + " 以内" : "";
  const order = { price_asc: "价格升序", price_desc: "价格降序" }[item.sort];
  return [item.q, category, item.campus, item.item_condition, item.free && "免费赠送",
    item.negotiable && "可议价", price, order].filter(Boolean).join(" · ");
}
