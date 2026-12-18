/**
 * 前端 B 的交易请求层。
 *
 * 独立开发阶段使用 mock-api.js 中的本地模拟后端，数据保存在当前标签页的
 * sessionStorage。正式联调时把 IS_MOCK 改为 false，再逐个函数接上
 * shared/api.js 的 request()；页面只依赖这里导出的函数。
 */
import * as mockApi from "./mock-api.js";
import { ApiError } from "./api-error.js";

export { ApiError };

export const IS_MOCK = true;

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

/** 当前预览场景；非法值回退到 normal。 */
export const MOCK_SCENARIO = scenarioIds.has(requestedScenario)
  ? requestedScenario
  : "normal";

function notConnected(endpoint) {
  throw new ApiError(
    501,
    "NOT_CONNECTED",
    `尚未接入 ${endpoint}，目前只提供模拟数据`,
  );
}

export async function getMe() {
  if (IS_MOCK) {
    return mockApi.getMe(MOCK_SCENARIO);
  }
  notConnected("GET /api/me");
}

export async function getProduct(productId) {
  if (IS_MOCK) {
    return mockApi.getProduct(MOCK_SCENARIO, productId);
  }
  notConnected(`GET /api/products/${productId}`);
}

export async function createOrder(payload) {
  if (IS_MOCK) {
    return mockApi.createOrder(MOCK_SCENARIO, payload);
  }
  notConnected("POST /api/orders");
}

export async function getOrders(options = {}) {
  if (IS_MOCK) {
    return mockApi.getOrders(MOCK_SCENARIO, options);
  }
  notConnected("GET /api/orders");
}

export async function getOrder(orderId) {
  if (IS_MOCK) {
    return mockApi.getOrder(MOCK_SCENARIO, orderId);
  }
  notConnected(`GET /api/orders/${orderId}`);
}

export async function completeOrder(orderId) {
  if (IS_MOCK) {
    return mockApi.completeOrder(MOCK_SCENARIO, orderId);
  }
  notConnected(`POST /api/orders/${orderId}/complete`);
}

export async function cancelOrder(orderId) {
  if (IS_MOCK) {
    return mockApi.cancelOrder(MOCK_SCENARIO, orderId);
  }
  notConnected(`POST /api/orders/${orderId}/cancel`);
}

export async function createReview(payload) {
  if (IS_MOCK) {
    return mockApi.createReview(MOCK_SCENARIO, payload);
  }
  notConnected("POST /api/reviews");
}

export async function getWallet() {
  if (IS_MOCK) {
    return mockApi.getWallet(MOCK_SCENARIO);
  }
  notConnected("GET /api/wallet");
}

export async function getWalletTransactions(options = {}) {
  if (IS_MOCK) {
    return mockApi.getWalletTransactions(MOCK_SCENARIO, options);
  }
  notConnected("GET /api/wallet/transactions");
}

export async function adminRecharge(payload) {
  if (IS_MOCK) {
    return mockApi.adminRecharge(MOCK_SCENARIO, payload);
  }
  notConnected("POST /api/admin/recharge");
}

export async function getAdminStatistics(options = {}) {
  if (IS_MOCK) {
    return mockApi.getAdminStatistics(MOCK_SCENARIO, options);
  }
  notConnected("GET /api/admin/statistics");
}

/** 清空本地模拟数据。仅在独立预览时可用，生产请求层不实现该入口。 */
export function resetMockData() {
  if (IS_MOCK) {
    mockApi.resetMockData();
  }
}
