/**
 * 前端 B 的交易请求层。
 *
 * 当前独立阶段读取 frontend/mock/trade/ 下的模拟响应，不连接 Flask。
 * 后端 B 的接口就绪后，在这里切换为 shared/api.js 提供的 request()；
 * 页面只依赖导出的函数，不直接读取样例文件。
 */

const MOCK_DATA_ROOT = new URL("../mock/trade/", import.meta.url);

/** 联调时改为 false，并在各函数中接上真实请求。 */
export const IS_MOCK = true;

export const MOCK_SCENARIOS = Object.freeze([
  { id: "normal", label: "正常下单" },
  { id: "unverified", label: "未认证" },
  { id: "insufficient", label: "余额不足" },
]);

const scenarioIds = new Set(MOCK_SCENARIOS.map((scenario) => scenario.id));
const requestedScenario = new URLSearchParams(
  globalThis.location?.search ?? "",
).get("scenario");

/** 当前预览场景；非法值回退到 normal。 */
export const MOCK_SCENARIO = scenarioIds.has(requestedScenario)
  ? requestedScenario
  : "normal";

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message || "请求失败");
    this.name = "ApiError";
    this.status = status;
    this.code = code || "REQUEST_FAILED";
  }
}

function pause(milliseconds = 120) {
  return new Promise((resolve) => {
    setTimeout(resolve, milliseconds);
  });
}

async function readMockJson(fileName) {
  let response;
  try {
    response = await fetch(new URL(fileName, MOCK_DATA_ROOT), {
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      0,
      "NETWORK_ERROR",
      "无法读取模拟数据，请确认已通过本地 HTTP 服务打开页面",
    );
  }

  if (!response.ok) {
    throw new ApiError(
      500,
      "MOCK_DATA_MISSING",
      `模拟数据文件不可用：${fileName}`,
    );
  }

  return response.json();
}

async function rejectWithMockError(fileName, status) {
  const body = await readMockJson(fileName);
  throw new ApiError(status, body.code, body.message);
}

const MOCK_PRODUCT_ID = 101;

const mockState = {
  order: null,
  productStatus: "on_sale",
};

async function mockGetMe() {
  if (MOCK_SCENARIO === "unverified") {
    return readMockJson("me.unverified.json");
  }
  return readMockJson("me.verified.json");
}

async function mockGetProduct(productId) {
  if (productId !== MOCK_PRODUCT_ID) {
    await rejectWithMockError("error.product-not-found.json", 404);
  }
  const product = await readMockJson("product.101.json");
  return { ...product, status: mockState.productStatus };
}

async function mockGetWallet() {
  if (MOCK_SCENARIO === "unverified") {
    await rejectWithMockError(
      "error.student-verification-required.json",
      403,
    );
  }

  if (MOCK_SCENARIO === "insufficient") {
    return readMockJson("wallet.20-0.json");
  }

  if (mockState.order) {
    return readMockJson("wallet.70-30.json");
  }
  return readMockJson("wallet.100-0.json");
}

async function mockCreateOrder(payload) {
  const productId = payload?.product_id;
  const expectedPrice = payload?.expected_price;
  const requestKey = payload?.request_key;

  if (!Number.isSafeInteger(productId) || productId <= 0) {
    throw new ApiError(400, "INVALID_PRODUCT_ID", "商品编号不正确");
  }
  if (typeof expectedPrice !== "string" || expectedPrice === "") {
    throw new ApiError(400, "INVALID_PRICE", "缺少确认价格");
  }
  if (
    typeof requestKey !== "string" ||
    !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/.test(requestKey)
  ) {
    throw new ApiError(400, "INVALID_REQUEST_KEY", "请求标识格式不正确");
  }

  if (MOCK_SCENARIO === "unverified") {
    await rejectWithMockError(
      "error.student-verification-required.json",
      403,
    );
  }

  const product = await mockGetProduct(productId);

  // 同一请求标识、相同参数重试时返回原结果，不重复冻结。
  if (mockState.order?.requestKey === requestKey) {
    if (
      mockState.order.productId === productId &&
      mockState.order.expectedPrice === expectedPrice
    ) {
      return { ...mockState.order.result };
    }
    throw new ApiError(
      409,
      "REQUEST_KEY_CONFLICT",
      "该请求标识已用于其他购买参数",
    );
  }

  if (mockState.order) {
    throw new ApiError(409, "PRODUCT_NOT_AVAILABLE", "商品已不可购买");
  }

  if (product.status !== "on_sale") {
    throw new ApiError(409, "PRODUCT_NOT_AVAILABLE", "商品当前不在售");
  }

  if (product.price !== expectedPrice) {
    throw new ApiError(409, "PRICE_CHANGED", "商品价格已变化，请刷新后重新确认");
  }

  if (MOCK_SCENARIO === "insufficient") {
    await rejectWithMockError("error.insufficient-balance.json", 409);
  }

  const result = await readMockJson("order.201.json");
  mockState.order = {
    requestKey,
    productId,
    expectedPrice,
    result,
  };
  mockState.productStatus = "reserved";
  return { ...result };
}

export async function getMe() {
  await pause();
  if (!IS_MOCK) {
    throw new ApiError(501, "NOT_IMPLEMENTED", "尚未接入 GET /api/me");
  }
  return mockGetMe();
}

export async function getProduct(productId) {
  await pause();
  if (!IS_MOCK) {
    throw new ApiError(
      501,
      "NOT_IMPLEMENTED",
      `尚未接入 GET /api/products/${productId}`,
    );
  }
  return mockGetProduct(productId);
}

export async function getWallet() {
  await pause();
  if (!IS_MOCK) {
    throw new ApiError(501, "NOT_IMPLEMENTED", "尚未接入 GET /api/wallet");
  }
  return mockGetWallet();
}

export async function createOrder(payload) {
  await pause();
  if (!IS_MOCK) {
    throw new ApiError(501, "NOT_IMPLEMENTED", "尚未接入 POST /api/orders");
  }
  return mockCreateOrder(payload);
}
