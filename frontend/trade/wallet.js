import { canTrade, withoutTradeAccess } from "../shared/account.js";
import {
  getMe,
  getWallet,
  getWalletTransactions,
} from "./trade-api.js";
import {
  initMockToolbar,
  loginUrl,
  renderTradeNav,
  tradeUrl,
  verifyUrl,
} from "./trade-shell.js";
import {
  amountToCents,
  formatAmount,
  formatDateTime,
  formatSignedAmount,
  parsePositiveInteger,
  transactionKindLabel,
} from "./trade-utils.js";

const pageSize = 10;
const initialParams = new URLSearchParams(globalThis.location.search);

const dom = {
  loading: document.getElementById("wallet-loading"),
  fatal: document.getElementById("wallet-fatal"),
  fatalTitle: document.getElementById("wallet-fatal-title"),
  fatalMessage: document.getElementById("wallet-fatal-message"),
  fatalPrimary: document.getElementById("wallet-fatal-primary"),
  fatalSecondary: document.getElementById("wallet-fatal-secondary"),
  fatalRetry: document.getElementById("wallet-fatal-retry"),
  gate: document.getElementById("wallet-gate"),
  verifyLink: document.getElementById("wallet-verify-link"),
  view: document.getElementById("wallet-view"),
  refresh: document.getElementById("refresh-wallet"),
  available: document.getElementById("wallet-available"),
  frozen: document.getElementById("wallet-frozen"),
  ledgerSummary: document.getElementById("wallet-ledger-summary"),
  transactionsError: document.getElementById("wallet-transactions-error"),
  transactionsErrorTitle: document.getElementById("wallet-tx-error-title"),
  transactionsErrorMessage: document.getElementById("wallet-tx-error-message"),
  transactions: document.getElementById("wallet-transactions"),
  pagination: document.getElementById("wallet-pagination"),
  prev: document.getElementById("wallet-prev"),
  next: document.getElementById("wallet-next"),
  pageInfo: document.getElementById("wallet-page-info"),
};

const state = {
  me: null,
  page: parsePositiveInteger(initialParams.get("page")) ?? 1,
  requestId: 0,
  transactionError: null,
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
  dom.gate.hidden = view !== "gate";
  dom.view.hidden = view !== "view";
}

function showGate() {
  if (state.me?.role === "admin" && (state.me.sysu_sso || state.me.is_test_account === false)) {
    showFatal({
      title: "请切换普通账号",
      message: "管理员账号不参与交易。请使用普通账号查看个人钱包。",
      primaryHref: "/market/profile.html",
      primaryLabel: "前往个人中心",
    });
    return;
  }
  if (state.me?.sysu_sso) {
    dom.gate.querySelector("h2").textContent = "完成在读学生认证后查看钱包";
  }
  dom.verifyLink.href = verifyUrl();
  setView("gate");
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
    state.me = null;
    renderTradeNav({ me: null, activePage: "wallet" });
    showFatal({
      title: "请先登录",
      message: "登录后才能查看钱包和资金流水。",
      primaryHref: loginUrl(),
      primaryLabel: "去登录",
    });
    return;
  }

  if (isVerificationRequired(error)) {
    if (state.me) {
      state.me = withoutTradeAccess(state.me);
      renderTradeNav({ me: state.me, activePage: "wallet" });
    }
    showGate();
    return;
  }

  if (error?.status === 0) {
    showFatal({
      title: "无法读取钱包",
      message: "请检查网络或本地预览服务后重试。",
      retry: true,
    });
    return;
  }

  showFatal({
    title: "钱包加载失败",
    message: "暂时无法读取余额和流水，请稍后重试。",
    retry: true,
  });
}

function updateUrl() {
  const url = new URL(globalThis.location.href);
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

function deltaClass(value) {
  const cents = amountToCents(value);
  if (cents === null || cents === 0) {
    return "zero";
  }
  return cents > 0 ? "in" : "out";
}

function makeDelta(label, value) {
  return createElement(
    "span",
    `ledger-delta ledger-delta--${deltaClass(value)}`,
    `${label} ${formatSignedAmount(value)}`,
  );
}

function createTransactionItem(entry) {
  const item = createElement("article", "ledger-item");

  const top = createElement("div", "ledger-item__top");
  const heading = createElement("div", "ledger-item__heading");
  const kind = createElement(
    "span",
    "ledger-kind",
    transactionKindLabel(entry.kind),
  );
  kind.dataset.kind = entry.kind || "unknown";
  const timestamp = createElement(
    "time",
    "ledger-time",
    formatDateTime(entry.created_at),
  );
  if (entry.created_at) {
    timestamp.dateTime = entry.created_at;
  }
  heading.append(kind, timestamp);

  const deltas = createElement("div", "ledger-deltas");
  deltas.append(
    makeDelta("可用", entry.available_delta),
    makeDelta("冻结", entry.frozen_delta),
  );
  top.append(heading, deltas);

  const bottom = createElement("div", "ledger-item__bottom");
  const after = createElement(
    "span",
    "ledger-after",
    `余额 可用 ${formatAmount(entry.available_after)} · 冻结 ${formatAmount(
      entry.frozen_after,
    )}`,
  );
  bottom.append(after);

  if (entry.order_id !== null && entry.order_id !== undefined) {
    const orderLink = createElement(
      "a",
      "ledger-order-link",
      `查看订单 #${entry.order_id}`,
    );
    orderLink.href = tradeUrl("/trade/order.html", {
      order_id: entry.order_id,
    });
    bottom.append(orderLink);
  }

  item.append(top, bottom);

  if (entry.remark) {
    item.append(createElement("p", "ledger-remark", entry.remark));
  }
  return item;
}

function emptyLedger() {
  const wrapper = createElement("div", "empty-state");
  const mark = createElement("div", "empty-state__mark", "账");
  mark.setAttribute("aria-hidden", "true");
  const title = createElement("h2", "", "还没有资金流水");
  const message = createElement(
    "p",
    "",
    "管理员发放模拟余额或产生订单交易后，流水会出现在这里。",
  );
  wrapper.append(mark, title, message);
  return wrapper;
}

function renderTransactions(data) {
  dom.transactions.replaceChildren();
  dom.transactionsError.hidden = true;
  state.transactionError = null;

  const items = Array.isArray(data.items) ? data.items : [];
  dom.ledgerSummary.textContent = `共 ${data.total} 条流水`;

  if (items.length === 0) {
    dom.transactions.append(emptyLedger());
  } else {
    for (const entry of items) {
      dom.transactions.append(createTransactionItem(entry));
    }
  }

  const totalPages = Math.max(1, Math.ceil(data.total / data.page_size));
  dom.pagination.hidden = totalPages <= 1;
  dom.prev.disabled = data.page <= 1;
  dom.next.disabled = data.page >= totalPages;
  dom.pageInfo.textContent = `第 ${data.page} / ${totalPages} 页`;
}

function renderTransactionError(message) {
  state.transactionError = message;
  dom.transactions.replaceChildren();
  dom.ledgerSummary.textContent = "流水暂时无法读取";
  dom.transactionsErrorTitle.textContent = "流水加载失败";
  dom.transactionsErrorMessage.textContent =
    message || "余额已读取，但资金流水暂时无法获取，请稍后刷新。";
  dom.transactionsError.hidden = false;
  dom.pagination.hidden = true;
}

function renderWallet(wallet) {
  dom.available.textContent = formatAmount(wallet.available_balance);
  dom.frozen.textContent = formatAmount(wallet.frozen_balance);
}

async function loadPage() {
  const requestId = ++state.requestId;
  setView("loading");

  try {
    const me = await getMe();
    if (requestId !== state.requestId) {
      return;
    }

    state.me = me;
    renderTradeNav({ me: state.me, activePage: "wallet" });

    if (!canTrade(state.me)) {
      showGate();
      return;
    }

    const [walletResult, transactionsResult] = await Promise.allSettled([
      getWallet(),
      getWalletTransactions({
        page: state.page,
        page_size: pageSize,
      }),
    ]);
    if (requestId !== state.requestId) {
      return;
    }

    if (walletResult.status === "rejected") {
      if (isVerificationRequired(walletResult.reason)) {
        state.me = withoutTradeAccess(state.me);
        renderTradeNav({ me: state.me, activePage: "wallet" });
      }
      showPageError(walletResult.reason);
      return;
    }

    renderWallet(walletResult.value);

    if (transactionsResult.status === "rejected") {
      const transactionError = transactionsResult.reason;
      if (isVerificationRequired(transactionError)) {
        state.me = withoutTradeAccess(state.me);
        renderTradeNav({ me: state.me, activePage: "wallet" });
        showGate();
        return;
      }
      if (transactionError?.status === 401) {
        showPageError(transactionError);
        return;
      }
      renderTransactionError(transactionError?.message);
      setView("view");
      return;
    }

    const data = transactionsResult.value;
    const totalPages = Math.max(
      1,
      Math.ceil((data.total ?? 0) / (data.page_size || pageSize)),
    );
    if (data.total > 0 && state.page > totalPages) {
      state.page = totalPages;
      updateUrl();
      await loadPage();
      return;
    }
    let adjustedPage = data.page ?? state.page;
    if (data.total === 0 && state.page > 1) {
      adjustedPage = 1;
      state.page = 1;
      updateUrl();
    }

    state.page = adjustedPage;
    renderTransactions({ ...data, page: adjustedPage });
    setView("view");
  } catch (error) {
    if (requestId !== state.requestId) {
      return;
    }
    showPageError(error);
  }
}

function setPage(page) {
  if (!Number.isSafeInteger(page) || page < 1) {
    return;
  }
  state.page = page;
  updateUrl();
  loadPage();
}

function bindEvents() {
  dom.refresh.addEventListener("click", () => {
    loadPage();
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
    if (event.persisted) loadPage();
  });
}

initMockToolbar();
bindEvents();
loadPage();
