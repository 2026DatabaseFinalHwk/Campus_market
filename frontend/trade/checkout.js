import {
  IS_MOCK,
  MOCK_SCENARIO,
  MOCK_SCENARIOS,
  createOrder,
  getMe,
  getProduct,
  getWallet,
} from "./trade-api.js";
import {
  amountToCents,
  formatAmount,
  formatSellerRating,
  newRequestKey,
  parsePositiveInteger,
  paymentStatusLabel,
  productStatusLabel,
  safeImageUrl,
} from "./trade-utils.js";

const VERIFY_PAGE_URL = "/market/verify.html";

const dom = {
  mockToolbar: document.getElementById("mock-toolbar"),
  mockScenarioLinks: document.getElementById("mock-scenario-links"),
  loadingState: document.getElementById("loading-state"),
  fatalState: document.getElementById("fatal-state"),
  fatalTitle: document.getElementById("fatal-title"),
  fatalMessage: document.getElementById("fatal-message"),
  fatalPrimaryLink: document.getElementById("fatal-primary-link"),
  fatalSecondaryLink: document.getElementById("fatal-secondary-link"),
  fatalRetry: document.getElementById("fatal-retry"),
  checkoutGrid: document.getElementById("checkout-grid"),
  productImage: document.getElementById("product-image"),
  productImagePlaceholder: document.getElementById(
    "product-image-placeholder",
  ),
  productStatusBadge: document.getElementById("product-status-badge"),
  productTitle: document.getElementById("product-title"),
  productTag: document.getElementById("product-tag"),
  productDescription: document.getElementById("product-description"),
  productSeller: document.getElementById("product-seller"),
  productRating: document.getElementById("product-rating"),
  productId: document.getElementById("product-id"),
  checkoutPrice: document.getElementById("checkout-price"),
  walletBlock: document.getElementById("wallet-block"),
  walletGateNote: document.getElementById("wallet-gate-note"),
  walletAvailable: document.getElementById("wallet-available"),
  walletFrozen: document.getElementById("wallet-frozen"),
  balanceWarning: document.getElementById("balance-warning"),
  checkoutActions: document.getElementById("checkout-actions"),
  placeOrderButton: document.getElementById("place-order-button"),
  placeOrderLabel: document.getElementById("place-order-label"),
  submitHint: document.getElementById("submit-hint"),
  orderFeedback: document.getElementById("order-feedback"),
  feedbackTitle: document.getElementById("feedback-title"),
  feedbackMessage: document.getElementById("feedback-message"),
  feedbackNote: document.getElementById("feedback-note"),
  verificationGate: document.getElementById("verification-gate"),
  verifyLink: document.getElementById("verify-link"),
  successPanel: document.getElementById("success-panel"),
  successOrderId: document.getElementById("success-order-id"),
  successDealPrice: document.getElementById("success-deal-price"),
  successPaymentStatus: document.getElementById("success-payment-status"),
  successWalletNote: document.getElementById("success-wallet-note"),
};

const params = new URLSearchParams(globalThis.location.search);
const productId = parsePositiveInteger(params.get("product_id"));

const state = {
  me: null,
  product: null,
  wallet: null,
  walletRefreshFailed: false,
  requestKey: null,
  submitting: false,
  order: null,
};

function setView(view) {
  dom.loadingState.hidden = view !== "loading";
  dom.fatalState.hidden = view !== "fatal";
  dom.checkoutGrid.hidden = view !== "checkout";
}

function hideFeedback() {
  dom.orderFeedback.hidden = true;
  dom.feedbackTitle.textContent = "";
  dom.feedbackMessage.textContent = "";
  dom.feedbackNote.textContent = "";
  dom.orderFeedback.classList.remove("inline-alert--warning");
  dom.orderFeedback.classList.add("inline-alert--danger");
}

function showFatal({ title, message, primaryHref, primaryLabel, secondary, retry }) {
  dom.fatalTitle.textContent = title;
  dom.fatalMessage.textContent = message;
  dom.fatalPrimaryLink.href = primaryHref;
  dom.fatalPrimaryLink.textContent = primaryLabel;

  if (secondary) {
    dom.fatalSecondaryLink.href = secondary.href;
    dom.fatalSecondaryLink.textContent = secondary.label;
    dom.fatalSecondaryLink.hidden = false;
  } else {
    dom.fatalSecondaryLink.hidden = true;
  }

  dom.fatalRetry.hidden = !retry;
  setView("fatal");
}

function mockDemoLink() {
  const url = new URL(globalThis.location.href);
  url.searchParams.set("product_id", "101");
  url.searchParams.set("scenario", MOCK_SCENARIO);
  return url.pathname + url.search;
}

function renderMockToolbar() {
  if (!IS_MOCK) {
    return;
  }

  dom.mockToolbar.hidden = false;
  dom.mockScenarioLinks.replaceChildren();

  for (const scenario of MOCK_SCENARIOS) {
    const link = document.createElement("a");
    link.className = "mock-scenario";

    const url = new URL(globalThis.location.href);
    url.searchParams.set("product_id", String(productId ?? 101));
    url.searchParams.set("scenario", scenario.id);
    link.href = url.pathname + url.search;
    link.textContent = scenario.label;

    if (scenario.id === MOCK_SCENARIO) {
      link.setAttribute("aria-current", "true");
    }

    dom.mockScenarioLinks.append(link);
  }
}

function renderProduct(product) {
  const title = product.title || "未命名商品";
  dom.productTitle.textContent = title;
  dom.productDescription.textContent =
    product.description || "卖家暂未填写商品描述。";
  dom.productId.textContent = String(product.product_id ?? "—");
  dom.productSeller.textContent =
    product.seller_id !== null && product.seller_id !== undefined
      ? `校园卖家 #${product.seller_id}`
      : "校园卖家";
  dom.productRating.textContent = formatSellerRating(
    product.star_rating,
    product.review_count,
  );

  if (product.listing_tag) {
    dom.productTag.textContent = product.listing_tag;
    dom.productTag.hidden = false;
  } else {
    dom.productTag.hidden = true;
  }

  const status = product.status || "offline";
  dom.productStatusBadge.textContent = productStatusLabel(status);
  dom.productStatusBadge.dataset.status = status;

  dom.checkoutPrice.textContent = formatAmount(product.price);

  const imageUrls = Array.isArray(product.image_urls)
    ? product.image_urls
    : [];
  const imageUrl = imageUrls.map(safeImageUrl).find(Boolean) ?? null;

  if (imageUrl) {
    dom.productImage.src = imageUrl;
    dom.productImage.alt = `${title} 商品图片`;
    dom.productImage.hidden = false;
    dom.productImagePlaceholder.hidden = true;
  } else {
    dom.productImage.hidden = true;
    dom.productImage.removeAttribute("src");
    dom.productImage.alt = "";
    dom.productImagePlaceholder.hidden = false;
  }
}

function renderWallet(wallet) {
  dom.walletAvailable.textContent = formatAmount(wallet.available_balance);
  dom.walletFrozen.textContent = formatAmount(wallet.frozen_balance);

  const availableCents = amountToCents(wallet.available_balance);
  const priceCents = amountToCents(state.product?.price);
  const insufficient =
    availableCents !== null &&
    priceCents !== null &&
    availableCents < priceCents;

  dom.balanceWarning.hidden = !insufficient;
}

function updateSubmitState() {
  const product = state.product;
  let label = "确认下单并冻结款项";

  if (state.submitting) {
    label = "正在冻结款项…";
  } else if (state.order) {
    label = "下单成功";
  } else if (product && product.status !== "on_sale") {
    label = `商品${productStatusLabel(product.status)}，无法下单`;
  } else if (product?.price) {
    label = `确认下单并冻结 ${formatAmount(product.price)}`;
  }

  dom.placeOrderLabel.textContent = label;
  dom.placeOrderButton.disabled = Boolean(
    state.submitting ||
      state.order ||
      !state.me?.is_verified ||
      product?.status !== "on_sale" ||
      !state.requestKey,
  );

  if (state.submitting) {
    dom.submitHint.textContent = "正在提交，请勿关闭或刷新页面。";
  } else if (product && product.status !== "on_sale") {
    dom.submitHint.textContent = "该商品当前不可购买，请返回商品详情重新查看。";
  } else {
    dom.submitHint.textContent =
      "点击即表示确认以当前页面价格购买，并同意先行冻结款项。";
  }
}

function showVerificationGate() {
  dom.checkoutActions.hidden = true;
  dom.successPanel.hidden = true;
  dom.verificationGate.hidden = false;
  dom.walletBlock.hidden = true;
  dom.walletGateNote.hidden = false;
  dom.balanceWarning.hidden = true;
  dom.verifyLink.href = VERIFY_PAGE_URL;
  hideFeedback();
}

function showReadyState() {
  dom.verificationGate.hidden = true;
  dom.successPanel.hidden = true;
  dom.checkoutActions.hidden = false;
  dom.walletBlock.hidden = false;
  dom.walletGateNote.hidden = true;
  updateSubmitState();
}

function showOrderSuccess(order) {
  dom.checkoutActions.hidden = true;
  dom.verificationGate.hidden = true;
  dom.successPanel.hidden = false;

  dom.successOrderId.textContent = `#${order.order_id}`;
  dom.successDealPrice.textContent = formatAmount(state.product?.price);
  dom.successPaymentStatus.textContent = `${paymentStatusLabel(
    order.payment_status,
  )} · 等待交付`;

  renderSuccessWalletNote();
}

function renderSuccessWalletNote() {
  if (state.wallet) {
    dom.successWalletNote.textContent = `余额已更新：可用 ${formatAmount(
      state.wallet.available_balance,
    )}，冻结 ${formatAmount(state.wallet.frozen_balance)}。`;
  } else if (state.walletRefreshFailed) {
    dom.successWalletNote.textContent =
      "订单已创建，但余额刷新失败，请稍后刷新页面核对。";
  } else {
    dom.successWalletNote.textContent = "正在刷新余额…";
  }
}

function isVerificationRequired(error) {
  return (
    error?.status === 403 &&
    error?.code === "STUDENT_VERIFICATION_REQUIRED"
  );
}

function showFatalForLoadError(error) {
  if (error?.status === 401) {
    showFatal({
      title: "请先登录",
      message: "登录后才能继续结算。登录后请重新打开这个商品的结算页。",
      primaryHref: "/",
      primaryLabel: "返回登录入口",
    });
    return;
  }

  if (error?.status === 404) {
    showFatal({
      title: "商品不存在",
      message: "没有找到这个商品，可能已被删除或编号有误。",
      primaryHref: "/",
      primaryLabel: "返回集市",
      secondary: IS_MOCK
        ? { href: mockDemoLink(), label: "打开模拟商品 101" }
        : null,
    });
    return;
  }

  if (error?.status === 0) {
    showFatal({
      title: "无法读取数据",
      message: "请检查网络或本地预览服务后重试。",
      primaryHref: "/",
      primaryLabel: "返回集市",
      retry: true,
    });
    return;
  }

  showFatal({
    title: "结算页加载失败",
    message: "暂时无法读取商品或钱包信息，请稍后重试。",
    primaryHref: "/",
    primaryLabel: "返回集市",
    retry: true,
  });
}

function showOrderError(error) {
  let title = "下单未完成";
  let message = error?.message || "请稍后重试。";
  let note = "本次请求未返回成功结果，请确认订单状态后再决定是否重试。";
  let tone = "danger";

  if (error?.status === 0) {
    title = "网络异常";
    message = "没有收到下单结果。";
    note =
      "再次提交会沿用同一请求标识，不会重复冻结；如长时间未恢复，请先核对订单或联系管理员。";
  } else if (error?.code === "INSUFFICIENT_BALANCE") {
    title = "余额不足";
    note = "本次请求被拒绝，未创建订单，也未冻结款项。管理员充值后可重新提交。";
  } else if (error?.code === "PRICE_CHANGED") {
    title = "价格已变化";
    note = "请刷新页面核对最新价格后重新确认，不会按旧价格扣款。";
  } else if (error?.code === "PRODUCT_NOT_AVAILABLE") {
    title = "商品已不可购买";
    note = "请返回商品详情查看最新状态。";
    tone = "warning";
  } else if (error?.status >= 500) {
    title = "下单结果未确认";
    message = "服务暂时不可用，暂时无法确认是否已创建订单。";
    note =
      "再次提交会沿用同一请求标识，不会重复冻结；请谨慎核对订单状态。";
  } else if (error?.code === "REQUEST_KEY_CONFLICT") {
    title = "请求标识冲突";
    note = "请刷新页面后重新发起购买。";
  }

  dom.orderFeedback.classList.toggle("inline-alert--warning", tone === "warning");
  dom.orderFeedback.classList.toggle("inline-alert--danger", tone !== "warning");
  dom.feedbackTitle.textContent = title;
  dom.feedbackMessage.textContent = message;
  dom.feedbackNote.textContent = note;
  dom.orderFeedback.hidden = false;
}

async function refreshWallet() {
  const wallet = await getWallet();
  state.wallet = wallet;
  renderWallet(wallet);
}

async function refreshWalletAfterFailure() {
  try {
    await refreshWallet();
  } catch {
    // 下单失败已经给出提示，余额刷新失败不覆盖原提示。
  }
}

async function loadInitialData() {
  const [meResult, productResult] = await Promise.allSettled([
    getMe(),
    getProduct(productId),
  ]);

  if (meResult.status === "rejected") {
    throw meResult.reason;
  }
  if (productResult.status === "rejected") {
    throw productResult.reason;
  }

  state.me = meResult.value;
  state.product = productResult.value;

  renderProduct(state.product);

  if (!state.me.is_verified) {
    showVerificationGate();
    setView("checkout");
    return;
  }

  try {
    await refreshWallet();
  } catch (error) {
    if (isVerificationRequired(error)) {
      state.me.is_verified = false;
      showVerificationGate();
      setView("checkout");
      return;
    }
    throw error;
  }

  state.requestKey = newRequestKey();
  showReadyState();
  setView("checkout");
}

async function handlePlaceOrder() {
  if (
    state.submitting ||
    state.order ||
    !state.me?.is_verified ||
    state.product?.status !== "on_sale" ||
    !state.requestKey
  ) {
    return;
  }

  hideFeedback();
  state.submitting = true;
  updateSubmitState();

  try {
    const order = await createOrder({
      product_id: state.product.product_id,
      expected_price: state.product.price,
      request_key: state.requestKey,
    });

    state.order = order;

    // 后端下单成功后商品会转为已预订，先同步当前页展示。
    state.product = { ...state.product, status: "reserved" };
    renderProduct(state.product);
    showOrderSuccess(order);

    try {
      await refreshWallet();
      state.walletRefreshFailed = false;
    } catch {
      state.walletRefreshFailed = true;
    }
    renderSuccessWalletNote();
  } catch (error) {
    if (isVerificationRequired(error)) {
      state.me = { ...state.me, is_verified: false };
      showVerificationGate();
      return;
    }

    if (error?.status === 401) {
      showFatalForLoadError(error);
      return;
    }

    showOrderError(error);

    if (error?.status === 409) {
      await refreshWalletAfterFailure();
    }
  } finally {
    state.submitting = false;
    updateSubmitState();
  }
}

function init() {
  dom.fatalRetry.addEventListener("click", () => {
    globalThis.location.reload();
  });
  dom.placeOrderButton.addEventListener("click", () => {
    handlePlaceOrder();
  });

  renderMockToolbar();

  if (!productId) {
    showFatal({
      title: "缺少商品编号",
      message: "请从商品详情页点击购买进入结算，链接中应包含有效的 product_id。",
      primaryHref: "/",
      primaryLabel: "返回集市",
      secondary: IS_MOCK
        ? { href: mockDemoLink(), label: "打开模拟商品 101" }
        : null,
    });
    return;
  }

  loadInitialData().catch((error) => {
    if (isVerificationRequired(error)) {
      state.me = { ...state.me, is_verified: false };
      showVerificationGate();
      setView("checkout");
      return;
    }
    showFatalForLoadError(error);
  });
}

init();
