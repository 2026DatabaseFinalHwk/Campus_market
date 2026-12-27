import { esc, icon } from "../shared/nav.js";
import { readCampus } from "./campuses.js";
import { priceLabel } from "./listing.js";
import { detailUrl, listUrl, reversedPrices, searchFilters } from "./search.js";
import { api, imagePath } from "./service.js";

function option(index, className, href, html) {
  const link = document.createElement("a");
  link.id = "suggestion-" + index;
  link.className = className;
  link.href = href;
  link.tabIndex = -1;
  link.setAttribute("role", "option");
  link.setAttribute("aria-selected", "false");
  link.innerHTML = html;
  return link;
}

function itemLink(item, index, state) {
  const { campus } = readCampus(item.description, item.campus);
  const fallback = "/market/assets/empty.svg";
  const src = imagePath(item.image_url || item.image_urls?.[0]) || fallback;
  return option(index, "suggest-item", detailUrl(item.product_id, state), `
    <img src="${esc(src)}" alt="" referrerpolicy="no-referrer" data-fallback="${fallback}">
    <span><b>${esc(item.title)}</b><small>${campus || "校区待确认"}</small></span>
    ${priceLabel(item.price)}`);
}

// 仅预览匹配项，未选择某一项时由原表单处理回车和筛选校验。
export function bindSuggestions(form, readState) {
  const input = form.elements.q;
  const list = document.createElement("div");
  list.id = "market-suggestions";
  list.hidden = true;
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "匹配商品");
  form.append(list);
  input.autocomplete = "off";
  input.setAttribute("aria-controls", list.id);
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-haspopup", "listbox");
  let timer, pending, composing = false, active = -1;

  function close() {
    clearTimeout(timer);
    pending?.abort();
    pending = null;
    active = -1;
    input.removeAttribute("aria-activedescendant");
    list.hidden = true;
    list.replaceChildren();
  }
  function schedule(event) {
    close();
    if (composing || event.isComposing || !input.value.trim()) return;
    timer = setTimeout(async () => {
      const state = readState();
      // 不调用 reportValidity，联想时不抢焦点、不展开筛选面板。
      if (document.activeElement !== input || !state.q || reversedPrices(state)) return;
      if (Array.from(form.elements).some(el => el.willValidate && !el.validity.valid)) return;
      pending = new AbortController();
      const { signal } = pending;
      try {
        const query = { ...searchFilters(state), view: "card", page_size: 4 };
        const { items, total } = await api("/api/products", { query, signal });
        if (signal.aborted || !items.length || state.q !== input.value.trim()) return;
        const links = items.slice(0, 4).map((item, i) => itemLink(item, i, state));
        list.replaceChildren(...links, option(links.length, "suggest-all", listUrl(state),
          `查看全部 ${Number(total)} 件商品 <span>回车搜索 ${icon("arrow")}</span>`));
        list.scrollTop = 0;
        list.hidden = false;
      } catch {
        // 断网、取消或暂时不可用都不影响用户提交完整搜索。
        if (!signal.aborted) close();
      }
    }, 220);
  }
  input.addEventListener("compositionstart", () => { composing = true; close(); });
  input.addEventListener("compositionend", event => { composing = false; schedule(event); });
  input.addEventListener("input", schedule);
  input.addEventListener("keydown", event => {
    if (composing || event.isComposing || event.keyCode === 229) return;
    if (event.key === "Escape") {
      if (!list.hidden) event.preventDefault();
      close();
      return;
    }
    if (list.hidden || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const links = list.children;
    if (event.key === "Enter" && active !== -1) {
      event.preventDefault();
      links[active].click();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      links[active]?.setAttribute("aria-selected", "false");
      if (event.key === "ArrowDown") active = (active + 1) % links.length;
      else active = active <= 0 ? links.length - 1 : active - 1;
      links[active].setAttribute("aria-selected", "true");
      input.setAttribute("aria-activedescendant", links[active].id);
      links[active].scrollIntoView({ block: "nearest" });
    }
  });
  // 点击和触屏轻触链接时保持输入焦点，避免 blur 抢先移除链接。
  list.addEventListener("mousedown", event => event.preventDefault());
  input.addEventListener("blur", close);
  form.addEventListener("submit", close);
}
