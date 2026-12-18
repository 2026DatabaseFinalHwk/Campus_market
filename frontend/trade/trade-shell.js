import {
  IS_MOCK,
  MOCK_SCENARIO,
  MOCK_SCENARIOS,
  resetMockData,
} from "./trade-api.js";

function currentReturnPath() {
  return `${globalThis.location.pathname}${globalThis.location.search}${globalThis.location.hash}`;
}

function requestedApiMode() {
  const value = new URLSearchParams(globalThis.location.search).get(
    "api_mode",
  );
  return value === "mock" || value === "live" ? value : null;
}

/** 生成站内交易页地址；保留开发期的 api_mode 与独立预览时的模拟场景。 */
export function tradeUrl(path, params = {}) {
  const url = new URL(path, globalThis.location.origin);
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      url.searchParams.set(key, String(value));
    }
  }
  const apiMode = requestedApiMode();
  if (apiMode) {
    url.searchParams.set("api_mode", apiMode);
  }
  if (IS_MOCK) {
    url.searchParams.set("scenario", MOCK_SCENARIO);
  }
  return `${url.pathname}${url.search}${url.hash}`;
}

/**
 * 认证页地址。return_to 用于认证成功后回到原页面重新读取价格和余额；
 * 该参数名称待前端 A 在认证页确认后固定。
 */
export function verifyUrl() {
  const url = new URL("/market/verify.html", globalThis.location.origin);
  url.searchParams.set("return_to", currentReturnPath());
  return `${url.pathname}${url.search}`;
}

function createScenarioLink(label, scenarioId) {
  const url = new URL(globalThis.location.href);
  url.searchParams.set("scenario", scenarioId);

  const link = document.createElement("a");
  link.className = "mock-scenario";
  link.href = `${url.pathname}${url.search}${url.hash}`;
  link.textContent = label;
  if (scenarioId === MOCK_SCENARIO) {
    link.setAttribute("aria-current", "true");
  }
  return link;
}

/**
 * 渲染开发预览场景栏。只在 IS_MOCK 时显示；正式页面调用后也只会保持隐藏。
 */
export function initMockToolbar() {
  const toolbar = document.getElementById("mock-toolbar");
  if (!toolbar) {
    return;
  }

  if (!IS_MOCK) {
    toolbar.hidden = true;
    toolbar.replaceChildren();
    return;
  }

  const main = document.createElement("div");
  main.className = "mock-toolbar__main";

  const badge = document.createElement("span");
  badge.className = "mock-badge";
  badge.textContent = "模拟数据";

  const text = document.createElement("span");
  text.className = "mock-toolbar__text";
  text.textContent =
    "当前为独立预览，未连接 Flask；操作状态会保留在本标签页。";

  main.append(badge, text);

  const actions = document.createElement("div");
  actions.className = "mock-toolbar__actions";

  const scenarios = document.createElement("nav");
  scenarios.className = "mock-scenarios";
  scenarios.setAttribute("aria-label", "模拟数据场景");
  for (const scenario of MOCK_SCENARIOS) {
    scenarios.append(createScenarioLink(scenario.label, scenario.id));
  }

  const resetButton = document.createElement("button");
  resetButton.type = "button";
  resetButton.className = "mock-reset";
  resetButton.textContent = "重置模拟数据";
  resetButton.addEventListener("click", () => {
    resetMockData();
    globalThis.location.reload();
  });

  actions.append(scenarios, resetButton);
  toolbar.replaceChildren(main, actions);
  toolbar.hidden = false;
}

function appendLink(nav, { href, label, active }) {
  const link = document.createElement("a");
  link.className = "trade-tab";
  link.href = href;
  link.textContent = label;
  if (active) {
    link.setAttribute("aria-current", "page");
  }
  nav.append(link);
}

/**
 * 渲染交易中心的页内导航。
 * @param {{ me?: object | null, activePage?: string }} options
 */
export function renderTradeNav({ me = null, activePage = "" } = {}) {
  const nav = document.getElementById("trade-nav");
  if (!nav) {
    return;
  }

  if (!me) {
    nav.hidden = true;
    nav.replaceChildren();
    return;
  }

  nav.replaceChildren();

  appendLink(nav, {
    href: tradeUrl("/trade/orders.html"),
    label: "我的订单",
    active: activePage === "orders",
  });
  appendLink(nav, {
    href: tradeUrl("/trade/wallet.html"),
    label: "我的钱包",
    active: activePage === "wallet",
  });

  if (me.role === "admin") {
    appendLink(nav, {
      href: tradeUrl("/trade/admin-recharge.html"),
      label: "管理员充值",
      active: activePage === "admin-recharge",
    });
    appendLink(nav, {
      href: tradeUrl("/trade/admin-statistics.html"),
      label: "交易统计",
      active: activePage === "admin-statistics",
    });
  }

  const account = document.createElement("span");
  account.className = "trade-tabs__account";
  const nickname = me.nickname || me.username || "当前用户";
  if (me.role === "admin") {
    account.textContent = nickname === "管理员" ? "管理员" : `${nickname} · 管理员`;
  } else {
    account.textContent = `${nickname} · ${
      me.is_verified ? "已认证" : "未认证"
    }`;
  }
  nav.append(account);

  nav.hidden = false;
}
