import { ApiError } from "./api-error.js";

/**
 * 前端 B 的本地模拟后端。
 *
 * - 所有读写状态保存在 sessionStorage，跟随同标签页的页面跳转，便于演示
 *   “结算 -> 订单 -> 确认/取消 -> 评价 -> 钱包/统计”的完整链路。
 * - 这里刻意模拟后端的权限、幂等和金额精度；正式联调时将 trade-api.js
 *   切到 Flask 接口后，本文件不参与构建。
 */

const MOCK_DATA_ROOT = new URL("../mock/trade/", import.meta.url);
const STORE_VERSION = 2;
const STORAGE_KEYS = Object.freeze({
  main: `campus_market_trade_mock_v${STORE_VERSION}_main`,
  low: `campus_market_trade_mock_v${STORE_VERSION}_low`,
});
const memoryStorage = new Map();
const initializingStores = new Map();

const USERS = Object.freeze({
  buyerId: 1,
  secondBuyerId: 2,
  sellerId: 3,
  unverifiedId: 4,
  adminId: 9,
});

function readStorage(key) {
  try {
    const value = globalThis.sessionStorage?.getItem(key);
    if (value !== null && value !== undefined) {
      return value;
    }
  } catch {
    // 浏览器禁用 sessionStorage 时退回内存，至少保证当前页面能交互。
  }
  return memoryStorage.get(key) ?? null;
}

function writeStorage(key, value) {
  memoryStorage.set(key, value);
  try {
    globalThis.sessionStorage?.setItem(key, value);
  } catch {
    // 同上，内存副本已写入。
  }
}

function removeStorage(key) {
  memoryStorage.delete(key);
  try {
    globalThis.sessionStorage?.removeItem(key);
  } catch {
    // ignore
  }
}

export function resetMockData() {
  Object.values(STORAGE_KEYS).forEach(removeStorage);
  initializingStores.clear();
}

function pad2(value) {
  return String(value).padStart(2, "0");
}

/** 生成带本地时区偏移的 ISO 8601，符合接口约定的时间格式。 */
function isoWithOffset(date = new Date()) {
  const offsetMinutes = -date.getTimezoneOffset();
  const sign = offsetMinutes >= 0 ? "+" : "-";
  const absoluteOffset = Math.abs(offsetMinutes);
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(
    date.getDate(),
  )}T${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(
    date.getSeconds(),
  )}${sign}${pad2(Math.floor(absoluteOffset / 60))}:${pad2(
    absoluteOffset % 60,
  )}`;
}

function isoNow() {
  return isoWithOffset(new Date());
}

function isoDaysAgo(days) {
  const date = new Date();
  date.setDate(date.getDate() - days);
  return isoWithOffset(date);
}

function localDateKey(isoTimestamp) {
  const date = new Date(isoTimestamp);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(
    date.getDate(),
  )}`;
}

function isValidDateOnly(value) {
  if (typeof value !== "string") {
    return false;
  }
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) {
    return false;
  }
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(year, month - 1, day);
  return (
    date.getFullYear() === year &&
    date.getMonth() === month - 1 &&
    date.getDate() === day
  );
}

function parseCents(value) {
  const text = String(value ?? "").trim();
  const match = /^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(text);
  if (!match) {
    return null;
  }
  const cents =
    Number(match[2]) * 100 + Number((match[3] ?? "").padEnd(2, "0"));
  if (!Number.isSafeInteger(cents)) {
    return null;
  }
  return match[1] ? -cents : cents;
}

function centsToString(cents) {
  const sign = cents < 0 ? "-" : "";
  const absolute = Math.abs(cents);
  return `${sign}${Math.floor(absolute / 100)}.${String(absolute % 100).padStart(
    2,
    "0",
  )}`;
}

function parsePositiveInteger(value) {
  if (typeof value === "number") {
    return Number.isSafeInteger(value) && value > 0 ? value : null;
  }
  if (typeof value === "string" && /^[1-9]\d*$/.test(value)) {
    const parsed = Number(value);
    return Number.isSafeInteger(parsed) ? parsed : null;
  }
  return null;
}

function parsePagination({ page, page_size: pageSize } = {}) {
  const parsedPage = parsePositiveInteger(page) ?? 1;
  const parsedPageSize =
    Math.min(parsePositiveInteger(pageSize) ?? 20, 100) || 20;
  return { page: parsedPage, page_size: parsedPageSize };
}

function paginate(items, options) {
  const { page, page_size: pageSize } = parsePagination(options);
  const start = (page - 1) * pageSize;
  return {
    items: items.slice(start, start + pageSize),
    total: items.length,
    page,
    page_size: pageSize,
  };
}

function requireVerified(user) {
  if (!user.is_verified) {
    throw new ApiError(
      403,
      "STUDENT_VERIFICATION_REQUIRED",
      "请先完成学生认证",
    );
  }
}

function requireAdmin(user) {
  if (user.role !== "admin") {
    throw new ApiError(403, "ADMIN_REQUIRED", "仅管理员可以执行此操作");
  }
}

async function readFixture(fileName) {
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

async function createSeedState(variant) {
  const [meVerified, product101, wallet100, wallet20] = await Promise.all([
    readFixture("me.verified.json"),
    readFixture("product.101.json"),
    readFixture("wallet.100-0.json"),
    readFixture("wallet.20-0.json"),
  ]);

  const initialWallet = variant === "low" ? wallet20 : wallet100;
  const users = {
    [USERS.buyerId]: { ...meVerified },
    [USERS.secondBuyerId]: {
      user_id: USERS.secondBuyerId,
      username: "seller2",
      nickname: "小周",
      role: "user",
      is_verified: true,
      verification_method: "email",
      verified_at: isoDaysAgo(30),
    },
    [USERS.sellerId]: {
      user_id: USERS.sellerId,
      username: "seller3",
      nickname: "阿杰",
      role: "user",
      is_verified: true,
      verification_method: "email",
      verified_at: isoDaysAgo(30),
    },
    [USERS.unverifiedId]: {
      user_id: USERS.unverifiedId,
      username: "newbie",
      nickname: "小满",
      role: "user",
      is_verified: false,
      verification_method: null,
      verified_at: null,
    },
    [USERS.adminId]: {
      user_id: USERS.adminId,
      username: "admin",
      nickname: "管理员",
      role: "admin",
      is_verified: true,
      verification_method: "email",
      verified_at: isoDaysAgo(20),
    },
  };

  const products = {
    101: { ...product101 },
    102: {
      product_id: 102,
      title: "蓝牙耳机",
      price: "20.00",
      status: "reserved",
      seller_id: USERS.buyerId,
      description: "自用蓝牙耳机，续航正常，附充电盒。",
      listing_tag: "包装完整",
      image_urls: [],
      star_rating: null,
      review_count: 0,
    },
    103: {
      product_id: 103,
      title: "护眼台灯",
      price: "50.00",
      status: "sold",
      seller_id: USERS.sellerId,
      description: "三档调光护眼台灯，使用半年。",
      listing_tag: "九成新",
      image_urls: [],
      star_rating: null,
      review_count: 0,
    },
    104: {
      product_id: 104,
      title: "机械键盘",
      price: "80.00",
      status: "sold",
      seller_id: USERS.sellerId,
      description: "青轴机械键盘，附拔键器和数据线。",
      listing_tag: "附赠拔键器",
      image_urls: [],
      star_rating: null,
      review_count: 0,
    },
    105: {
      product_id: 105,
      title: "英语四级真题",
      price: "20.00",
      status: "on_sale",
      seller_id: USERS.secondBuyerId,
      description: "真题册共 12 套，前 3 套有铅笔做题痕迹。",
      listing_tag: "附笔记",
      image_urls: [],
      star_rating: null,
      review_count: 0,
    },
  };

  const order150CompletedAt = isoDaysAgo(4);
  const order151CompletedAt = isoDaysAgo(2);
  const order196CreatedAt = isoDaysAgo(1);

  const orders = [
    {
      order_id: 150,
      payment_id: 250,
      product_id: 103,
      buyer_id: USERS.secondBuyerId,
      seller_id: USERS.sellerId,
      product_title: "护眼台灯",
      product_tag_snapshot: "九成新",
      deal_price: "50.00",
      status: "completed",
      payment_status: "settled",
      request_key: "seed-150",
      created_at: isoDaysAgo(5),
      updated_at: order150CompletedAt,
      completed_at: order150CompletedAt,
      cancelled_at: null,
    },
    {
      order_id: 151,
      payment_id: 251,
      product_id: 104,
      buyer_id: USERS.secondBuyerId,
      seller_id: USERS.sellerId,
      product_title: "机械键盘",
      product_tag_snapshot: "附赠拔键器",
      deal_price: "80.00",
      status: "completed",
      payment_status: "settled",
      request_key: "seed-151",
      created_at: isoDaysAgo(3),
      updated_at: order151CompletedAt,
      completed_at: order151CompletedAt,
      cancelled_at: null,
    },
    {
      order_id: 196,
      payment_id: 260,
      product_id: 102,
      buyer_id: USERS.secondBuyerId,
      seller_id: USERS.buyerId,
      product_title: "蓝牙耳机",
      product_tag_snapshot: "包装完整",
      deal_price: "20.00",
      status: "pending",
      payment_status: "held",
      request_key: "seed-196",
      created_at: order196CreatedAt,
      updated_at: order196CreatedAt,
      completed_at: null,
      cancelled_at: null,
    },
  ];

  const wallets = {
    [USERS.buyerId]: { ...initialWallet },
    [USERS.secondBuyerId]: {
      available_balance: "100.00",
      frozen_balance: "20.00",
    },
    [USERS.sellerId]: {
      available_balance: "130.00",
      frozen_balance: "0.00",
    },
    [USERS.unverifiedId]: {
      available_balance: "0.00",
      frozen_balance: "0.00",
    },
    [USERS.adminId]: {
      available_balance: "0.00",
      frozen_balance: "0.00",
    },
  };

  return {
    version: STORE_VERSION,
    users,
    wallets,
    products,
    orders,
    reviews: [],
    walletTransactions: [
      {
        transaction_id: 1,
        user_id: USERS.buyerId,
        kind: "top_up",
        order_id: null,
        available_delta: initialWallet.available_balance,
        frozen_delta: "0.00",
        available_after: initialWallet.available_balance,
        frozen_after: "0.00",
        actor_id: USERS.adminId,
        remark: "课程演示初始充值",
        created_at: isoDaysAgo(5),
      },
    ],
    topUps: [],
    nextIds: {
      order: 201,
      payment: 301,
      review: 1,
      transaction: 2,
    },
  };
}

function storeKeyFor(scenario) {
  return scenario === "insufficient" ? STORAGE_KEYS.low : STORAGE_KEYS.main;
}

async function loadState(scenario) {
  const key = storeKeyFor(scenario);
  const stored = readStorage(key);
  if (stored) {
    try {
      const parsed = JSON.parse(stored);
      if (parsed?.version === STORE_VERSION) {
        return parsed;
      }
    } catch {
      // 损坏的模拟数据按不存在处理，重建一次。
    }
  }

  if (initializingStores.has(key)) {
    return initializingStores.get(key);
  }

  const promise = createSeedState(scenario === "insufficient" ? "low" : "main")
    .then((state) => {
      writeStorage(key, JSON.stringify(state));
      return state;
    })
    .finally(() => {
      initializingStores.delete(key);
    });

  initializingStores.set(key, promise);
  return promise;
}

function saveState(scenario, state) {
  writeStorage(storeKeyFor(scenario), JSON.stringify(state));
}

function currentUser(state, scenario) {
  if (scenario === "guest") {
    throw new ApiError(401, "UNAUTHORIZED", "请先登录");
  }

  const user =
    scenario === "admin"
      ? state.users[USERS.adminId]
      : state.users[USERS.buyerId];

  if (scenario === "unverified") {
    return {
      ...user,
      is_verified: false,
      verification_method: null,
      verified_at: null,
    };
  }
  return { ...user };
}

function findOrder(state, orderId) {
  return state.orders.find((order) => order.order_id === orderId) ?? null;
}

function findReview(state, orderId) {
  return state.reviews.find((review) => review.order_id === orderId) ?? null;
}

function reviewSnapshot(review) {
  if (!review) {
    return null;
  }
  return {
    review_id: review.review_id,
    rating: review.rating,
    content: review.content,
    created_at: review.created_at,
  };
}

function orderPublic(state, order) {
  const review = findReview(state, order.order_id);
  const buyer = state.users[order.buyer_id];
  const seller = state.users[order.seller_id];
  return {
    order_id: order.order_id,
    product_id: order.product_id,
    product_title: order.product_title,
    product_tag_snapshot: order.product_tag_snapshot,
    deal_price: order.deal_price,
    status: order.status,
    payment_status: order.payment_status,
    buyer_id: order.buyer_id,
    seller_id: order.seller_id,
    buyer_nickname: buyer?.nickname ?? null,
    seller_nickname: seller?.nickname ?? null,
    created_at: order.created_at,
    updated_at: order.updated_at,
    completed_at: order.completed_at,
    cancelled_at: order.cancelled_at,
    reviewed: Boolean(review),
  };
}

function orderDetailPublic(state, order) {
  return {
    ...orderPublic(state, order),
    review: reviewSnapshot(findReview(state, order.order_id)),
  };
}

function orderMutationResult(order) {
  return {
    order_id: order.order_id,
    payment_id: order.payment_id,
    payment_status: order.payment_status,
  };
}

function sellerRating(state, sellerId) {
  const ratings = state.orders
    .filter((order) => order.seller_id === sellerId)
    .map((order) => findReview(state, order.order_id))
    .filter(Boolean)
    .map((review) => review.rating);

  if (ratings.length === 0) {
    return { star_rating: null, review_count: 0 };
  }

  const total = ratings.reduce((sum, rating) => sum + rating, 0);
  return {
    star_rating: Number((total / ratings.length).toFixed(2)),
    review_count: ratings.length,
  };
}

function productPublic(state, product) {
  return {
    ...product,
    image_urls: Array.isArray(product.image_urls)
      ? [...product.image_urls]
      : [],
    ...sellerRating(state, product.seller_id),
  };
}

function bumpId(state, key) {
  const value = state.nextIds[key];
  state.nextIds[key] = value + 1;
  return value;
}

function walletBalances(state, userId) {
  const wallet = state.wallets[userId];
  if (!wallet) {
    throw new ApiError(404, "WALLET_NOT_FOUND", "钱包不存在");
  }
  const available = parseCents(wallet.available_balance);
  const frozen = parseCents(wallet.frozen_balance);
  if (available === null || frozen === null) {
    throw new ApiError(500, "WALLET_DATA_INVALID", "钱包数据异常");
  }
  return { wallet, available, frozen };
}

function setWalletBalance(wallet, available, frozen) {
  if (available < 0 || frozen < 0) {
    throw new ApiError(409, "INSUFFICIENT_BALANCE", "可用余额不足");
  }
  wallet.available_balance = centsToString(available);
  wallet.frozen_balance = centsToString(frozen);
}

function pushTransaction(state, entry) {
  const transaction = {
    transaction_id: bumpId(state, "transaction"),
    ...entry,
    created_at: entry.created_at ?? isoNow(),
  };
  state.walletTransactions.push(transaction);
  return transaction;
}

function validateRequestKey(value) {
  if (
    typeof value !== "string" ||
    !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/.test(value)
  ) {
    throw new ApiError(400, "INVALID_REQUEST_KEY", "请求标识格式不正确");
  }
}

function pageOfTransactions(state, userId, options) {
  const transactions = state.walletTransactions
    .filter((entry) => entry.user_id === userId)
    .sort((left, right) => {
      const timeDelta =
        new Date(right.created_at).getTime() -
        new Date(left.created_at).getTime();
      return timeDelta !== 0
        ? timeDelta
        : right.transaction_id - left.transaction_id;
    })
    .map((entry) => ({
      transaction_id: entry.transaction_id,
      kind: entry.kind,
      order_id: entry.order_id,
      available_delta: entry.available_delta,
      frozen_delta: entry.frozen_delta,
      available_after: entry.available_after,
      frozen_after: entry.frozen_after,
      remark: entry.remark ?? null,
      created_at: entry.created_at,
    }));

  return paginate(transactions, options);
}

export async function getMe(scenario) {
  const state = await loadState(scenario);
  return currentUser(state, scenario);
}

export async function getProduct(scenario, productId) {
  const state = await loadState(scenario);
  const id = parsePositiveInteger(productId);
  if (!id) {
    throw new ApiError(400, "INVALID_PRODUCT_ID", "商品编号不正确");
  }
  const product = state.products[id];
  if (!product) {
    throw new ApiError(404, "PRODUCT_NOT_FOUND", "商品不存在或已删除");
  }
  return productPublic(state, product);
}

export async function createOrder(scenario, payload) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  requireVerified(me);

  const productId = parsePositiveInteger(payload?.product_id);
  const requestKey = payload?.request_key;
  const expectedPrice =
    typeof payload?.expected_price === "string"
      ? payload.expected_price
      : null;
  const expectedCents = parseCents(expectedPrice);

  if (!productId) {
    throw new ApiError(400, "INVALID_PRODUCT_ID", "商品编号不正确");
  }
  if (expectedCents === null || expectedCents < 0) {
    throw new ApiError(400, "INVALID_PRICE", "确认价格格式不正确");
  }
  validateRequestKey(requestKey);

  const existing = state.orders.find(
    (order) =>
      order.buyer_id === me.user_id && order.request_key === requestKey,
  );
  if (existing) {
    if (
      existing.product_id !== productId ||
      parseCents(existing.deal_price) !== expectedCents
    ) {
      throw new ApiError(
        409,
        "REQUEST_KEY_CONFLICT",
        "该请求标识已用于其他购买参数",
      );
    }
    return orderMutationResult(existing);
  }

  const product = state.products[productId];
  if (!product) {
    throw new ApiError(404, "PRODUCT_NOT_FOUND", "商品不存在或已删除");
  }
  if (product.seller_id === me.user_id) {
    throw new ApiError(409, "OWN_PRODUCT", "不能购买自己发布的商品");
  }
  if (product.status !== "on_sale") {
    throw new ApiError(409, "PRODUCT_NOT_AVAILABLE", "商品当前不可购买");
  }
  if (parseCents(product.price) !== expectedCents) {
    throw new ApiError(409, "PRICE_CHANGED", "商品价格已变化，请刷新后重新确认");
  }

  const balance = walletBalances(state, me.user_id);
  if (balance.available < expectedCents) {
    throw new ApiError(409, "INSUFFICIENT_BALANCE", "可用余额不足");
  }

  const now = isoNow();
  const orderId = bumpId(state, "order");
  const paymentId = bumpId(state, "payment");
  const order = {
    order_id: orderId,
    payment_id: paymentId,
    product_id: productId,
    buyer_id: me.user_id,
    seller_id: product.seller_id,
    product_title: product.title,
    product_tag_snapshot: product.listing_tag ?? null,
    deal_price: product.price,
    status: "pending",
    payment_status: "held",
    request_key: requestKey,
    created_at: now,
    updated_at: now,
    completed_at: null,
    cancelled_at: null,
  };

  setWalletBalance(
    balance.wallet,
    balance.available - expectedCents,
    balance.frozen + expectedCents,
  );
  pushTransaction(state, {
    user_id: me.user_id,
    kind: "hold",
    order_id: orderId,
    available_delta: centsToString(-expectedCents),
    frozen_delta: centsToString(expectedCents),
    available_after: balance.wallet.available_balance,
    frozen_after: balance.wallet.frozen_balance,
    actor_id: me.user_id,
    remark: "下单冻结",
    created_at: now,
  });

  product.status = "reserved";
  state.orders.push(order);
  saveState(scenario, state);
  return orderMutationResult(order);
}

export async function getOrders(scenario, options = {}) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  const side = options.side;

  if (side !== "buyer" && side !== "seller") {
    throw new ApiError(400, "INVALID_SIDE", "side 只能是 buyer 或 seller");
  }

  const orders = state.orders
    .filter((order) =>
      side === "buyer"
        ? order.buyer_id === me.user_id
        : order.seller_id === me.user_id,
    )
    .sort((left, right) => {
      const timeDelta =
        new Date(right.created_at).getTime() -
        new Date(left.created_at).getTime();
      return timeDelta !== 0
        ? timeDelta
        : right.order_id - left.order_id;
    })
    .map((order) => orderPublic(state, order));

  return paginate(orders, options);
}

export async function getOrder(scenario, orderId) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  const id = parsePositiveInteger(orderId);
  if (!id) {
    throw new ApiError(400, "INVALID_ORDER_ID", "订单编号不正确");
  }

  const order = findOrder(state, id);
  if (!order) {
    throw new ApiError(404, "ORDER_NOT_FOUND", "订单不存在");
  }
  if (order.buyer_id !== me.user_id && order.seller_id !== me.user_id) {
    throw new ApiError(403, "FORBIDDEN", "只能查看自己参与的订单");
  }
  return orderDetailPublic(state, order);
}

export async function completeOrder(scenario, orderId) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  const id = parsePositiveInteger(orderId);
  if (!id) {
    throw new ApiError(400, "INVALID_ORDER_ID", "订单编号不正确");
  }

  const order = findOrder(state, id);
  if (!order) {
    throw new ApiError(404, "ORDER_NOT_FOUND", "订单不存在");
  }
  if (order.buyer_id !== me.user_id) {
    throw new ApiError(403, "FORBIDDEN", "只有买家可以确认收货");
  }
  if (order.status === "completed") {
    return orderMutationResult(order);
  }
  if (order.status !== "pending") {
    throw new ApiError(409, "ORDER_STATUS_CONFLICT", "当前订单状态不能确认收货");
  }

  const amount = parseCents(order.deal_price);
  const buyerBalance = walletBalances(state, order.buyer_id);
  const sellerBalance = walletBalances(state, order.seller_id);
  if (amount === null || buyerBalance.frozen < amount) {
    throw new ApiError(409, "ORDER_STATUS_CONFLICT", "订单资金状态异常");
  }

  const now = isoNow();
  setWalletBalance(
    buyerBalance.wallet,
    buyerBalance.available,
    buyerBalance.frozen - amount,
  );
  setWalletBalance(
    sellerBalance.wallet,
    sellerBalance.available + amount,
    sellerBalance.frozen,
  );

  pushTransaction(state, {
    user_id: order.buyer_id,
    kind: "settle_out",
    order_id: order.order_id,
    available_delta: "0.00",
    frozen_delta: centsToString(-amount),
    available_after: buyerBalance.wallet.available_balance,
    frozen_after: buyerBalance.wallet.frozen_balance,
    actor_id: order.buyer_id,
    remark: "确认收货，冻结款项结算",
    created_at: now,
  });
  pushTransaction(state, {
    user_id: order.seller_id,
    kind: "settle_in",
    order_id: order.order_id,
    available_delta: centsToString(amount),
    frozen_delta: "0.00",
    available_after: sellerBalance.wallet.available_balance,
    frozen_after: sellerBalance.wallet.frozen_balance,
    actor_id: order.buyer_id,
    remark: "买家确认收货，货款到账",
    created_at: now,
  });

  order.status = "completed";
  order.payment_status = "settled";
  order.completed_at = now;
  order.updated_at = now;
  if (state.products[order.product_id]) {
    state.products[order.product_id].status = "sold";
  }

  saveState(scenario, state);
  return orderMutationResult(order);
}

export async function cancelOrder(scenario, orderId) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  const id = parsePositiveInteger(orderId);
  if (!id) {
    throw new ApiError(400, "INVALID_ORDER_ID", "订单编号不正确");
  }

  const order = findOrder(state, id);
  if (!order) {
    throw new ApiError(404, "ORDER_NOT_FOUND", "订单不存在");
  }

  const isParticipant =
    order.buyer_id === me.user_id || order.seller_id === me.user_id;
  if (!isParticipant && me.role !== "admin") {
    throw new ApiError(403, "FORBIDDEN", "只能取消自己参与的订单");
  }
  if (order.status === "cancelled") {
    return orderMutationResult(order);
  }
  if (order.status !== "pending") {
    throw new ApiError(409, "ORDER_STATUS_CONFLICT", "当前订单状态不能取消");
  }

  const amount = parseCents(order.deal_price);
  const buyerBalance = walletBalances(state, order.buyer_id);
  if (amount === null || buyerBalance.frozen < amount) {
    throw new ApiError(409, "ORDER_STATUS_CONFLICT", "订单资金状态异常");
  }

  const now = isoNow();
  setWalletBalance(
    buyerBalance.wallet,
    buyerBalance.available + amount,
    buyerBalance.frozen - amount,
  );
  pushTransaction(state, {
    user_id: order.buyer_id,
    kind: "refund",
    order_id: order.order_id,
    available_delta: centsToString(amount),
    frozen_delta: centsToString(-amount),
    available_after: buyerBalance.wallet.available_balance,
    frozen_after: buyerBalance.wallet.frozen_balance,
    actor_id: me.user_id,
    remark: "取消订单，冻结款项解冻",
    created_at: now,
  });

  order.status = "cancelled";
  order.payment_status = "refunded";
  order.cancelled_at = now;
  order.updated_at = now;
  if (state.products[order.product_id]) {
    state.products[order.product_id].status = "on_sale";
  }

  saveState(scenario, state);
  return orderMutationResult(order);
}

export async function createReview(scenario, payload) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  const orderId = parsePositiveInteger(payload?.order_id);
  const rating = payload?.rating;
  const content = payload?.content;

  if (!orderId) {
    throw new ApiError(400, "INVALID_ORDER_ID", "订单编号不正确");
  }
  if (
    typeof rating !== "number" ||
    !Number.isInteger(rating) ||
    rating < 1 ||
    rating > 5
  ) {
    throw new ApiError(400, "INVALID_RATING", "评分必须是 1 到 5 的整数");
  }
  if (content !== undefined && content !== null && typeof content !== "string") {
    throw new ApiError(400, "INVALID_CONTENT", "评价内容格式不正确");
  }

  const order = findOrder(state, orderId);
  if (!order) {
    throw new ApiError(404, "ORDER_NOT_FOUND", "订单不存在");
  }
  if (order.buyer_id !== me.user_id) {
    throw new ApiError(403, "FORBIDDEN", "只有买家可以评价该订单");
  }
  if (order.status !== "completed") {
    throw new ApiError(409, "ORDER_NOT_COMPLETED", "订单完成后才能评价");
  }
  if (findReview(state, orderId)) {
    throw new ApiError(409, "ALREADY_REVIEWED", "该订单已经评价过");
  }

  const reviewId = bumpId(state, "review");
  state.reviews.push({
    review_id: reviewId,
    order_id: orderId,
    rating,
    content: content ?? null,
    created_at: isoNow(),
  });
  saveState(scenario, state);
  return { review_id: reviewId };
}

export async function getWallet(scenario) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  requireVerified(me);
  const balance = walletBalances(state, me.user_id);
  return {
    available_balance: balance.wallet.available_balance,
    frozen_balance: balance.wallet.frozen_balance,
  };
}

export async function getWalletTransactions(scenario, options = {}) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  requireVerified(me);
  return pageOfTransactions(state, me.user_id, options);
}

export async function adminRecharge(scenario, payload) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  requireAdmin(me);

  const userId = parsePositiveInteger(payload?.user_id);
  const amountCents = parseCents(payload?.amount);
  const requestKey = payload?.request_key;
  const remark = payload?.remark ?? null;

  if (!userId) {
    throw new ApiError(400, "INVALID_USER_ID", "收款用户编号不正确");
  }
  if (
    (typeof payload?.amount !== "string" && typeof payload?.amount !== "number") ||
    amountCents === null ||
    amountCents <= 0 ||
    amountCents > 999999999999
  ) {
    throw new ApiError(
      400,
      "INVALID_AMOUNT",
      "充值金额必须为正数，且最多两位小数",
    );
  }
  if (remark !== null && typeof remark !== "string") {
    throw new ApiError(400, "INVALID_REMARK", "备注格式不正确");
  }
  validateRequestKey(requestKey);

  const targetUser = state.users[userId];
  if (!targetUser) {
    throw new ApiError(404, "USER_NOT_FOUND", "收款用户不存在");
  }
  if (!targetUser.is_verified) {
    throw new ApiError(
      409,
      "TARGET_NOT_VERIFIED",
      "收款用户尚未完成学生认证",
    );
  }

  const normalizedRemark = remark === null ? null : remark;
  const existing = state.topUps.find(
    (topUp) =>
      topUp.admin_id === me.user_id && topUp.request_key === requestKey,
  );
  if (existing) {
    if (
      existing.user_id !== userId ||
      existing.amount_cents !== amountCents ||
      existing.remark !== normalizedRemark
    ) {
      throw new ApiError(
        409,
        "REQUEST_KEY_CONFLICT",
        "该请求标识已用于其他充值参数",
      );
    }
    const balance = walletBalances(state, userId);
    return {
      transaction_id: existing.transaction_id,
      user_id: userId,
      available_balance: balance.wallet.available_balance,
      frozen_balance: balance.wallet.frozen_balance,
    };
  }

  const balance = walletBalances(state, userId);
  if (balance.available + balance.frozen + amountCents > 999999999999) {
    throw new ApiError(409, "WALLET_CAPACITY_EXCEEDED", "钱包余额超过上限");
  }

  const now = isoNow();
  const nextAvailable = balance.available + amountCents;
  setWalletBalance(balance.wallet, nextAvailable, balance.frozen);
  const transactionId = pushTransaction(state, {
    user_id: userId,
    kind: "top_up",
    order_id: null,
    available_delta: centsToString(amountCents),
    frozen_delta: "0.00",
    available_after: balance.wallet.available_balance,
    frozen_after: balance.wallet.frozen_balance,
    actor_id: me.user_id,
    request_key: requestKey,
    remark: normalizedRemark,
    created_at: now,
  }).transaction_id;

  state.topUps.push({
    admin_id: me.user_id,
    request_key: requestKey,
    user_id: userId,
    amount_cents: amountCents,
    remark: normalizedRemark,
    transaction_id: transactionId,
  });

  saveState(scenario, state);
  return {
    transaction_id: transactionId,
    user_id: userId,
    available_balance: balance.wallet.available_balance,
    frozen_balance: balance.wallet.frozen_balance,
  };
}

export async function getAdminStatistics(scenario, options = {}) {
  const state = await loadState(scenario);
  const me = currentUser(state, scenario);
  requireAdmin(me);

  const startDate = options.start_date;
  const endDate = options.end_date;
  if (!isValidDateOnly(startDate) || !isValidDateOnly(endDate)) {
    throw new ApiError(
      400,
      "INVALID_DATE_RANGE",
      "请输入有效的开始和结束日期（YYYY-MM-DD）",
    );
  }
  if (startDate > endDate) {
    throw new ApiError(400, "INVALID_DATE_RANGE", "开始日期不能晚于结束日期");
  }
  const startMs = Date.parse(`${startDate}T00:00:00Z`);
  const endMs = Date.parse(`${endDate}T00:00:00Z`);
  const dayCount = Math.round((endMs - startMs) / 86400000) + 1;
  if (dayCount > 366) {
    throw new ApiError(400, "INVALID_DATE_RANGE", "每次最多查看 366 个自然日，请缩小日期区间");
  }
  const dateKeyOf = (value) => {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return null;
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
    }).formatToParts(date);
    const part = (type) => parts.find((item) => item.type === type).value;
    return `${part("year")}-${part("month")}-${part("day")}`;
  };

  const completed = state.orders.filter((order) => {
    if (order.status !== "completed" || !order.completed_at) {
      return false;
    }
    const dateKey = dateKeyOf(order.completed_at);
    return dateKey !== null && dateKey >= startDate && dateKey <= endDate;
  });

  const turnoverCents = completed.reduce(
    (sum, order) => sum + (parseCents(order.deal_price) ?? 0),
    0,
  );

  const daily = new Map(Array.from({ length: dayCount }, (_, index) => [
    new Date(startMs + index * 86400000).toISOString().slice(0, 10),
    { completed_orders: 0, cents: 0 },
  ]));
  const categories = new Map();
  const campuses = new Map();
  let legacyOrders = 0;
  for (const order of completed) {
    const product = state.products[order.product_id] ?? {};
    const category = order.category_snapshot || product.category_name || "未标注";
    const suffix = String(product.description ?? "").replace(/\r\n/g, "\n").trimEnd()
      .split("\n\n交易校区：").at(-1);
    const legacyCampus = ["南校园", "北校园", "东校园", "深圳校区", "珠海校区"].includes(suffix)
      ? suffix : null;
    const campus = order.campus_snapshot || legacyCampus || "未标注";
    legacyOrders += Number(order.category_snapshot == null || order.campus_snapshot == null);
    for (const [target, key] of [[daily, dateKeyOf(order.completed_at)], [categories, category], [campuses, campus]]) {
      const entry = target.get(key) ?? { completed_orders: 0, cents: 0 };
      entry.completed_orders += 1;
      entry.cents += parseCents(order.deal_price) ?? 0;
      target.set(key, entry);
    }
  }
  const share = (value, total) => total ? Number((value * 100 / total).toFixed(2)) : 0;
  const grouped = (source, name) => [...source.entries()]
    .sort((a, b) => b[1].cents - a[1].cents || a[0].localeCompare(b[0]))
    .map(([label, item]) => ({ [name]: label, completed_orders: item.completed_orders,
      turnover: centsToString(item.cents), count_share: share(item.completed_orders, completed.length),
      turnover_share: share(item.cents, turnoverCents) }));
  return {
    start_date: startDate, end_date: endDate,
    completed_orders: completed.length, turnover: centsToString(turnoverCents),
    daily: [...daily.entries()].map(([date, item]) => ({ date,
      completed_orders: item.completed_orders, turnover: centsToString(item.cents) })),
    categories: grouped(categories, "category_name"), campuses: grouped(campuses, "campus"),
    legacy_orders: legacyOrders,
    grouping_note: legacyOrders ? "部分历史订单按商品当前分类和校区归组。" : "按成交订单的分类和校区统计。",
  };
}
