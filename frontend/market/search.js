import { params, productId, mock } from "./service.js";
import { campuses } from "./campuses.js";
import { conditions } from "./listing.js";

const paths = { index: "/", mine: "/market/mine.html", favorites: "/market/favorites.html" };

function positive(value) {
  return /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) ? value : "";
}

// 列表与详情都从 URL 读取相同的有限参数，不保存整条来路地址。
export function listState(source) {
  const home = source === "index";
  const live = home && !mock;
  const campus = params.get("campus");
  const sort = params.get("sort");
  const condition = params.get("item_condition");
  const free = live && params.get("free") === "1";
  const price = (name) => {
    const value = params.get(name) || "";
    return live && /^\d{1,8}(?:\.\d{1,2})?$/.test(value) ? value : "";
  };
  return {
    source,
    q: home ? (params.get("q") || "").trim().slice(0, 120) : "",
    category_id: home ? positive(params.get("category_id")) : "",
    campus: live && campuses.has(campus) ? campus : "",
    min_price: free ? "" : price("min_price"),
    max_price: free ? "" : price("max_price"),
    item_condition: live && conditions.includes(condition) ? condition : "",
    negotiable: live && !free && params.get("negotiable") === "1" ? "1" : "",
    free: free ? "1" : "",
    sort: live && ["price_asc", "price_desc"].includes(sort) ? sort : "",
    page: Number(positive(params.get("page"))) || 1,
  };
}

export function searchFilters(state) {
  if (state.source !== "index") return {};
  const keys = ["q", "category_id"];
  if (!mock) keys.push("campus", "min_price", "max_price", "item_condition", "negotiable", "free", "sort");
  return Object.fromEntries(keys.filter((key) => state[key]).map((key) => [key, state[key]]));
}

// 分类切换和搜索都以表单当前值为准，避免还没点“应用筛选”的条件丢失。
export function submittedState(state, fields, category = state.category_id) {
  const free = fields.deal === "free";
  return {
    ...state,
    q: fields.q.trim(),
    category_id: category,
    campus: fields.campus || "",
    min_price: free ? "" : fields.min_price || "",
    max_price: free ? "" : fields.max_price || "",
    item_condition: fields.item_condition || "",
    free: free ? "1" : "",
    negotiable: fields.deal === "negotiable" ? "1" : "",
    sort: fields.sort === "latest" ? "" : fields.sort,
    page: 1,
  };
}

export function reversedPrices({ min_price, max_price }) {
  return Boolean(min_price && max_price && Number(min_price) > Number(max_price));
}

function addFilters(query, state) {
  for (const [key, value] of Object.entries(searchFilters(state))) query.set(key, value);
  if (state.page > 1) query.set("page", state.page);
  if (params.get("api_mode") === "live" && !mock) query.set("api_mode", "live");
  return query.size ? "?" + query.toString() : "";
}

export function listUrl(state) {
  return paths[state.source] + addFilters(new URLSearchParams(), state);
}

export function detailUrl(id, state) {
  const query = new URLSearchParams({ product_id: productId(id) });
  if (state.source !== "index") query.set("from", state.source);
  return "/market/product.html" + addFilters(query, state);
}

export function breadcrumb(id) {
  const from = params.get("from");
  const state = listState(["mine", "favorites"].includes(from) ? from : "index");
  const names = {
    index: Object.keys(searchFilters(state)).length ? "返回搜索结果" : "返回集市",
    mine: "返回我的发布",
    favorites: "返回我的收藏",
  };
  return { href: listUrl(state) + "#item-" + productId(id), text: names[state.source] };
}

// 仅滚动到需要的位置，第一屏的商品不会把搜索栏顶出屏幕。
export function restoreList(app) {
  if (location.hash === "#results") {
    const heading = app.querySelector("#results");
    heading?.focus({ preventScroll: true });
    heading?.scrollIntoView({ block: "start" });
  }
  const match = /^#item-([1-9]\d*)$/.exec(location.hash);
  if (match) {
    const link = app.querySelector(`[data-item="${match[1]}"] > a`);
    link?.focus({ preventScroll: true });
    link?.scrollIntoView({ block: "nearest" });
  }
  const active = app.querySelector(".filters [aria-current]");
  if (!active) return;
  const nav = active.parentElement;
  if (nav.scrollWidth > nav.clientWidth) {
    const left = active.getBoundingClientRect().left - nav.getBoundingClientRect().left;
    nav.scrollLeft += left - (nav.clientWidth - active.offsetWidth) / 2;
  }
}
