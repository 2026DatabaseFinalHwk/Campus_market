/**
 * 前端 B 的交易请求层。
 *
 * 默认使用 mock-api.js 的本地模拟后端；正式联调时把 DEFAULT_API_MODE
 * 改为 "live"，页面会调用同源 Flask 接口。开发期也可在 URL 上加
 * api_mode=live 或 api_mode=mock 临时覆盖默认模式（例如
 * /trade/orders.html?api_mode=live）。
 *
 * 页面只依赖这里导出的函数，不直接访问 mock 或 HTTP 实现。
 */
import * as mockApi from "./mock-api.js";
import { ApiError } from "./api-error.js";
import { requestJson } from "./trade-http.js";

export { ApiError };

const DEFAULT_API_MODE = "mock";
const requestedApiMode = new URLSearchParams(
  globalThis.location?.search ?? "",
).get("api_mode");
const effectiveApiMode = ["mock", "live"].includes(requestedApiMode)
  ? requestedApiMode
  : DEFAULT_API_MODE;

/** 是否读取本地模拟数据。为 false 时调用真实 Flask 接口。 */
export const IS_MOCK = effectiveApiMode === "mock";

export const MOCK_SCENARIOS = Object.freeze([
  { id: "normal", label: "正常买家" },
  { id: "unverified", label: "未认证" },
  { id: "insufficient", label: "余额不足" },
  { id: "admin", label: "管理员" },
  { id: "guest", label: "未登录" },
]);

const scenarioIds = new Set(MOCK_SCENARIOS.map((scenario) => scenario.id));
const requestedScenario = new URLSearchParams(
  globalThis.location?.search ?? "",
).get("scenario");

/** 当前预览场景；非法值回退到 normal。真实模式下不参与请求。 */
export const MOCK_SCENARIO = scenarioIds.has(requestedScenario)
  ? requestedScenario
  : "normal";

function pathWithId(base, id) {
  return `${base}/${encodeURIComponent(id)}`;
}

export async function getMe() {
  if (IS_MOCK) {
    return mockApi.getMe(MOCK_SCENARIO);
  }
  return requestJson("/api/me");
}

export async function getProduct(productId) {
  if (IS_MOCK) {
    return mockApi.getProduct(MOCK_SCENARIO, productId);
  }
  return requestJson(pathWithId("/api/products", productId));
}

export async function createOrder(payload) {
  if (IS_MOCK) {
    return mockApi.createOrder(MOCK_SCENARIO, payload);
  }
  return requestJson("/api/orders", {
    method: "POST",
    body: payload,
  });
}

export async function getOrders(options = {}) {
  if (IS_MOCK) {
    return mockApi.getOrders(MOCK_SCENARIO, options);
  }
  return requestJson("/api/orders", {
    query: {
      side: options.side,
      page: options.page,
      page_size: options.page_size,
    },
  });
}

export async function getOrder(orderId) {
  if (IS_MOCK) {
    return mockApi.getOrder(MOCK_SCENARIO, orderId);
  }
  return requestJson(pathWithId("/api/orders", orderId));
}

export async function completeOrder(orderId) {
  if (IS_MOCK) {
    return mockApi.completeOrder(MOCK_SCENARIO, orderId);
  }
  return requestJson(`${pathWithId("/api/orders", orderId)}/complete`, {
    method: "POST",
  });
}

export async function cancelOrder(orderId) {
  if (IS_MOCK) {
    return mockApi.cancelOrder(MOCK_SCENARIO, orderId);
  }
  return requestJson(`${pathWithId("/api/orders", orderId)}/cancel`, {
    method: "POST",
  });
}

export async function createReview(payload) {
  if (IS_MOCK) {
    return mockApi.createReview(MOCK_SCENARIO, payload);
  }
  return requestJson("/api/reviews", {
    method: "POST",
    body: payload,
  });
}

export async function getWallet() {
  if (IS_MOCK) {
    return mockApi.getWallet(MOCK_SCENARIO);
  }
  return requestJson("/api/wallet");
}

export async function getWalletTransactions(options = {}) {
  if (IS_MOCK) {
    return mockApi.getWalletTransactions(MOCK_SCENARIO, options);
  }
  return requestJson("/api/wallet/transactions", {
    query: {
      page: options.page,
      page_size: options.page_size,
    },
  });
}

export async function adminRecharge(payload) {
  if (IS_MOCK) {
    return mockApi.adminRecharge(MOCK_SCENARIO, payload);
  }
  return requestJson("/api/admin/recharge", {
    method: "POST",
    body: payload,
  });
}

export async function getAdminStatistics(options = {}) {
  if (IS_MOCK) {
    return mockApi.getAdminStatistics(MOCK_SCENARIO, options);
  }
  return requestJson("/api/admin/statistics", {
    query: {
      start_date: options.start_date,
      end_date: options.end_date,
    },
  });
}

/** 清空本地模拟数据。仅在独立预览时可用，真实模式不执行任何操作。 */
export function resetMockData() {
  if (IS_MOCK) {
    mockApi.resetMockData();
  }
}
