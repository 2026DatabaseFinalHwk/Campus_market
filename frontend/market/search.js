import { params, productId } from "./service.js";

const paths = { index: "/", mine: "/market/mine.html", favorites: "/market/favorites.html" };

function positive(value) {
  return /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) ? value : "";
}

// 列表与详情都从 URL 读取相同的有限参数，不保存整条来路地址。
export function listState(source) {
  const home = source === "index";
  return {
    source,
    q: home ? (params.get("q") || "").trim().slice(0, 120) : "",
    category_id: home ? positive(params.get("category_id")) : "",
    page: Number(positive(params.get("page"))) || 1,
  };
}

function addFilters(query, { source, q, category_id, page }) {
  if (source === "index" && q) query.set("q", q);
  if (source === "index" && category_id) query.set("category_id", category_id);
  if (page > 1) query.set("page", page);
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
    index: state.q || state.category_id ? "返回搜索结果" : "返回集市",
    mine: "返回我的发布",
    favorites: "返回我的收藏",
  };
  return { href: listUrl(state) + "#item-" + productId(id), text: names[state.source] };
}

// 仅滚动到需要的位置，第一屏的商品不会把搜索栏顶出屏幕。
export function restoreList(app) {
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
