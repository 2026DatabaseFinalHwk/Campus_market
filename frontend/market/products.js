import { esc, icon } from "../shared/nav.js";
import { campuses, readCampus } from "./campuses.js";
import {
  api,
  gate,
  params,
  mock,
  tradeLink,
  statusLabel,
  verification,
  imagePath,
  productId,
} from "./service.js";
export { categories, catalog, detail, manage };

function photo(product, src) {
  const fallback = "/market/assets/" + (mock && product.art ? product.art : "empty") + ".svg";
  return `<img src="${esc(imagePath(src) || fallback)}" alt="${esc(product.title)}" referrerpolicy="no-referrer" data-fallback="${esc(fallback)}">`;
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
const url = (id) => "/market/product.html?product_id=" + productId(id);
const price = (p) => `<strong class="price"><small>¥</small>${esc(p.price)}</strong>`;
function favorite(id, active) {
  return `<button class="fav" data-action="favorite" data-id="${productId(id)}" aria-pressed="${!!active}"
    ${active == null ? "disabled" : ""} aria-label="${active == null ? "正在查询收藏状态" : active ? "取消收藏" : "收藏商品"}">${icon("heart")}</button>`;
}
function actions(p) {
  return ["on_sale", "offline"].includes(p.status)
    ? `<div class="row">
    <a class="btn light" href="/market/edit.html?product_id=${Number(p.product_id)}">编辑</a>
    <button class="btn light" data-id="${Number(p.product_id)}" data-action="${p.status === "on_sale" ? "offline" : "on_sale"}">
    ${p.status === "on_sale" ? "下架" : "重新上架"}</button></div>`
    : "";
}
function card(p, page, user) {
  const id = productId(p.product_id);
  const mine = page === "mine";
  const { campus } = readCampus(p.description);
  return `<article class="card">
    <a href="${url(id)}">
      <div class="cover">${photo(p, p.image_url || p.image_urls?.[0])}</div>
      <div class="caption"><div class="card-title"><h3>${esc(p.title)}</h3>
      ${campus ? `<span class="campus">${icon("pin")}${campus}</span>` : ""}</div>
      <div class="row">${price(p)}${p.listing_tag ? `<small class="tag">${esc(p.listing_tag)}</small>` : ""}
      ${mine || p.status !== "on_sale" ? `<small>${esc(statusLabel[p.status])}</small>` : ""}</div></div>
    </a>${mine ? actions(p) : favorite(id, page === "favorites" || (user ? p.is_favorite : false))}</article>`;
}

// 商品接口未返回 is_favorite 时再补查，先显示商品，不把收藏故障扩大到整个页面。
async function loadFavorites(app) {
  const pending = [...app.querySelectorAll(".fav:disabled")];
  if (!pending.length) return;
  const ids = new Set();
  try {
    for (let page = 1; ; page++) {
      const result = await api("/api/favorites", { query: { page, page_size: 100 } });
      result.items.forEach((p) => ids.add(productId(p.product_id)));
      if (
        !result.items.length ||
        page * (result.page_size || 100) >= (result.total ?? 0) ||
        pending.every((button) => ids.has(Number(button.dataset.id)))
      )
        break;
    }
    for (const button of pending) {
      const id = Number(button.dataset.id);
      button.outerHTML = favorite(id, ids.has(id));
    }
  } catch (error) {
    for (const button of pending) button.setAttribute("aria-label", "收藏状态暂不可用");
    const info = document.createElement("p");
    info.className = "notice";
    info.setAttribute("role", "status");
    if (error.status === 401) {
      info.innerHTML = `登录已过期。<a href="${esc(gate("login"))}">重新登录</a>`;
    } else {
      info.innerHTML = '收藏状态暂不可用。<button type="button">重试</button>';
      info.querySelector("button").onclick = () => {
        info.remove();
        loadFavorites(app);
      };
    }
    app.querySelector(".grid,.product").before(info);
  }
}
async function categories() {
  const data = await api("/api/categories");
  return Array.isArray(data) ? data : data.items;
}
function hero(q, category) {
  return `<section class="hero"><h1>中山大学校园二手集市</h1>
    <p>广州、深圳、珠海，三校区五校园共享闲置。</p>
    <form class="search" action="/" role="search">${icon("search")}
      ${category ? `<input type="hidden" name="category_id" value="${esc(category)}">` : ""}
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
  const requestedCategory = params.get("category_id");
  const category_id =
    /^[1-9]\d*$/.test(requestedCategory) && Number.isSafeInteger(Number(requestedCategory))
      ? requestedCategory
      : "";
  const requestedPage = Number(params.get("page"));
  const number = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const paths = { index: "/api/products", mine: "/api/me/products", favorites: "/api/favorites" };
  const [groups, result] = await Promise.all([
    home ? categories() : [],
    api(paths[page], {
      query: { page: number, page_size: 12, ...(home ? { q, category_id } : {}) },
    }),
  ]);
  const { items, total, page_size } = result;
  if (!items.length && number > 1 && Number.isInteger(page_size) && page_size > 0 && total >= 0) {
    const last = Math.max(1, Math.ceil(total / page_size));
    if (number > last) {
      const target = new URL(location.href);
      target.searchParams.set("page", last);
      location.replace(target.href);
      return;
    }
  }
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
  app.innerHTML = `${home ? hero(q, category_id) : page === "mine" ? profile(user) : ""}
    <div class="heading"><h2>${title}</h2><span>共 ${Number(total)} 件</span>
    ${home ? `<nav class="filters" aria-label="商品分类">${filters}</nav>` : ""}</div>
    ${
      items.length
        ? `<section class="grid">${items.map((p) => card(p, page, user)).join("")}</section>`
        : `<div class="panel empty"><p>${number > 1 ? "该页没有商品。" : empty}</p><a class="btn light" href="${number > 1 ? link(category_id, 1) : page === "mine" ? "/market/edit.html" : "/"}">${number > 1 ? "回到第一页" : page === "mine" ? "去发布" : "浏览全部商品"}</a></div>`
    }
    <div class="pager">${number > 1 ? `<a href="${link(category_id, number - 1)}">← 上一页</a>` : ""}
    ${number * page_size < total ? `<a href="${link(category_id, number + 1)}">下一页 →</a>` : ""}</div>`;
  if (home && user) loadFavorites(app);
}
async function detail({ app, user }) {
  const id = productId(params.get("product_id"));
  const p = await api("/api/products/" + id);
  if (productId(p.product_id) !== id) throw Error("返回的商品编号不一致，请重新加载");
  const own = user && Number(user.user_id) === Number(p.seller_id);
  const images = (p.image_urls || []).map(imagePath).filter(Boolean);
  const rating =
    p.star_rating == null || !Number(p.review_count)
      ? "暂无评价"
      : `★ ${Number(p.star_rating).toFixed(1)} 分 · ${Number(p.review_count)} 条评价`;
  const { campus, description } = readCampus(p.description);
  document.title = p.title + " · 中山大学校园二手集市";
  app.innerHTML = `<a class="crumb" href="/">← 返回集市</a>
    <article class="panel product"><div><div class="cover">${photo(p, images[0])}</div>
    ${images.length > 1 ? `<div class="thumbs">${images.map((src, i) => `<button aria-label="第 ${i + 1} 张图片">${photo(p, src)}</button>`).join("")}</div>` : ""}</div>
    <div><div class="row"><small class="tag">${esc(statusLabel[p.status])}</small>商品 #${Number(id)}</div>
    <h1>${esc(p.title)}</h1>${price(p)} ${p.listing_tag ? `<span class="tag">${esc(p.listing_tag)}</span>` : ""}
    <div class="location">${icon("pin")}<strong>${campus || "交易校区待确认"}</strong>
    ${campus ? `<span>${campuses.get(campus)}</span>` : ""}</div>
    <p class="description">${esc(description || "卖家还没有填写描述。")}</p>
    <p class="seller">校园卖家 #${Number(p.seller_id)}　${rating}</p>
    <div class="row">${own ? actions(p) : p.status === "on_sale" ? `<a class="btn" data-trade="${Number(id)}" href="${tradeLink("checkout", id)}">去结算 ${icon("arrow")}</a>` : "当前无法购买"}
    ${favorite(id, user ? p.is_favorite : false)}</div>
    ${mock && !own && p.status === "on_sale" ? '<p class="sub">' + ([101, 105].includes(id) ? "联合预览使用 B 组的模拟买家，需在结算页再次确认。" : "此样例仅供浏览。模拟结算请选数据库教材或英语四级真题。") + "</p>" : ""}</div></article>`;
  if (user) loadFavorites(app);
  app.querySelectorAll(".thumbs button").forEach(
    (button) =>
      (button.onclick = () => {
        app.querySelector(".cover").replaceChildren(button.querySelector("img").cloneNode());
      }),
  );
}
async function manage(button, { user, page, toast }) {
  const { action, id } = button.dataset;
  if (!user) return location.assign(gate("login"));
  if (action === "logout") {
    await api("/api/logout", { method: "POST" });
    button.dataset.leaving = "true";
    return location.replace("/");
  }
  if (action === "favorite") {
    const active = button.getAttribute("aria-pressed") === "true";
    if (active) await api("/api/favorites/" + id, { method: "DELETE" });
    else await api("/api/favorites", { method: "POST", body: { product_id: Number(id) } });
    if (page === "favorites") {
      button.dataset.leaving = "true";
      return location.reload();
    }
    button.setAttribute("aria-pressed", !active);
    button.setAttribute("aria-label", active ? "收藏商品" : "取消收藏");
    return toast(active ? "已取消收藏" : "已加入收藏");
  }
  if (action === "on_sale" && !user.is_verified) return location.assign(gate("verify"));
  await api("/api/products/" + id, { method: "PATCH", body: { status: action } });
  button.dataset.leaving = "true";
  location.reload();
}
