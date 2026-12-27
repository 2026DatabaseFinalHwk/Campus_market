import { esc } from "../shared/nav.js";
import { readCampus } from "./campuses.js";
import { amountOf, priceLabel } from "./listing.js";
import { detailUrl } from "./search.js";
import { api, imagePath, productId, statusLabel } from "./service.js";

const key = "campus-market:compare:v1";
const limit = 3;

export function selectedIds(raw) {
  try {
    const values = JSON.parse(raw);
    if (Array.isArray(values))
      return [...new Set(values.filter(id => Number.isSafeInteger(id) && id > 0))].slice(0, limit);
  } catch { /* 忽略旧格式或损坏的记录。 */ }
  return [];
}

// 仅在当前标签页保存主动勾选的编号，商品信息每次打开都从接口读取。
export async function fetchComparison(ids, signal) {
  return Promise.all(ids.map(async id => {
    try {
      const p = await api("/api/products/" + id, { signal });
      if (productId(p.product_id) !== id) throw Error();
      if (p.status !== "on_sale" || p.can_purchase === false) {
        const reason = ["offline", "sold", "reserved"].includes(p.status) ? statusLabel[p.status] : "暂不可交易";
        return { id, reason };
      }
      const price = amountOf(p.price);
      return {
        id, title: p.title, image: imagePath(p.image_url || p.image_urls?.[0]),
        price, cents: price ? Math.round(Number(price) * 100) : null,
        condition: p.item_condition || "未填写",
        campus: readCampus(p.description, p.campus).campus || "待确认",
        bargain: Number(price) > 0 && p.negotiable ? "可议价" : "不议价",
      };
    } catch (error) {
      if (error.status === 404) return { id, reason: "已下架或不存在" };
      if ([401, 403].includes(error.status)) return { id, reason: "暂无查看权限" };
      return { id, reason: "加载失败" };
    }
  }));
}

export function comparisonTable(items, state) {
  const valid = items.filter(p => p.cents != null);
  const lowest = Math.min(...valid.map(p => p.cents));
  const row = (name, render) => `<tr><th scope="row">${name}</th>
    ${items.map(p => `<td>${p.reason ? "—" : render(p)}</td>`).join("")}</tr>`;
  const heading = p => {
    const name = p.reason ? "商品 #" + p.id : p.title;
    const fallback = "/market/assets/empty.svg";
    return `<th scope="col">
      ${p.reason ? `<span class="compare-missing">${name}<br>${p.reason}</span>` :
        `<a href="${esc(detailUrl(p.id, state))}">
          <img alt="" src="${esc(p.image || fallback)}" referrerpolicy="no-referrer" data-fallback="${fallback}">
          ${esc(name)}</a>`}
      <button class="compare-remove" type="button" data-remove="${p.id}" aria-label="移除 ${esc(name)}">移除</button>
    </th>`;
  };
  return `<table aria-label="商品对比明细">
    <thead><tr><th scope="col">商品</th>${items.map(heading).join("")}</tr></thead>
    <tbody>
      ${row("标价", p => priceLabel(p.price))}
      ${valid.length > 1 ? row("价差", p => {
        if (p.cents == null) return "—";
        if (valid.every(x => x.cents === lowest)) return "同价";
        return p.cents === lowest ? "<strong>最低价</strong>" : "+¥" + ((p.cents - lowest) / 100).toFixed(2);
      }) : ""}
      ${row("成色", p => esc(p.condition))}
      ${row("校区", p => esc(p.campus))}
      ${row("议价", p => esc(p.bargain))}
    </tbody></table>`;
}

export function bindCompare(app, state, toast) {
  let ids = [];
  try { ids = selectedIds(sessionStorage.getItem(key)); } catch { /* 本页仍可对比。 */ }
  const picks = [...app.querySelectorAll(".grid .card[data-item]")].map(card => {
    const control = document.createElement("label");
    control.className = "compare-choice";
    control.innerHTML = '<input type="checkbox" class="compare-pick"><span>加入对比</span>';
    const input = control.querySelector("input");
    const id = productId(card.dataset.item);
    input.setAttribute("aria-label", "对比 " + card.querySelector("h3").textContent);
    input.onchange = () => {
      if (input.checked && ids.length >= limit) {
        input.checked = false;
        return toast("最多对比 3 件，请先移除一件。");
      }
      update(input.checked ? [...ids, id] : ids.filter(value => value !== id));
    };
    card.append(control);
    return { id, input };
  });
  app.insertAdjacentHTML("beforeend", `
    <div class="compare-strip" hidden>
      <strong aria-live="polite"></strong>
      <button type="button" class="compare-clear">清空</button>
      <button type="button" class="compare-open btn" aria-haspopup="dialog">查看对比</button>
    </div>
    <dialog class="compare-dialog" aria-labelledby="compare-title">
      <header><h2 id="compare-title">商品对比</h2>
        <button type="button" class="compare-close" aria-label="关闭对比" autofocus>×</button>
      </header>
      <div class="compare-body" aria-live="polite"></div>
      <footer>按在售商品的公开标价比较，成交价以结算页为准。
        <button type="button" class="compare-refresh">刷新</button>
      </footer>
    </dialog>`);
  const strip = app.querySelector(".compare-strip");
  const open = strip.querySelector(".compare-open");
  const dialog = app.querySelector(".compare-dialog");
  const body = dialog.querySelector(".compare-body");
  const close = dialog.querySelector(".compare-close");

  function paint() {
    for (const { input, id } of picks) {
      input.checked = ids.includes(id);
      input.nextElementSibling.textContent = input.checked ? "已选对比" : "加入对比";
    }
    strip.hidden = !ids.length;
    strip.querySelector("strong").textContent = ids.length === 1 ? "再选 1 件即可对比" : `已选 ${ids.length} / ${limit} 件`;
    open.disabled = ids.length < 2;
  }
  function update(next) {
    ids = next;
    paint();
    try {
      if (ids.length) sessionStorage.setItem(key, JSON.stringify(ids));
      else sessionStorage.removeItem(key);
    } catch {
      toast("浏览器未允许存储，对比选择仅本页有效。");
    }
  }

  let current;
  async function refresh() {
    current?.abort();
    current = new AbortController();
    const { signal } = current;
    body.textContent = "正在读取最新商品信息…";
    const items = await fetchComparison(ids, signal);
    if (signal.aborted || !dialog.open) return;
    body.innerHTML = comparisonTable(items, state);
    for (const button of body.querySelectorAll(".compare-remove")) {
      button.onclick = () => {
        update(ids.filter(id => id !== Number(button.dataset.remove)));
        if (ids.length < 2) {
          dialog.close();
          strip.querySelector(".compare-clear").focus({ preventScroll: true });
        } else {
          close.focus({ preventScroll: true });
          refresh();
        }
      };
    }
  }
  strip.querySelector(".compare-clear").onclick = () => {
    const first = picks.find(p => ids.includes(p.id));
    update([]);
    (first?.input || app.querySelector("#results")).focus({ preventScroll: true });
  };
  open.onclick = () => { dialog.showModal(); refresh(); };
  close.onclick = () => dialog.close();
  dialog.onclose = () => {
    if (dialog.open) return;
    current?.abort();
    body.replaceChildren();
  };
  dialog.querySelector(".compare-refresh").onclick = refresh;
  paint();
}
