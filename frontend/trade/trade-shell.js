import { watchUnread } from "../shared/unread.js";
import { accountStatus } from "../shared/account.js";
import {
  IS_MOCK,
  MOCK_SCENARIO,
  MOCK_SCENARIOS,
  resetMockData,
} from "./trade-api.js";

/** 生成站内交易页地址；保留开发期的 api_mode 与独立预览时的模拟场景。 */
export function tradeUrl(path, params = {}) {
  const url = new URL(path, globalThis.location.origin);
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      url.searchParams.set(key, String(value));
    }
  }
  if (new URLSearchParams(globalThis.location.search).has("api_mode")) {
    url.searchParams.set("api_mode", IS_MOCK ? "mock" : "live");
  }
  if (IS_MOCK) {
    url.searchParams.set("scenario", MOCK_SCENARIO);
  }
  return `${url.pathname}${url.search}${url.hash}`;
}

// 登录或认证成功后重新打开原页面，保留商品、订单、分页参数和当前接口模式。
function accountUrl(page) {
  const target = new URL(globalThis.location.href);
  target.searchParams.set("api_mode", IS_MOCK ? "mock" : "live");
  const url = new URL(`/market/${page}.html`, target.origin);
  url.searchParams.set("return_to", target.pathname + target.search + target.hash);
  return `${url.pathname}${url.search}`;
}

export function loginUrl() {
  return IS_MOCK ? "/" : accountUrl("login");
}

export function verifyUrl() {
  return accountUrl("verify");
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
  return link;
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

  watchUnread(null);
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

  if (!IS_MOCK) {
    appendLink(nav, { href: tradeUrl("/market/profile.html"), label: "个人中心" });
    watchUnread(appendLink(nav, { href: tradeUrl("/market/inbox.html"), label: "消息" }));
    if (me.role === "admin") {
      appendLink(nav, { href: tradeUrl("/trade/admin.html"), label: "管理后台", active: activePage === "admin" });
      appendLink(nav, { href: tradeUrl("/trade/cases.html"), label: "争议与举报", active: activePage === "cases" });
    }
  }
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
    account.textContent = `${nickname} · ${accountStatus(me)}`;
  }
  nav.append(account);

  nav.hidden = false;
}
