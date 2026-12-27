import { esc, icon } from "../shared/nav.js";
import { campuses } from "./campuses.js";
import { conditions } from "./listing.js";
import { listUrl, reversedPrices, searchFilters, submittedState } from "./search.js";
import { readSaved, toggleSaved, removeSaved, isSaved, savedLabel } from "./saved.js";
import { bindSuggestions } from "./suggest.js";

const lineIcon = (path) => `<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none"
  stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="${path}"/></svg>`;
const bookmark = lineIcon("M6 3h12a1 1 0 0 1 1 1v17l-7-5-7 5V4a1 1 0 0 1 1-1Z");
const sliders = lineIcon("M3 7h4m4 0h10M3 17h10m4 0h4M7 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0m6 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0");
const stack = lineIcon("M3 4h12v16l-6-4-6 4zM18 7h3v14l-3-2");
const reset = (state, fields) => esc(listUrl({ ...state, ...fields, page: 1 }));

export function appliedFilters(state) {
  const { min_price: low, max_price: high } = state;
  const range = low && high ? `¥${low}–${high}` : low ? `¥${low} 起` : high ? `¥${high} 以内` : "";
  return [
    [state.item_condition, { item_condition: "" }],
    [state.free ? "免费赠送" : state.negotiable ? "可议价" : "", { negotiable: "", free: "" }],
    [range, { min_price: "", max_price: "" }],
  ].filter(([label]) => label);
}

function filterPanel(state, expanded) {
  const choice = (name, value, label, current) => `<label>
    <input type="radio" form="market-search" name="${name}" value="${value}" ${value === current ? "checked" : ""}>
    <span>${label}</span></label>`;
  const price = (name, label) => `<input form="market-search" name="${name}" inputmode="decimal"
    aria-label="${label}（元）" placeholder="${label}" maxlength="11" value="${esc(state[name])}"
    pattern="[0-9]{1,8}([.][0-9]{1,2})?" title="请输入非负金额，整数最多 8 位，小数最多 2 位">`;
  const deal = state.free ? "free" : state.negotiable ? "negotiable" : "";
  return `<div class="advanced-filters" id="catalog-tools" ${expanded ? "" : "hidden"}>
    <fieldset><legend>商品成色</legend><div class="choices">
      ${["", ...conditions].map(c => choice("item_condition", c, c || "不限", state.item_condition)).join("")}
    </div></fieldset>
    <fieldset><legend>交易偏好</legend><div class="choices">
      ${[["", "不限"], ["negotiable", "可议价"], ["free", "免费赠送"]].map(([v, t]) => choice("deal", v, t, deal)).join("")}
    </div></fieldset>
    <fieldset class="amount-box"><legend>价格区间（元）</legend><div class="amounts">
      ${price("min_price", "最低价")}<span>–</span>${price("max_price", "最高价")}
      <div class="bounds"><button type="button" data-max="20">20 以内</button>
      <button type="button" data-max="50">50 以内</button><button type="button" data-max="">不限价格</button></div>
    </div></fieldset>
    <div class="advanced-actions"><button type="button" class="clear-advanced">重置筛选</button>
      <button form="market-search" type="submit" class="btn">应用筛选</button></div>
  </div>`;
}

export function filterBar(state, user, invalidPrice) {
  const active = appliedFilters(state);
  const canSave = !invalidPrice && Object.keys(searchFilters(state)).some(key => key !== "sort");
  const option = (value, text, current) =>
    `<option value="${value}"${current === value ? " selected" : ""}>${text}</option>`;
  const remove = active.map(([label, clear]) => `<a class="remove-filter" href="${reset(state, clear)}"
    aria-label="取消筛选 ${esc(label)}">${esc(label)} ×</a>`).join("");
  return `<section class="discovery" aria-label="商品筛选">
    <div class="tool-row">
      <label class="select-tool">${icon("pin")}<select name="campus" aria-label="交易校区" form="market-search">
        <option value="">全部校区</option>
        ${[...campuses.keys()].map(name => option(name, name, state.campus)).join("")}
      </select></label>
      <label class="select-tool"><select name="sort" aria-label="商品排序" form="market-search">
        ${option("latest", "最新发布", state.sort)}
        ${option("price_asc", "价格升序", state.sort)}
        ${option("price_desc", "价格降序", state.sort)}
      </select></label>
      <button type="button" class="filter-toggle" aria-controls="catalog-tools" aria-expanded="${invalidPrice}">
        ${sliders}筛选${active.length ? `<b>${active.length}</b>` : ""}
      </button>
      <div class="quick-deals">
        ${[["negotiable","可议价"],["free","免费赠送"]].map(([v,t]) =>
          `<button type="button" data-deal="${v}" aria-pressed="${!!state[v]}">${t}</button>`).join("")}
      </div>
      <button type="button" class="saved-open" aria-haspopup="dialog" aria-label="已存搜索" title="已存搜索">${stack}<span>已存搜索</span><b hidden></b></button>
    </div>
    ${filterPanel(state, invalidPrice)}
    ${canSave || remove || state.sort ? `<div class="search-options">
      ${remove}<a class="reset-filters" href="${reset({source:"index"}, {})}" aria-label="清空关键词、分类与筛选条件">清空全部</a>
      ${canSave ? `<button type="button" class="save-search" title="仅保存在当前浏览器">${bookmark}<span>保存搜索</span></button>` : ""}
    </div>` : ""}
    <dialog class="saved-dialog" aria-labelledby="saved-title">
      <div><h2 id="saved-title">已存搜索</h2><button type="button" aria-label="关闭已存搜索" class="saved-close" autofocus>×</button></div>
      <p>${user ? "仅在本浏览器的当前账号下可见" : "保存在本浏览器，使用此设备的访客均可见"}，最多 8 条。</p>
      <div class="saved-list"></div><output role="status"></output>
    </dialog></section>`;
}

export function emptySearch(state) {
  const hasRestrictions = state.category_id || state.campus || appliedFilters(state).length;
  const relax = state.q && hasRestrictions;
  return `<section class="panel empty no-matches">
    ${icon("search")}<h3>暂时没有匹配的在售商品</h3>
    <p>${relax ? "试试保留关键词，去掉其他限制。" : "可以换个关键词，或回到集市看看其他商品。"}</p>
    <a class="btn" href="${reset({source:"index"}, relax ? {q:state.q} : {})}">${relax ? "仅按关键词搜索" : "浏览全部商品"}</a>
  </section>`;
}

function bindSaved(app, state, groups, user, toast) {
  const save = app.querySelector(".save-search");
  const open = app.querySelector(".saved-open");
  const dialog = app.querySelector(".saved-dialog");
  const list = dialog.querySelector(".saved-list");
  const status = dialog.querySelector("output");
  function paint(entries) {
    const active = isSaved(entries, state);
    const counter = open.querySelector("b");
    counter.textContent = entries.length;
    counter.hidden = !entries.length;
    if (save) {
      save.setAttribute("aria-pressed", String(active));
      save.querySelector("span").textContent = active ? "已保存" : "保存搜索";
      save.title = active ? "取消保存这组搜索条件" : "仅保存在当前浏览器";
    }
    if (!dialog.open) return;
    list.innerHTML = entries.length ? entries.map(entry => {
      const label = esc(savedLabel(entry, groups));
      return `<div class="saved-entry"><a href="${esc(listUrl(entry))}">${icon("search")}${label}</a>
        <button type="button" aria-label="删除搜索 ${label}">删除</button></div>`;
    }).join("") : "<p>还没有保存搜索。输入关键词或选好筛选条件后，点击「保存搜索」即可在这里找回。</p>";
    list.querySelectorAll("button").forEach((button, index) => {
      button.onclick = () => {
        try {
          const remaining = removeSaved(user, entries[index]);
          paint(remaining);
          status.textContent = "已删除这条搜索。";
          (list.querySelectorAll("button")[Math.min(index, remaining.length - 1)] || dialog.querySelector(".saved-close")).focus();
        } catch (error) { status.textContent = error.message; }
      };
    });
  }
  function refresh() {
    status.textContent = "";
    try {
      paint(readSaved(user, { strict: dialog.open }));
    } catch (error) {
      list.replaceChildren();
      status.textContent = error.message;
    }
  }
  refresh();
  if (save) save.onclick = () => {
    const field = app.querySelector("#market-search").elements.q;
    if (field.value.trim() !== state.q) {
      toast("关键词已改变，请先搜索，再保存或取消保存。");
      field.focus();
      return;
    }
    try {
      const entries = toggleSaved(user, state);
      paint(entries);
      toast(isSaved(entries, state) ? user ? "已保存到当前浏览器" : "已保存到当前浏览器，其他访客也可查看" : "已取消保存");
    } catch (error) { toast(error.message); }
  };
  open.onclick = () => {
    dialog.showModal();
    refresh();
  };
  dialog.querySelector(".saved-close").onclick = () => dialog.close();
  window.addEventListener("storage", refresh);
}

export function bindFilters(app, state, groups, user, toast) {
  const form = app.querySelector("#market-search");
  const readState = category => submittedState(state, Object.fromEntries(new FormData(form)), category);
  function submit(event, category) {
    event.preventDefault();
    if (!form.reportValidity()) return;
    location.assign(listUrl(readState(category)));
  }
  form.onsubmit = event => submit(event);
  app.querySelector(".filters").onclick = event => {
    const link = event.target.closest("a");
    if (!link || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    submit(event, link.dataset.category);
  };

  const toggle = app.querySelector(".filter-toggle");
  if (!toggle) return; // 静态模拟只支持关键词和分类。
  const panel = app.querySelector("#catalog-tools");
  const { min_price: low, max_price: high, deal, campus, sort, item_condition: condition } = form.elements;
  function expand(visible) {
    panel.hidden = !visible;
    toggle.setAttribute("aria-expanded", String(visible));
  }
  function choose(options, value) {
    Array.from(options).find(option => option.value === value).checked = true;
  }
  // 收起时丢弃尚未应用的筛选，保留搜索框中输入的文字。
  function cancelChanges() {
    campus.value = state.campus;
    sort.value = state.sort || "latest";
    low.value = state.min_price;
    high.value = state.max_price;
    choose(condition, state.item_condition);
    choose(deal, state.free ? "free" : state.negotiable ? "negotiable" : "");
    checkBounds();
    expand(false);
  }
  toggle.onclick = () => panel.hidden ? expand(true) : cancelChanges();
  panel.addEventListener("keydown", event => {
    if (event.key === "Escape") { cancelChanges(); toggle.focus(); }
  });
  panel.addEventListener("invalid", () => expand(true), true);
  function checkBounds() {
    const free = deal.value === "free";
    panel.querySelector(".amount-box").disabled = free;
    const reversed = !free && reversedPrices({ min_price: low.value, max_price: high.value });
    high.setCustomValidity(reversed ? "最高价不能低于最低价" : "");
    panel.querySelectorAll("[data-max]").forEach(button =>
      button.setAttribute("aria-pressed", String(!free && !low.value && high.value === button.dataset.max)));
  }
  checkBounds();
  panel.addEventListener("input", checkBounds);
  for (const button of panel.querySelectorAll("[data-max]")) {
    button.onclick = () => {
      low.value = "";
      high.value = button.dataset.max;
      checkBounds();
    };
  }
  panel.querySelector(".clear-advanced").onclick = () => {
    low.value = high.value = campus.value = "";
    choose(condition, "");
    choose(deal, "");
    sort.value = "latest";
    checkBounds();
  };
  for (const btn of app.querySelectorAll("[data-deal]")) {
    btn.onclick = () => {
      choose(deal, deal.value === btn.dataset.deal ? "" : btn.dataset.deal);
      checkBounds();
      form.requestSubmit();
    };
  }
  for (const field of [campus, sort]) field.onchange = () => {
    if (panel.hidden) form.requestSubmit();
  };
  bindSaved(app, state, groups, user, toast);
  bindSuggestions(form, readState);
}
