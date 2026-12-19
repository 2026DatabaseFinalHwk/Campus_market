import { getMe, getOrders } from "./trade-api.js";
import {
  initMockToolbar,
  renderTradeNav,
  tradeUrl,
  verifyUrl,
} from "./trade-shell.js";
import {
  formatAmount,
  formatDateTime,
  orderStatusLabel,
  parsePositiveInteger,
  paymentStatusLabel,
} from "./trade-utils.js";

const pageSize = 10;
const initialParams = new URLSearchParams(globalThis.location.search);

const dom = {
  loading: document.getElementById("orders-loading"),
  fatal: document.getElementById("orders-fatal"),
  fatalTitle: document.getElementById("orders-fatal-title"),
  fatalMessage: document.getElementById("orders-fatal-message"),
  fatalPrimary: document.getElementById("orders-fatal-primary"),
  fatalSecondary: document.getElementById("orders-fatal-secondary"),
  fatalRetry: document.getElementById("orders-fatal-retry"),
  view: document.getElementById("orders-view"),
  tabBuyer: document.getElementById("tab-buyer"),
  tabSeller: document.getElementById("tab-seller"),
  ordersPanel: document.getElementById("orders-panel"),
  total: document.getElementById("orders-total"),
  refresh: document.getElementById("refresh-orders"),
  list: document.getElementById("orders-list"),
  pagination: document.getElementById("orders-pagination"),
  prev: document.getElementById("orders-prev"),
  next: document.getElementById("orders-next"),
  pageInfo: document.getElementById("orders-page-info"),
};

const state = {
  me: null,
  side: initialParams.get("side") === "seller" ? "seller" : "buyer",
  page: parsePositiveInteger(initialParams.get("page")) ?? 1,
  requestId: 0,
};

function createElement(tagName, className, text) {
  const element = document.createElement(tagName);
  if (className) {
    element.className = className;
  }
  if (text !== undefined) {
    element.textContent = text;
  }
  return element;
}

function setView(view) {
  dom.loading.hidden = view !== "loading";
  dom.fatal.hidden = view !== "fatal";
  dom.view.hidden = view !== "view";
}

function showFatal({
  title,
  message,
  primaryHref = "/",
  primaryLabel = "返回集市",
  secondary = null,
  retry = false,
}) {
  dom.fatalTitle.textContent = title;
  dom.fatalMessage.textContent = message;
  dom.fatalPrimary.href = primaryHref;
  dom.fatalPrimary.textContent = primaryLabel;

  if (secondary) {
    dom.fatalSecondary.href = secondary.href;
    dom.fatalSecondary.textContent = secondary.label;
    dom.fatalSecondary.hidden = false;
  } else {
    dom.fatalSecondary.hidden = true;
  }

  dom.fatalRetry.hidden = !retry;
  setView("fatal");
}

function isVerificationRequired(error) {
  return (
    error?.status === 403 &&
    error?.code === "STUDENT_VERIFICATION_REQUIRED"
  );
}

function showPageError(error) {
  if (error?.status === 401) {
    showFatal({
      title: "请先登录",
      message: "登录后才能查看自己的订单。",
      primaryHref: "/",
      primaryLabel: "返回登录入口",
    });
    return;
  }

  if (isVerificationRequired(error)) {
    showFatal({
      title: "需要完成校园认证",
      message: error.message || "完成校园邮箱认证后才能查看和管理订单。",
      primaryHref: verifyUrl(),
      primaryLabel: "去完成认证",
      secondary: { href: "/", label: "先返回集市" },
    });
    return;
  }

  if (error?.status === 403) {
    showFatal({
      title: "无法查看订单",
      message: error.message || "没有权限查看这些订单。",
      primaryHref: "/",
      primaryLabel: "返回集市",
    });
    return;
  }

  if (error?.status === 0) {
    showFatal({
      title: "无法读取订单",
      message: "请检查网络或本地预览服务后重试。",
      retry: true,
    });
    return;
  }

  showFatal({
    title: "订单加载失败",
    message: "暂时无法读取订单，请稍后重试。",
    retry: true,
  });
}

function updateUrl() {
  const url = new URL(globalThis.location.href);
  if (state.side === "seller") {
    url.searchParams.set("side", "seller");
  } else {
    url.searchParams.delete("side");
  }
  if (state.page > 1) {
    url.searchParams.set("page", String(state.page));
  } else {
    url.searchParams.delete("page");
  }
  globalThis.history.replaceState(
    null,
    "",
    `${url.pathname}${url.search}${url.hash}`,
  );
}

function renderTabs() {
  for (const button of [dom.tabBuyer, dom.tabSeller]) {
    const selected = button.dataset.side === state.side;
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
  }
  dom.ordersPanel.setAttribute("aria-labelledby", `tab-${state.side}`);
}

function sideLabel() {
  return state.side === "buyer" ? "买入" : "卖出";
}

function emptyState() {
  const wrapper = createElement("div", "empty-state");
  const mark = createElement("div", "empty-state__mark", state.side === "buyer" ? "买" : "卖");
  mark.setAttribute("aria-hidden", "true");
  const title = createElement(
    "h2",
    "",
    state.side === "buyer" ? "还没有买到的订单" : "还没有卖出的订单",
  );
  const message = createElement(
    "p",
    "",
    state.side === "buyer"
      ? "从集市挑一件商品并完成结算后，订单会出现在这里。"
      : "发布闲置后，有买家下单时订单会出现在这里。",
  );
  const link = createElement("a", "button button--ghost", "返回集市");
  link.href = "/";
  wrapper.append(mark, title, message, link);
  return wrapper;
}

function orderActionLink(order) {
  const href = tradeUrl("/trade/order.html", {
    order_id: order.order_id,
    side: state.side,
  });

  if (order.status === "pending") {
    const link = createElement("a", "button button--primary button--sm", "处理订单");
    link.href = href;
    return link;
  }

  if (
    order.status === "completed" &&
    state.side === "buyer" &&
    order.reviewed !== true
  ) {
    const link = createElement("a", "button button--primary button--sm", "去评价");
    link.href = href;
    return link;
  }

  const link = createElement("a", "button button--ghost button--sm", "查看详情");
  link.href = href;
  return link;
}

function createOrderCard(order) {
  const card = createElement("article", "order-card");
  const titleId = `order-title-${order.order_id}`;
  card.setAttribute("aria-labelledby", titleId);

  const header = createElement("header", "order-card__head");
  const identity = createElement("div", "order-card__identity");
  const number = createElement("span", "order-number", `订单 #${order.order_id}`);
  const date = createElement(
    "span",
    "order-date",
    order.created_at ? `下单 ${formatDateTime(order.created_at)}` : "下单时间未知",
  );
  identity.append(number, date);

  const status = createElement(
    "span",
    `status-pill status-pill--${order.status}`,
    orderStatusLabel(order.status),
  );
  header.append(identity, status);

  const body = createElement("div", "order-card__body");
  const main = createElement("div", "order-card__main");
  const title = createElement("h2", "order-card__title", order.product_title || "订单商品");
  title.id = titleId;

  const titleRow = createElement("div", "order-card__title-row");
  titleRow.append(title);
  if (order.product_tag_snapshot) {
    titleRow.append(
      createElement("span", "tag", order.product_tag_snapshot),
    );
  }

  const metaParts = [];
  if (order.product_id) {
    metaParts.push(`商品 #${order.product_id}`);
  }
  metaParts.push(`支付状态：${paymentStatusLabel(order.payment_status)}`);
  const counterpartName =
    state.side === "buyer" ? order.seller_nickname : order.buyer_nickname;
  const counterpartId =
    state.side === "buyer" ? order.seller_id : order.buyer_id;
  if (counterpartName || counterpartId) {
    metaParts.push(
      `${state.side === "buyer" ? "卖家" : "买家"} ${
        counterpartName || `#${counterpartId}`
      }`,
    );
  }

  const meta = createElement("p", "order-card__meta", metaParts.join(" · "));
  main.append(titleRow, meta);

  const amount = createElement("div", "order-card__amount");
  amount.append(
    createElement("span", "order-card__amount-label", "成交价"),
    createElement(
      "strong",
      "order-card__amount-value",
      formatAmount(order.deal_price),
    ),
  );

  body.append(main, amount);

  const footer = createElement("footer", "order-card__footer");
  const roleChip = createElement(
    "span",
    "order-role-chip",
    state.side === "buyer" ? "我是买家" : "我是卖家",
  );
  if (order.reviewed === true) {
    roleChip.append(createElement("span", "order-role-chip__note", "已评价"));
  }

  const actions = createElement("div", "order-card__actions");
  actions.append(orderActionLink(order));

  footer.append(roleChip, actions);
  card.append(header, body, footer);
  return card;
}

function renderOrders(data) {
  dom.list.replaceChildren();
  const items = Array.isArray(data.items) ? data.items : [];

  dom.total.textContent = `共 ${data.total} 笔${sideLabel()}订单`;

  if (items.length === 0) {
    dom.list.append(emptyState());
  } else {
    for (const order of items) {
      dom.list.append(createOrderCard(order));
    }
  }

  const totalPages = Math.max(1, Math.ceil(data.total / data.page_size));
  dom.pagination.hidden = totalPages <= 1;
  dom.prev.disabled = data.page <= 1;
  dom.next.disabled = data.page >= totalPages;
  dom.pageInfo.textContent = `第 ${data.page} / ${totalPages} 页`;
  dom.ordersPanel.setAttribute("aria-busy", "false");
}

async function loadOrders() {
  const requestId = ++state.requestId;
  dom.ordersPanel.setAttribute("aria-busy", "true");
  setView("loading");

  try {
    const data = await getOrders({
      side: state.side,
      page: state.page,
      page_size: pageSize,
    });
    if (requestId !== state.requestId) {
      return;
    }

    const totalPages = Math.max(
      1,
      Math.ceil((data.total ?? 0) / (data.page_size || pageSize)),
    );
    if (data.total > 0 && state.page > totalPages) {
      state.page = totalPages;
      updateUrl();
      await loadOrders();
      return;
    }
    if (data.total === 0 && state.page > 1) {
      state.page = 1;
      updateUrl();
      data.page = 1;
    }

    state.page = data.page ?? state.page;
    renderOrders(data);
    setView("view");
  } catch (error) {
    if (requestId !== state.requestId) {
      return;
    }
    showPageError(error);
  }
}

function setSide(side) {
  if (side !== "buyer" && side !== "seller") {
    return;
  }
  if (state.side === side) {
    return;
  }
  state.side = side;
  state.page = 1;
  updateUrl();
  renderTabs();
  loadOrders();
}

function setPage(page) {
  if (!Number.isSafeInteger(page) || page < 1) {
    return;
  }
  state.page = page;
  updateUrl();
  loadOrders();
}

function bindEvents() {
  dom.tabBuyer.addEventListener("click", () => setSide("buyer"));
  dom.tabSeller.addEventListener("click", () => setSide("seller"));

  for (const button of [dom.tabBuyer, dom.tabSeller]) {
    button.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
        return;
      }
      event.preventDefault();
      const nextSide =
        event.key === "Home"
          ? "buyer"
          : event.key === "End"
            ? "seller"
            : state.side === "buyer"
              ? "seller"
              : "buyer";
      setSide(nextSide);
      (nextSide === "buyer" ? dom.tabBuyer : dom.tabSeller).focus();
    });
  }

  dom.refresh.addEventListener("click", () => {
    loadOrders();
  });
  dom.prev.addEventListener("click", () => {
    if (state.page > 1) {
      setPage(state.page - 1);
    }
  });
  dom.next.addEventListener("click", () => {
    if (!dom.next.disabled) {
      setPage(state.page + 1);
    }
  });
  dom.fatalRetry.addEventListener("click", () => {
    globalThis.location.reload();
  });

  globalThis.addEventListener("pageshow", (event) => {
    if (event.persisted && state.me) {
      loadOrders();
    }
  });
}

async function initialize() {
  initMockToolbar();
  bindEvents();
  renderTabs();

  try {
    state.me = await getMe();
    renderTradeNav({ me: state.me, activePage: "orders" });
    await loadOrders();
  } catch (error) {
    showPageError(error);
  }
}

initialize();
