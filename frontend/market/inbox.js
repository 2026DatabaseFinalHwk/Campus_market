import { esc, renderNav } from "../shared/nav.js";
import { canTrade } from "../shared/account.js";
import { api, gate, mock, params, productId, statusLabel, tradeLink } from "./service.js";
import { amountOf } from "./listing.js";

const el = (id) => document.getElementById(id);
const historyBox = document.querySelector(".history");
const address = (id) => `/market/inbox.html?thread_id=${id}`;
const orderAddress = (id) => `/trade/order.html?order_id=${id}&api_mode=live`;
const endpoint = () => `/api/inbox/threads/${thread}`;
let user, thread, room, items = [], filter = "all", busy = false, queued;
const messages = new Map();
const renderedHTML = new WeakMap();
let canLoadMore = false;

function notice(message = "") {
  el("notice").textContent = message;
  el("notice").hidden = !message;
}

function timeLabel(value) {
  const date = new Date(value);
  const sameDay = date.toDateString() === new Date().toDateString();
  return date.toLocaleString("zh-CN", {
    ...(sameDay ? {} : { month: "numeric", day: "numeric" }),
    hour: "2-digit", minute: "2-digit", hour12: false,
  });
}

function destination(item) {
  if (item.order_id) return orderAddress(item.order_id);
  if (item.kind === "inquiry") return address(item.thread_id);
  if (item.event_type === "top_up") return "/trade/wallet.html?api_mode=live";
  if (item.event_type === "report") return "/market/profile.html?api_mode=live#reports";
  return `/market/product.html?api_mode=live&product_id=${item.product_id}`;
}

function unreadNotifications() {
  return items.filter(item => item.kind === "notification" && item.unread_count)
    .map(item => item.notification_id);
}

function showThreads() {
  el("read-notices").hidden = !unreadNotifications().length;
  const visible = items.filter((item) =>
    filter === "all" || (filter === "unread" ? item.unread_count : item.kind === filter)
    || (filter === "order" && item.order_id));
  const html = visible.map((item) => {
    const notification = item.kind === "notification";
    const current = item.kind === "inquiry" && item.thread_id === thread;
    const tag = item.order_id ? "订单 #" + item.order_id : notification ? "系统通知" : "咨询";
    const preview = (item.is_mine ? "我 · " : "") + (item.last_message || "发出第一条消息");
    return `<a href="${esc(destination(item))}" ${current ? 'aria-current="page"' : ""}
        ${notification ? `data-notification="${esc(item.notification_id)}"` : ""}
        ${item.unread_count ? "data-unread" : ""}>
        <div><b>${esc(item.peer_nickname)}</b><time>${esc(timeLabel(item.updated_at))}</time></div>
        <div><small>${esc(tag)}</small><span>${esc(item.title)}</span></div>
        <div><span>${esc(preview)}</span>${item.unread_count ? `<strong>${item.unread_count}</strong>` : ""}</div>
      </a>`;
  }).join("") || `<p>${items.length ? "这个分组暂无消息" : "暂无消息，去商品页联系卖家吧"}</p>`;
  // 自动刷新时保持当前键盘焦点和列表的滚动位置。
  const list = el("conversations");
  if (renderedHTML.get(list) === html) return;
  const focus = list.contains(document.activeElement) ? document.activeElement.href : null;
  list.innerHTML = html;
  renderedHTML.set(list, html);
  if (focus) [...list.querySelectorAll("a")].find((a) => a.href === focus)?.focus({ preventScroll: true });
}

function renderBargain(data) {
  const offer = data.active_offer;
  const checkout = `<a href="${esc(tradeLink("checkout", data.product_id))}" class="btn">去结算</a>`;
  if (data.active_order_id) {
    return `<span>已下单，请移步订单页留言</span>
      <a class="btn" href="${esc(orderAddress(data.active_order_id))}">查看订单</a>`;
  }
  if (!data.can_message) return "商品已不在售或账号不可用，可查看历史消息。";
  if (offer?.status === "accepted") {
    return `<div><b>专属价 ¥${esc(offer.amount)}</b><p>仅本次议价的买家可用，成交前商品仍可售给他人。</p></div>
      ${data.is_buyer ? checkout : ""}`;
  }
  if (offer?.status === "pending") {
    return `<div><b>买家报价 ¥${esc(offer.amount)}</b><p>${data.is_buyer
      ? "等待卖家回复，当前尚未扣款。" : "同意后仅此买家按报价结算，公开标价不变。"}</p></div>
      ${!data.is_buyer ? `<div class="answer">
        <button class="btn light" data-action="reject">拒绝</button>
        <button class="btn" data-action="accept">同意报价</button></div>` :
        '<button class="btn light" data-action="withdraw">撤回报价</button>'}`;
  }
  if (!data.is_buyer) return data.negotiable ? "可议价 · 买家出价后可在这里答复" : "该商品暂不接受议价";
  if (!canTrade(user)) {
    return `<span>完成认证后可购买${data.negotiable ? "或出价" : ""}</span>
      <a href="${esc(gate("verify"))}" class="btn light">去认证</a>`;
  }
  if (!data.negotiable) return "<span>按标价交易</span>" + checkout;
  return `<form id="offer">
    <label>¥ <input aria-label="报价金额" inputmode="decimal" maxlength="11" required placeholder="报价金额" /></label>
    <button type="submit" class="btn light">发出报价</button>
  </form>${checkout}`;
}

function drawMessages({ earlier = false, jump = false } = {}) {
  const oldHeight = historyBox.scrollHeight;
  const atBottom = oldHeight - historyBox.clientHeight - historyBox.scrollTop < 64;
  el("older").hidden = !canLoadMore;
  const labels = { pending: "待回复", accepted: "已同意", rejected: "已拒绝", expired: "已失效", used: "已使用", withdrawn: "已撤回" };
  const rendered = [...messages.values()].sort((a, b) => a.message_id - b.message_id).map((m) =>
    `<div class="bubble${m.is_mine ? " mine" : ""}">
      <time>${m.is_mine ? "我" : esc(room.peer_nickname)} · ${esc(timeLabel(m.created_at))}</time>
      <p>${m.offer_id ? `<b>议价 · ${labels[m.offer_status] || ""}</b>` : ""}${esc(m.content)}</p>
    </div>`).join("") || '<p class="hello">还没有消息。先问问商品的使用情况吧。</p>';
  if (renderedHTML.get(el("messages")) !== rendered) {
    el("messages").innerHTML = rendered;
    renderedHTML.set(el("messages"), rendered);
    if (earlier) historyBox.scrollTop += historyBox.scrollHeight - oldHeight;
    else if (atBottom || jump) historyBox.scrollTop = historyBox.scrollHeight;
  }
}

function showRoom(data, jump) {
  const fresh = !room;
  room = data;
  el("intro").hidden = true;
  el("chat").hidden = false;
  el("compose").hidden = !data.can_message;
  el("peer").innerHTML = `<div><h2>${esc(data.peer_nickname)}</h2>
    <a href="/market/product.html?product_id=${data.product_id}">${esc(data.title)} ›</a></div>
    <div>${esc(statusLabel[data.status])}<br /><b>标价 ¥${esc(data.price)}</b></div>`;
  const area = el("bargain");
  const html = renderBargain(data);
  if (renderedHTML.get(area) !== html) {
    area.innerHTML = html;
    renderedHTML.set(area, html);
  }
  // 已加载的历史消息与最新一页合并。积累超过一页新消息时保留向前翻页的入口。
  if (fresh || (data.items.length && !messages.has(data.items[0].message_id) && data.has_more)) {
    canLoadMore = data.has_more;
    if (!fresh) messages.clear();
  }
  for (const msg of data.items) messages.set(msg.message_id, msg);
  drawMessages({ jump: fresh || jump });
}

async function refresh(jump = false) {
  if (thread) {
    showRoom(await api(endpoint()), jump);
    window.dispatchEvent(new Event("cm:unread"));
  }
  const inbox = await api("/api/inbox");
  items = inbox.items;
  el("summary").textContent = inbox.unread_count ? `${inbox.unread_count} 条未读` : "已全部读完";
  showThreads();
}

async function run(work, automatic = false) {
  if (busy) {
    // 避免自动刷新时吞掉发送操作，手动提交期间忽略重复点击。
    if (busy === "poll" && !automatic && !queued) queued = work;
    return;
  }
  busy = automatic ? "poll" : "action";
  el("refresh").disabled = true;
  if (!automatic) notice();
  try {
    await work();
  } catch (error) {
    if (error.status === 401) location.replace(gate("login"));
    else if (error.code === "STUDENT_VERIFICATION_REQUIRED") location.assign(gate("verify"));
    else {
      notice(error.message || "暂时无法加载，请刷新重试。");
      if (!user || !items.length) el("summary").textContent = "请刷新重试";
    }
  } finally {
    busy = false;
    el("refresh").disabled = false;
    if (queued) {
      const next = queued;
      queued = null;
      await run(next);
    }
  }
}

async function send(path, body, input, sent) {
  await api(path, { method: "POST", body });
  if (input && input.value === sent) input.value = "";
  await refresh(true);
}

async function markNotifications(ids) {
  for (let offset = 0; offset < ids.length; offset += 100) {
    await api("/api/inbox/notifications/read", {
      method: "POST", body: { ids: ids.slice(offset, offset + 100) },
    });
  }
  window.dispatchEvent(new Event("cm:unread"));
}

el("read-notices").onclick = () => {
  const ids = unreadNotifications();
  run(async () => {
    await markNotifications(ids);
    await refresh();
  });
};

el("conversations").onclick = (event) => {
  const link = event.target.closest("a[data-notification][data-unread]");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  run(async () => {
    await markNotifications([Number(link.dataset.notification)]);
    location.assign(link.href);
  });
};

el("older").onclick = () => run(async () => {
  const before_id = Math.min(...messages.keys());
  const older = await api(endpoint(), { query: { before_id } });
  for (const msg of older.items) messages.set(msg.message_id, msg);
  canLoadMore = older.has_more;
  drawMessages({ earlier: true });
});

el("compose").onsubmit = (event) => {
  event.preventDefault();
  const input = el("compose").querySelector("textarea");
  const sent = input.value;
  const content = sent.trim();
  if (!content) return notice("请输入私信内容。");
  run(() => send(endpoint() + "/messages", { content }, input, sent));
};

el("bargain").onsubmit = (event) => {
  event.preventDefault();
  const input = event.target.querySelector("input");
  const sent = input.value;
  const amount = amountOf(sent);
  if (!amount || Number(amount) <= 0 || Number(amount) >= Number(room.price)) {
    return notice("请输入大于零、低于标价的金额，最多保留两位小数。");
  }
  run(() => send(endpoint() + "/offers", { amount }, input, sent));
};

el("bargain").onclick = (event) => {
  const action = event.target.closest("button[data-action]")?.dataset.action;
  if (!action || !room.active_offer) return;
  const path = `/api/inbox/offers/${room.active_offer.offer_id}/${action}`;
  run(() => send(path, {}));
};

el("filters").onclick = (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  filter = button.dataset.kind;
  for (const item of el("filters").children) item.setAttribute("aria-pressed", item === button);
  showThreads();
};

async function start() {
  if (mock) throw Error("消息中心需要 Flask 服务，请从真实接口模式打开。");
  user = await api("/api/me");
  renderNav(el("cm-nav"), { user, login: gate("login"), orders: tradeLink("orders"), mock });
  if (params.has("product_id")) {
    const reply = await api("/api/inbox/threads", {
      method: "POST", body: { product_id: productId(params.get("product_id")) },
    });
    thread = reply.thread_id;
    history.replaceState(null, "", address(thread));
  } else if (params.has("thread_id")) {
    thread = productId(params.get("thread_id"));
  }
  el("inbox").classList.toggle("opened", Boolean(thread));
  await refresh();
}

el("refresh").onclick = () => user ? run(() => refresh()) : location.reload();
run(start);
setInterval(() => {
  if (user && document.visibilityState === "visible") run(() => refresh(), true);
}, 9000);
window.addEventListener("pageshow", (e) => {
  if (e.persisted) location.reload();
});
