import { esc, icon } from "../shared/nav.js";
import { canTrade, managementOnly } from "../shared/account.js";
import { campuses, readCampus } from "./campuses.js";
import { listingTraits, priceLabel } from "./listing.js";
import {
  breadcrumb, detailUrl, listState, listUrl, restoreList, reversedPrices, searchFilters, submittedState,
} from "./search.js";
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

function photo(product, src, eager = false, alt = product.title) {
  const fallback = "/market/assets/" + (mock && product.art ? product.art : "empty") + ".svg";
  return `<img loading="${eager ? "eager" : "lazy"}" decoding="async" src="${esc(imagePath(src) || fallback)}" alt="${esc(alt)}" referrerpolicy="no-referrer" data-fallback="${esc(fallback)}">`;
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
function favorite(id, active) {
  return `<button class="fav" data-action="favorite" data-id="${productId(id)}" aria-pressed="${!!active}"
    ${active == null ? "disabled" : ""} aria-label="${active == null ? "正在查询收藏状态" : active ? "取消收藏" : "收藏商品"}">${icon("heart")}</button>`;
}
function isManager(user) {
  return !mock && managementOnly(user);
}
function actions(p, user) {
  if (p.moderation_reason != null)
    return `<p class="removed-note"><strong>管理员已限制展示</strong>${esc(p.moderation_reason || "如有疑问，请联系管理员。")}</p>`;
  if (isManager(user) && p.status === "offline")
    return '<p class="sub">管理员的历史商品不能重新上架。</p>';
  return ["on_sale", "offline"].includes(p.status)
    ? `<div class="row">
    <a class="btn light" href="/market/edit.html?product_id=${Number(p.product_id)}">编辑</a>
    <button class="btn light" data-id="${Number(p.product_id)}" data-action="${p.status === "on_sale" ? "offline" : "on_sale"}">
    ${p.status === "on_sale" ? "下架" : "重新上架"}</button></div>`
    : "";
}
function card(p, state, user, eager = false) {
  const id = productId(p.product_id);
  const mine = state.source === "mine";
  const { campus } = readCampus(p.description, p.campus);
  const cover = p.image_url || p.image_urls?.[0];
  const sample = typeof cover === "string" && cover.startsWith("/market/photos/") && p.title.startsWith("【样例】");
  return `<article class="card" data-item="${id}">
    <a href="${esc(detailUrl(id, state))}">
      <div class="cover">${photo(p, cover, eager, "")}${sample ? '<span class="sample-label">样例</span>' : ""}</div>
      <div class="caption"><div class="card-title"><h3>${esc(sample ? p.title.slice("【样例】".length) : p.title)}</h3>
      ${campus ? `<span class="campus">${icon("pin")}${campus}</span>` : ""}</div>
      <div class="row">${priceLabel(p.price)}${p.listing_tag ? `<small class="tag">${esc(p.listing_tag)}</small>` : ""}
      ${mine || p.status !== "on_sale" ? `<small>${esc(statusLabel[p.status])}</small>` : ""}</div>
      ${listingTraits(p)}</div>
    </a>${mine ? actions(p, user) : favorite(id, state.source === "favorites" || (user ? p.is_favorite : false))}</article>`;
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
function hero(state) {
  const { q, category_id: category } = state;
  const compact = Object.keys(searchFilters(state)).length > 0;
  return `<section class="hero${compact ? " compact" : ""}"><h1>中山大学校园二手集市</h1>
    <p>广州、深圳、珠海，三校区五校园共享闲置。</p>
    <form id="market-search" class="search" action="/" role="search">${icon("search")}
      ${category ? `<input type="hidden" name="category_id" value="${esc(category)}">` : ""}
      <input name="q" type="search" aria-label="搜索商品" maxlength="120" value="${esc(q)}" placeholder="${mock ? "搜索教材、耳机、台灯…" : "搜索商品名称、描述或标签…"}">
      <button>搜索</button></form></section>`;
}

// 使用 form 关联顶部搜索框。两处提交都会带上关键词和筛选条件，回到第一页。
function filterBar(state, invalidPrice) {
  const option = (value, text, selected) =>
    `<option value="${value}"${value === selected ? " selected" : ""}>${text}</option>`;
  const price = (name, label) => `<input form="market-search" name="${name}" inputmode="decimal"
    aria-label="${label}（元）" placeholder="${label}" maxlength="11" value="${esc(state[name])}"
    pattern="[0-9]{1,8}([.][0-9]{1,2})?" title="请输入非负金额，整数最多 8 位，小数最多 2 位">`;
  const { min_price: low, max_price: high } = state;
  const priceRange = low && high ? `¥${low}–${high}` : low ? `¥${low} 起` : high ? `¥${high} 以内` : "不限价格";
  const order = { price_asc: "价格升序", price_desc: "价格降序" }[state.sort] || "最新发布";
  return `<button type="button" class="filter-toggle" aria-controls="catalog-tools" aria-expanded="${invalidPrice}">
    <span>${esc(state.campus || "全部校区")} · ${esc(priceRange)} · ${order}</span>
    <strong>筛选</strong>
  </button>
  <div id="catalog-tools" class="catalog-tools" role="group" aria-label="商品筛选">
    <label class="pickup-filter">${icon("pin")}<select form="market-search" name="campus" aria-label="交易校区">
      <option value="">全部校区</option>
      ${[...campuses.keys()].map((name) => option(name, name, state.campus)).join("")}
    </select></label>
    <div class="price-filter"><span>价格（元）</span>${price("min_price", "最低价")}<span>–</span>${price("max_price", "最高价")}</div>
    <select form="market-search" name="sort" aria-label="商品排序">
      ${option("latest", "最新发布", state.sort)}
      ${option("price_asc", "价格从低到高", state.sort)}
      ${option("price_desc", "价格从高到低", state.sort)}
    </select>
    <div class="filter-actions">
      <button form="market-search" type="submit" class="btn">应用筛选</button>
      <a href="${esc(listUrl({source: "index"}))}" aria-label="清空关键词、分类与筛选条件">重置</a>
    </div>
  </div>`;
}

function bindFilters(app, state) {
  const form = app.querySelector("#market-search");
  const toggle = app.querySelector(".filter-toggle");
  if (toggle) {
    toggle.onclick = () => toggle.setAttribute("aria-expanded", toggle.getAttribute("aria-expanded") !== "true");
    const { min_price: low, max_price: high } = form.elements;
    function checkBounds() {
      const invalid = reversedPrices({ min_price: low.value, max_price: high.value });
      high.setCustomValidity(invalid ? "最高价不能低于最低价" : "");
    }
    checkBounds();
    low.addEventListener("input", checkBounds);
    high.addEventListener("input", checkBounds);
    // 折叠后从顶部搜索，也必须先展开有误的价格输入框再让浏览器聚焦。
    app.querySelector("#catalog-tools").addEventListener("invalid", () => {
      toggle.setAttribute("aria-expanded", "true");
    }, true);
  }

  function submit(event, category) {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const fields = Object.fromEntries(new FormData(form));
    location.assign(listUrl(submittedState(state, fields, category)));
  }
  form.onsubmit = (event) => submit(event);
  app.querySelector(".filters").onclick = (event) => {
    const link = event.target.closest("a");
    if (!link || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    submit(event, link.dataset.category);
  };
}

function pager(state, total, size) {
  const last = Math.ceil(total / size);
  if (last <= 1) return "";
  const { page } = state;
  const url = (n) => esc(listUrl({ ...state, page: n }) + "#results");
  return `<nav class="pager" aria-label="商品翻页">
    ${page > 1 ? `<a rel="prev" href="${url(page - 1)}">← 上一页</a>` : ""}
    <span aria-current="page">第 ${page} / ${last} 页</span>
    ${page < last ? `<a rel="next" href="${url(page + 1)}">下一页 →</a>` : ""}
  </nav>`;
}
function profile(user) {
  return `<section class="profile"><div><h1>${esc(user.nickname)}</h1>
    <span class="sub">用户编号 #${Number(user.user_id)}</span>
    <a class="sub" href="${esc(gate("verify"))}">${verification(user)} ${canTrade(user) || isManager(user) ? "" : " · 去认证 →"}</a></div>
    <div class="row">${mock ? "" : '<a class="btn light" href="/market/profile.html">个人资料</a><a class="btn light" href="/market/inbox.html">我的消息</a>'}
    <a class="btn light" data-trade href="${tradeLink("wallet")}">我的钱包</a>
    <button class="btn light" data-action="logout">退出登录</button></div></section>`;
}
async function catalog({ page, app, user }) {
  const home = page === "index";
  const state = listState(page);
  const { q, category_id, page: number } = state;
  const invalidPrice = reversedPrices(state);
  const paths = { index: "/api/products", mine: "/api/me/products", favorites: "/api/favorites" };
  const [groups, result] = await Promise.all([
    home ? categories() : [],
    invalidPrice ? null : api(paths[page], {
      query: { page: number, page_size: 12, ...(!mock && { view: "card" }), ...searchFilters(state) },
    }),
  ]);
  const { items, total, page_size } = result || { items: [] };
  if (result && !items.length && number > 1 && Number.isInteger(page_size) && page_size > 0 && total >= 0) {
    const last = Math.max(1, Math.ceil(total / page_size));
    if (number > last) {
      location.replace(listUrl({ ...state, page: last }));
      return;
    }
  }
  const link = (category, n) => esc(listUrl({ ...state, category_id: category, page: n }));
  const resetKeyword = esc(listUrl({ ...state, q: "", page: 1 }));
  const filters = [{ category_id: "", category_name: "全部" }, ...groups]
    .map(
      (g) =>
        `<a href="${link(g.category_id, 1)}" data-category="${esc(g.category_id)}" ${String(g.category_id) === category_id ? 'aria-current="true"' : ""}>${esc(g.category_name)}</a>`,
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
    ? "没有找到相关商品，换个关键词或放宽筛选条件试试。"
    : page === "mine"
      ? "你还没有发布过商品。"
      : "还没有收藏，点击商品右上角的爱心就能保存。";
  app.innerHTML = `${home ? hero(state) : page === "mine" ? profile(user) : ""}
    <div class="heading"><h2 id="results" tabindex="-1">${title}</h2>${result ? `<span>共 ${Number(total)} 件</span>` : ""}
    ${q ? `<a class="reset-search" href="${resetKeyword}">清除关键词 ×</a>` : ""}
    ${home ? `<nav class="filters" aria-label="商品分类">${filters}</nav>` : ""}</div>
    ${home && !mock ? filterBar(state, invalidPrice) : ""}
    ${
      invalidPrice
        ? `<div class="notice" role="alert">最高价不能低于最低价，请调整价格后再筛选。
            <a href="${esc(listUrl({ ...state, min_price: "", max_price: "", page: 1 }))}">清除价格限制</a></div>`
        : items.length
        ? `<section class="grid">${items.map((p, index) => card(p, state, user, index < 2)).join("")}</section>`
        : `<div class="panel empty"><p>${number > 1 ? "该页没有商品。" : empty}</p><a class="btn light" href="${number > 1 ? link(category_id, 1) : page === "mine" ? "/market/edit.html" : "/"}">${number > 1 ? "回到第一页" : page === "mine" ? "去发布" : "浏览全部商品"}</a></div>`
    }
    ${result ? pager(state, total, page_size) : ""}`;
  if (home) bindFilters(app, state);
  restoreList(app);
  if (home && user) loadFavorites(app);
}
function recentReviews(p) {
  if (mock || !p.recent_reviews?.length) return "";
  const entries = p.recent_reviews.map((review) => {
    const date = (review.created_at || "").slice(0, 10);
    const score = Number(review.rating);
    return `<li>
      <div class="review-meta"><span aria-hidden="true">${"★".repeat(score)}${"☆".repeat(5 - score)}</span>
      <strong>${score} 分</strong><time datetime="${esc(date)}">${esc(date)}</time></div>
      <p>${esc(review.content || "买家只打了分，没有写下评价。")}</p>
    </li>`;
  });
  return `<section class="panel seller-reviews" aria-labelledby="review-title">
    <h2 id="review-title">卖家近期评价</h2>
    <ul>${entries.join("")}</ul>
  </section>`;
}
function relatedListings(p, user) {
  if (mock || !p.related?.length) return "";
  const state = { source: "index", category_id: p.category_id, page: 1 };
  return `<section class="related-listings" aria-labelledby="related-title">
    <div class="heading">
      <h2 id="related-title">同类在售</h2>
      ${p.campus ? "<span>同校区优先</span>" : ""}
      <a href="${esc(listUrl(state))}#results">查看全部 →</a>
    </div>
    <div class="grid">${p.related.map((item) => card(item, state, user)).join("")}</div>
  </section>`;
}
async function detail({ app, user }) {
  const id = productId(params.get("product_id"));
  const p = await api("/api/products/" + id, mock ? undefined : { query: { include: "related" } });
  if (productId(p.product_id) !== id) throw Error("返回的商品编号不一致，请重新加载");
  const own = user && Number(user.user_id) === Number(p.seller_id);
  const available = p.status === "on_sale" && p.can_purchase !== false;
  const afterLogin = (href) => esc(user ? href : gate("login", href));
  const inbox = "/market/inbox.html?product_id=" + id;
  const consultHref = (user?.email_registration || user?.sysu_sso) && !canTrade(user) ? gate("verify", inbox) : inbox;
  const consult = p.negotiable && Number(p.price) > 0 ? "咨询与议价" : "咨询卖家";
  const report = mock || own || p.status === "offline" ? "" : `<a class="report-listing" href="${afterLogin(tradeLink("report", id))}">举报商品</a>`;
  const images = (p.image_urls || []).filter(imagePath);
  const rating =
    p.star_rating == null || !Number(p.review_count)
      ? "暂无评价"
      : `★ ${Number(p.star_rating).toFixed(1)} 分 · ${Number(p.review_count)} 条评价`;
  const { campus, description } = readCampus(p.description, p.campus);
  const back = breadcrumb(id);
  document.title = p.title + " · 中山大学校园二手集市";
  app.innerHTML = `<a class="crumb" href="${esc(back.href)}">← ${back.text}</a>
    <article class="panel product"><div><div class="cover">${photo(p, images[0], true)}</div>
    ${images[0]?.startsWith("/market/photos/") ? '<p class="sub">同类物品实拍图，仅供课程演示。请勿真实付款或线下面交。</p>' : ""}
    ${images.length > 1 ? `<div class="thumbs">${images.map((src, i) => `<button aria-label="第 ${i + 1} 张图片">${photo(p, src)}</button>`).join("")}</div>` : ""}</div>
    <div><div class="row"><small class="tag">${esc(statusLabel[p.status])}</small>商品 #${Number(id)}${report}</div>
    <h1>${esc(p.title)}</h1>
    <div class="row listing-price">${priceLabel(p.price)}${p.listing_tag ? `<span class="tag">${esc(p.listing_tag)}</span>` : ""}</div>
    ${listingTraits(p)}
    ${!mock && !own && available && p.negotiated_price != null ? `<div class="agreed-price">你的议定价 ${priceLabel(p.negotiated_price)}</div>` : ""}
    <div class="location">${icon("pin")}<strong>${campus || "交易校区待确认"}</strong>
    ${campus ? `<span>${campuses.get(campus)}</span>` : ""}
    ${p.meetup_location ? `<span class="meetup">面交地点 · ${esc(p.meetup_location)}</span>` : ""}</div>
    <p class="description">${esc(description || "卖家还没有填写描述。")}</p>
    <p class="seller">校园卖家 <strong>${!mock && p.seller_nickname ? esc(p.seller_nickname) : "#" + Number(p.seller_id)}</strong>　${rating}</p>
    <div class="row product-actions">${own ? actions(p, user) : isManager(user)
      ? '<span class="sub">管理员负责仲裁，请切换普通买家账号后交易。</span>'
      : available ? `<a class="btn" data-trade="${Number(id)}" href="${tradeLink("checkout", id)}">去结算 ${icon("arrow")}</a>` : "当前无法购买"}
    ${!mock && own ? '<a class="btn light" href="/market/inbox.html">回复咨询</a>' : ""}
    ${!mock && !own && available && !isManager(user) ? `<a class="btn light" href="${afterLogin(consultHref)}">${consult}</a>` : ""}
    ${favorite(id, user ? p.is_favorite : false)}</div>
    ${mock && !own && p.status === "on_sale" ? '<p class="sub">' + ([101, 105].includes(id) ? "联合预览使用 B 组的模拟买家，需在结算页再次确认。" : "此样例仅供浏览。模拟结算请选数据库教材或英语四级真题。") + "</p>" : ""}</div></article>
    ${recentReviews(p)}
    ${relatedListings(p, user)}`;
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
  if (action === "on_sale" && !canTrade(user)) return location.assign(gate("verify"));
  await api("/api/products/" + id, { method: "PATCH", body: { status: action } });
  button.dataset.leaving = "true";
  location.reload();
}
