import { esc, icon } from "../shared/nav.js";
import { api, gate, params, mock, tradeLink, statusLabel, verification } from "./service.js";
export { categories, catalog, detail, manage };

function imagePath(value) {
  if (!value) return "";
  try {
    const url = new URL(value, location.origin);
    if (["http:", "https:"].includes(url.protocol)) return url.href;
  } catch {}
  return "";
}
function photo(product, src) {
  const fallback = "/market/assets/" + (mock && product.art ? product.art : "empty") + ".svg";
  return `<img src="${esc(imagePath(src) || fallback)}" alt="${esc(product.title)}" data-fallback="${esc(fallback)}">`;
}
document.addEventListener(
  "error",
  (e) => {
    const img = e.target;
    if (img.dataset?.fallback) {
      const fallback = img.dataset.fallback;
      delete img.dataset.fallback;
      img.src = fallback;
    }
  },
  true,
);
const url = (id) => "/market/product.html?product_id=" + Number(id);
const price = (p) => `<strong class="price"><small>¥</small>${esc(p.price)}</strong>`;
function favorite(id, active) {
  return `<button class="fav" data-action="favorite" data-id="${Number(id)}" aria-pressed="${!!active}"
    aria-label="${active ? "取消收藏" : "收藏商品"}">${icon("heart")}</button>`;
}
function actions(p) {
  return ["on_sale", "offline"].includes(p.status)
    ? `<div class="row">
    <a class="btn light" href="/market/edit.html?product_id=${Number(p.product_id)}">编辑</a>
    <button class="btn light" data-id="${Number(p.product_id)}" data-action="${p.status === "on_sale" ? "offline" : "on_sale"}">
    ${p.status === "on_sale" ? "下架" : "重新上架"}</button></div>`
    : "";
}
function card(p, page, ids) {
  const id = Number(p.product_id);
  const mine = page === "mine";
  return `<article class="card">
    <a href="${url(id)}">
      <div class="cover">${photo(p, p.image_url || p.image_urls?.[0])}</div>
      <div class="caption"><h3>${esc(p.title)}</h3>
      <div class="row">${price(p)}${p.listing_tag ? `<small class="tag">${esc(p.listing_tag)}</small>` : ""}
      ${mine || p.status !== "on_sale" ? `<small>${esc(statusLabel[p.status])}</small>` : ""}</div></div>
    </a>${mine ? actions(p) : favorite(id, ids.has(id))}</article>`;
}

// README 未保证商品响应有 is_favorite，登录后按收藏接口分页补齐。
async function favorites(user, items) {
  if (!user) return new Set();
  if (items.every((p) => typeof p.is_favorite === "boolean"))
    return new Set(items.filter((p) => p.is_favorite).map((p) => Number(p.product_id)));
  const ids = new Set();
  for (let page = 1; ; page++) {
    const result = await api("/api/favorites", { query: { page, page_size: 100 } });
    result.items.forEach((p) => ids.add(Number(p.product_id)));
    if (!result.items.length || page * (result.page_size || 100) >= (result.total ?? 0)) break;
  }
  return ids;
}
async function categories() {
  const data = await api("/api/categories");
  return Array.isArray(data) ? data : data.items;
}
function hero(q) {
  return `<section class="hero"><h1>校园好物，接着用<span>。</span></h1>
    <p>在校园里，给闲置找个新主人。</p>
    <form class="search" action="/" role="search">${icon("search")}
      <input name="q" type="search" aria-label="搜索商品" maxlength="120" value="${esc(q)}" placeholder="搜索教材、耳机、台灯…">
      <button>搜索</button></form></section>`;
}
function profile(user) {
  return `<section class="profile"><div><h1>${esc(user.nickname)}</h1>
    <a class="sub" href="/market/verify.html">${verification(user)} ${user.is_verified ? "" : " · 去认证 →"}</a></div>
    <div class="row"><a class="btn light" data-trade href="${tradeLink("wallet")}">我的钱包</a>
    <button class="btn light" data-action="logout">退出登录</button></div></section>`;
}
async function catalog({ page, app, user }) {
  const home = page === "index";
  const q = (params.get("q") || "").trim();
  const category_id = params.get("category_id") || "";
  const number = Math.max(1, Number.parseInt(params.get("page"), 10) || 1);
  const paths = { index: "/api/products", mine: "/api/me/products", favorites: "/api/favorites" };
  const [groups, result] = await Promise.all([
    home ? categories() : [],
    api(paths[page], {
      query: { page: number, page_size: 12, ...(home ? { q, category_id } : {}) },
    }),
  ]);
  const { items, total, page_size } = result;
  const ids =
    page === "favorites"
      ? new Set(items.map((p) => Number(p.product_id)))
      : await favorites(home ? user : null, items);
  const link = (category, n) => {
    const query = new URLSearchParams();
    if (home && q) query.set("q", q);
    if (home && category) query.set("category_id", category);
    if (n > 1) query.set("page", n);
    return location.pathname + (query.size ? "?" + esc(query.toString()) : "");
  };
  const filters = [{ category_id: "", category_name: "全部" }, ...groups]
    .map(
      (g) =>
        `<a href="${link(g.category_id, 1)}" ${String(g.category_id) === category_id ? 'aria-current="true"' : ""}>${esc(g.category_name)}</a>`,
    )
    .join("");
  const title = home
    ? q
      ? `“${esc(q)}” 的搜索结果`
      : "逛逛好物"
    : page === "mine"
      ? "我的发布"
      : "我的收藏";
  const empty = home
    ? "没有找到相关商品，换个关键词或分类试试。"
    : page === "mine"
      ? "你还没有发布过商品。"
      : "还没有收藏，点击商品右上角的爱心就能保存。";
  app.innerHTML = `${home ? hero(q) : page === "mine" ? profile(user) : ""}
    <div class="heading"><h2>${title}</h2><span>共 ${Number(total)} 件</span>
    ${home ? `<nav class="filters" aria-label="商品分类">${filters}</nav>` : ""}</div>
    ${
      items.length
        ? `<section class="grid">${items.map((p) => card(p, page, ids)).join("")}</section>`
        : `<div class="panel empty"><p>${number > 1 ? "该页没有商品。" : empty}</p><a class="btn light" href="${number > 1 ? link(category_id, 1) : page === "mine" ? "/market/edit.html" : "/"}">${number > 1 ? "回到第一页" : page === "mine" ? "去发布" : "浏览全部商品"}</a></div>`
    }
    <div class="pager">${number > 1 ? `<a href="${link(category_id, number - 1)}">← 上一页</a>` : ""}
    ${number * page_size < total ? `<a href="${link(category_id, number + 1)}">下一页 →</a>` : ""}</div>`;
}
async function detail({ app, user }) {
  const id = params.get("product_id");
  if (!/^[1-9]\d*$/.test(id)) throw Error("商品编号无效");
  const p = await api("/api/products/" + id);
  const own = user && Number(user.user_id) === Number(p.seller_id);
  const ids = await favorites(user, [p]);
  const images = (p.image_urls || []).map(imagePath).filter(Boolean);
  const rating =
    p.star_rating == null || !Number(p.review_count)
      ? "暂无评价"
      : `★ ${Number(p.star_rating).toFixed(1)} 分 · ${Number(p.review_count)} 条评价`;
  document.title = p.title + " · 校园集市";
  app.innerHTML = `<a class="crumb" href="/">← 返回集市</a>
    <article class="panel product"><div><div class="cover">${photo(p, images[0])}</div>
    ${images.length > 1 ? `<div class="thumbs">${images.map((src, i) => `<button aria-label="第 ${i + 1} 张图片">${photo(p, src)}</button>`).join("")}</div>` : ""}</div>
    <div><div class="row"><small class="tag">${esc(statusLabel[p.status])}</small>商品 #${Number(id)}</div>
    <h1>${esc(p.title)}</h1>${price(p)} ${p.listing_tag ? `<span class="tag">${esc(p.listing_tag)}</span>` : ""}
    <p class="description">${esc(p.description || "卖家还没有填写描述。")}</p>
    <p class="seller">校园卖家 #${Number(p.seller_id)}　${rating}</p>
    <div class="row">${own ? actions(p) : p.status === "on_sale" ? `<a class="btn" data-trade="${Number(id)}" href="${tradeLink("checkout", id)}">去结算 ${icon("arrow")}</a>` : "当前无法购买"}
    ${favorite(id, ids.has(Number(id)))}</div>
    ${mock && !own && p.status === "on_sale" ? '<p class="sub">' + (["101", "105"].includes(id) ? "联合预览使用 B 组的模拟买家，需在结算页再次确认。" : "此样例仅供浏览。模拟结算请选数据库教材或英语四级真题。") + "</p>" : ""}</div></article>`;
  app.querySelectorAll(".thumbs button").forEach(
    (button) =>
      (button.onclick = () => {
        app.querySelector(".cover img").src = button.querySelector("img").src;
      }),
  );
}
async function manage(button, { user, page, toast }) {
  const { action, id } = button.dataset;
  if (!user) return location.assign(gate("login"));
  if (action === "logout") {
    await api("/api/logout", { method: "POST" });
    return location.replace("/");
  }
  if (action === "favorite") {
    const active = button.getAttribute("aria-pressed") === "true";
    if (active) await api("/api/favorites/" + id, { method: "DELETE" });
    else await api("/api/favorites", { method: "POST", body: { product_id: Number(id) } });
    if (page === "favorites") return location.reload();
    button.setAttribute("aria-pressed", !active);
    button.setAttribute("aria-label", active ? "收藏商品" : "取消收藏");
    return toast(active ? "已取消收藏" : "已加入收藏");
  }
  if (action === "on_sale" && !user.is_verified) return location.assign(gate("verify"));
  await api("/api/products/" + id, { method: "PATCH", body: { status: action } });
  location.reload();
}
