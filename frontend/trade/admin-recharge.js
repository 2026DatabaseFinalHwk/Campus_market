import {
  IS_MOCK,
  adminRecharge,
  getMe,
} from "./trade-api.js";
import {
  initMockToolbar,
  loginUrl,
  renderTradeNav,
  tradeUrl,
} from "./trade-shell.js";
import {
  amountToCents,
  formatAmount,
  newRequestKey,
  normalizeAmountInput,
  parsePositiveInteger,
} from "./trade-utils.js";

const dom = {
  loading: document.getElementById("admin-loading"),
  fatal: document.getElementById("admin-fatal"),
  fatalTitle: document.getElementById("admin-fatal-title"),
  fatalMessage: document.getElementById("admin-fatal-message"),
  fatalPrimary: document.getElementById("admin-fatal-primary"),
  fatalSecondary: document.getElementById("admin-fatal-secondary"),
  fatalRetry: document.getElementById("admin-fatal-retry"),
  denied: document.getElementById("admin-denied"),
  deniedWallet: document.getElementById("admin-denied-wallet"),
  view: document.getElementById("admin-view"),
  mockHint: document.getElementById("admin-mock-hint"),
  form: document.getElementById("recharge-form"),
  userId: document.getElementById("recharge-user-id"),
  amount: document.getElementById("recharge-amount"),
  remark: document.getElementById("recharge-remark"),
  formMessage: document.getElementById("recharge-form-message"),
  submit: document.getElementById("recharge-submit"),
  result: document.getElementById("recharge-result"),
  resultTx: document.getElementById("recharge-result-tx"),
  resultUser: document.getElementById("recharge-result-user"),
  resultAmount: document.getElementById("recharge-result-amount"),
  resultAvailable: document.getElementById("recharge-result-available"),
  resultFrozen: document.getElementById("recharge-result-frozen"),
};

const state = {
  me: null,
  busy: false,
  requestKey: null,
  requestSignature: null,
};

const PENDING_RECHARGE_PREFIX = "campus_market_pending_recharge_v1";
const pendingMemory = new Map();
const REQUEST_KEY_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/;

function pendingStorageKey(adminId) {
  return `${PENDING_RECHARGE_PREFIX}:${IS_MOCK ? "mock" : "live"}:${adminId}`;
}

function clearPendingRequest(adminId) {
  const key = pendingStorageKey(adminId);
  pendingMemory.delete(key);
  try {
    globalThis.sessionStorage?.removeItem(key);
  } catch {
    // sessionStorage 不可用时至少清掉当前页的内存副本。
  }
}

function savePendingRequest(adminId, request) {
  const key = pendingStorageKey(adminId);
  const value = JSON.stringify({
    request_key: request.requestKey,
    user_id: request.userId,
    amount: request.amount,
    remark: request.remark,
  });
  pendingMemory.set(key, value);
  try {
    globalThis.sessionStorage?.setItem(key, value);
  } catch {
    // 存储被禁用时仍保留当前页的内存副本，页面刷新后无法恢复。
  }
}

function readPendingRequest(adminId) {
  const key = pendingStorageKey(adminId);
  let raw = pendingMemory.get(key) ?? null;
  try {
    const stored = globalThis.sessionStorage?.getItem(key);
    if (stored !== null && stored !== undefined) {
      raw = stored;
    }
  } catch {
    // 使用内存副本。
  }

  if (!raw) {
    return null;
  }

  try {
    const parsed = JSON.parse(raw);
    const userId = parsePositiveInteger(String(parsed?.user_id ?? ""));
    const amount = normalizeAmountInput(parsed?.amount);
    const amountCents = amount === null ? null : amountToCents(amount);
    const remark = typeof parsed?.remark === "string" ? parsed.remark : null;
    const requestKey = parsed?.request_key;
    if (
      !userId ||
      amount === null ||
      amountCents === null ||
      amountCents <= 0 ||
      amountCents > 999999999999 ||
      remark === null ||
      remark.length > 255 ||
      typeof requestKey !== "string" ||
      !REQUEST_KEY_PATTERN.test(requestKey)
    ) {
      throw Error("invalid pending recharge");
    }
    return {
      requestKey,
      signature: JSON.stringify([userId, amount, remark]),
      userId,
      amount,
      remark,
    };
  } catch {
    clearPendingRequest(adminId);
    return null;
  }
}

function isPendingOutcomeUnknown(error) {
  return (
    error?.status === undefined ||
    error?.status === null ||
    error?.status === 0 ||
    error?.status >= 500
  );
}

function setView(view) {
  dom.loading.hidden = view !== "loading";
  dom.fatal.hidden = view !== "fatal";
  dom.denied.hidden = view !== "denied";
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

function showDenied() {
  setView("denied");
}

function showFormMessage(message, tone = "danger") {
  dom.formMessage.textContent = message;
  dom.formMessage.hidden = !message;
  dom.formMessage.classList.toggle("form-message--warning", tone === "warning");
  dom.formMessage.classList.toggle("form-message--success", tone === "success");
}

function hideResult() {
  dom.result.hidden = true;
}

function showResult(result, amount) {
  dom.resultTx.textContent =
    result?.transaction_id !== undefined
      ? `#${result.transaction_id}`
      : "—";
  dom.resultUser.textContent =
    result?.user_id !== undefined ? `#${result.user_id}` : "—";
  dom.resultAmount.textContent = formatAmount(amount);
  dom.resultAvailable.textContent =
    result?.available_balance !== undefined
      ? formatAmount(result.available_balance)
      : "—";
  dom.resultFrozen.textContent =
    result?.frozen_balance !== undefined
      ? formatAmount(result.frozen_balance)
      : "—";
  dom.result.hidden = false;
}

function showPageError(error) {
  if (error?.status === 401) {
    state.me = null;
    renderTradeNav({ me: null, activePage: "admin-recharge" });
    showFatal({
      title: "请先登录",
      message: "登录后才能确认管理员身份并使用充值功能。",
      primaryHref: loginUrl(),
      primaryLabel: "去登录",
    });
    return;
  }

  if (error?.status === 0) {
    showFatal({
      title: "无法读取账号信息",
      message: "请检查网络或本地预览服务后重试。",
      retry: true,
    });
    return;
  }

  showFatal({
    title: "充值页面加载失败",
    message: "暂时无法确认当前账号权限，请稍后重试。",
    retry: true,
  });
}

function resetRequestIdentity({ clearStored = true } = {}) {
  if (clearStored && state.me) {
    clearPendingRequest(state.me.user_id);
  }
  state.requestKey = null;
  state.requestSignature = null;
}

function restorePendingRequest() {
  if (!state.me) {
    return;
  }
  const pending = readPendingRequest(state.me.user_id);
  if (!pending) {
    return;
  }
  dom.userId.value = String(pending.userId);
  dom.amount.value = pending.amount;
  dom.remark.value = pending.remark;
  state.requestKey = pending.requestKey;
  state.requestSignature = pending.signature;
  showFormMessage(
    "已恢复上次未确认的充值请求。请核对收款人、金额和备注；再次提交会沿用原请求编号，不会重复到账。",
    "warning",
  );
}

function validateForm() {
  const userId = parsePositiveInteger(dom.userId.value.trim());
  if (!userId) {
    return { error: "收款用户编号必须是正整数。", field: dom.userId };
  }
  if (!IS_MOCK && userId === Number(state.me.user_id)) {
    return { error: "管理员不能给自己充值，请填写其他用户的编号。", field: dom.userId };
  }

  const amount = normalizeAmountInput(dom.amount.value);
  const amountCents = amount === null ? null : amountToCents(amount);
  if (amount === null || amountCents === null || amountCents <= 0) {
    return {
      error: "充值金额必须大于 0，且最多两位小数。",
      field: dom.amount,
    };
  }
  if (amountCents > 999999999999) {
    return { error: "充值金额超过系统允许的上限。", field: dom.amount };
  }

  const remark = dom.remark.value.trim();
  if (remark.length > 255) {
    return { error: "充值备注不能超过 255 个字符。", field: dom.remark };
  }

  return { userId, amount, remark };
}

async function handleSubmit(event) {
  event.preventDefault();
  if (state.busy) {
    return;
  }

  const validated = validateForm();
  if (validated.error) {
    showFormMessage(validated.error);
    validated.field.focus();
    return;
  }

  const signature = JSON.stringify([
    validated.userId,
    validated.amount,
    validated.remark,
  ]);
  if (!state.requestKey || state.requestSignature !== signature) {
    state.requestKey = newRequestKey();
    state.requestSignature = signature;
  }

  // 在发请求前保存，页面刷新或请求中断后可以恢复同一请求编号。
  savePendingRequest(state.me.user_id, {
    requestKey: state.requestKey,
    userId: validated.userId,
    amount: validated.amount,
    remark: validated.remark,
  });

  showFormMessage("");
  hideResult();
  state.busy = true;
  dom.submit.disabled = true;
  dom.submit.textContent = "正在发放…";
  dom.form.setAttribute("aria-busy", "true");

  try {
    const result = await adminRecharge({
      user_id: validated.userId,
      amount: validated.amount,
      request_key: state.requestKey,
      remark: validated.remark,
    });

    resetRequestIdentity();
    showResult(result, validated.amount);
    dom.amount.value = "";
    dom.remark.value = "";
    globalThis.requestAnimationFrame(() => {
      dom.result.scrollIntoView({ block: "nearest" });
    });
  } catch (error) {
    const outcomeUnknown = isPendingOutcomeUnknown(error);
    if (!outcomeUnknown) {
      // 明确的业务拒绝或鉴权失败没有产生充值，下一笔操作使用新的请求标识。
      resetRequestIdentity();
    }
    if (error?.status === 401) {
      showPageError(error);
      return;
    }
    if (outcomeUnknown) {
      showFormMessage(
        `${error?.message || "充值失败，请稍后重试。"} 充值结果尚未确认；刷新或稍后重试会沿用同一请求编号。`,
        "warning",
      );
    } else {
      showFormMessage(error?.message || "充值失败，请稍后重试。");
    }
  } finally {
    state.busy = false;
    dom.submit.disabled = false;
    dom.submit.textContent = "发放模拟余额";
    dom.form.removeAttribute("aria-busy");
  }
}

function bindEvents() {
  dom.form.addEventListener("submit", handleSubmit);
  dom.fatalRetry.addEventListener("click", () => {
    globalThis.location.reload();
  });

  for (const field of [dom.userId, dom.amount, dom.remark]) {
    field.addEventListener("input", () => {
      showFormMessage("");
      hideResult();
    });
  }
}

async function initialize() {
  initMockToolbar();
  bindEvents();
  dom.deniedWallet.href = tradeUrl("/trade/wallet.html");

  try {
    const me = await getMe();
    state.me = me;
    renderTradeNav({ me: state.me, activePage: "admin-recharge" });

    if (state.me.role !== "admin") {
      showDenied();
      return;
    }

    if (IS_MOCK) {
      dom.mockHint.hidden = false;
    }
    setView("view");
    restorePendingRequest();
    dom.userId.focus();
  } catch (error) {
    showPageError(error);
  }
}

initialize();
