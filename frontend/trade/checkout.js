import { canTrade, withoutTradeAccess } from "../shared/account.js";
import { readCampus } from "../market/campuses.js";
import {
  ApiError,
  IS_MOCK,
  MOCK_SCENARIO,
  createOrder,
  getMe,
  getProduct,
  getWallet,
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
  formatSellerRating,
  newRequestKey,
  parsePositiveInteger,
  paymentStatusLabel,
  productStatusLabel,
  safeImageUrl,
} from "./trade-utils.js";

const dom = {
  loadingState: document.getElementById("loading-state"),
  fatalState: document.getElementById("fatal-state"),
  fatalTitle: document.getElementById("fatal-title"),
  fatalMessage: document.getElementById("fatal-message"),
  fatalPrimaryLink: document.getElementById("fatal-primary-link"),
  fatalSecondaryLink: document.getElementById("fatal-secondary-link"),
  fatalRetry: document.getElementById("fatal-retry"),
  checkoutGrid: document.getElementById("checkout-grid"),
  returnProduct: document.getElementById("return-product"),
  productCondition: document.getElementById("product-condition"),
  campus: document.getElementById("product-campus"),
  meetup: document.getElementById("product-meetup"),
  pilotNote: document.getElementById("pilot-note"),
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
  priceNote: document.getElementById("price-note"),
  paymentTitle: document.getElementById("payment-title"),
  walletBlock: document.getElementById("wallet-block"),
  walletGateNote: document.getElementById("wallet-gate-note"),
  walletAvailable: document.getElementById("wallet-available"),
  walletFrozen: document.getElementById("wallet-frozen"),
  walletProjection: document.getElementById("wallet-projection"),
  walletLink: document.getElementById("wallet-link"),
  balanceWarning: document.getElementById("balance-warning"),
  balanceShortfall: document.getElementById("balance-shortfall"),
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
  successWalletRetry: document.getElementById("success-wallet-retry"),
  successOrdersLink: document.getElementById("success-orders-link"),
  successWalletLink: document.getElementById("success-wallet-link"),
};

const params = new URLSearchParams(globalThis.location.search);
const productId = parsePositiveInteger(params.get("product_id"));

const state = {
  me: null,
  product: null,
  wallet: null,
  walletRefreshing: false,
  walletRefreshFailed: false,
  productRefreshing: false,
  productCheckFailed: false,
  requestKey: null,
  submitting: false,
  order: null,
};

function setView(view) {
  dom.loadingState.hidden = view !== "loading";
  dom.fatalState.hidden = view !== "fatal";
  dom.checkoutGrid.hidden = view !== "checkout";
  dom.returnProduct.hidden = IS_MOCK || view !== "checkout";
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

// 商品接口只将议定价返回给对应买家，真实金额仍由下单存储过程重新计算。
async function loadCheckoutProduct(id) {
  const item = await getProduct(id);
  return {
    ...item,
    listedPrice: item.price,
    price: item.negotiated_price ?? item.price,
    status: item.can_purchase === false && item.status === "on_sale" ? "offline" : item.status,
  };
}

const formatCents = cents => formatAmount((cents / 100).toFixed(2));
const isFree = product => amountToCents(product?.price) === 0;

function renderPrice(product) {
  const price = amountToCents(product.price);
  const listed = amountToCents(product.listedPrice);
  const negotiated = product.negotiated_price != null;
  dom.paymentTitle.textContent = price === 0 ? "免费赠送" : negotiated ? "议定价" : "本次应付";
  dom.checkoutPrice.textContent = formatAmount(product.price);
  dom.priceNote.hidden = !negotiated;
  if (negotiated) {
    dom.priceNote.textContent = listed !== null && price !== null && listed > price
      ? `标价 ${formatAmount(product.listedPrice)} · 已省 ${formatCents(listed - price)}`
      : "卖家已接受报价";
  }
}

function renderProduct(product) {
  const title = product.title || "未命名商品";
  const { campus, description } = readCampus(product.description, product.campus);
  dom.productTitle.textContent = title;
  dom.productDescription.textContent = description || "卖家暂未填写商品描述。";
  dom.productCondition.hidden = !product.item_condition;
  dom.productCondition.textContent = product.item_condition || "";
  dom.campus.textContent = campus || "交易校区待确认";
  dom.meetup.textContent = product.meetup_location || "面交地点待双方约定";
  dom.pilotNote.hidden = !(IS_MOCK || state.me?.is_test_account || product.image_urls?.[0]?.startsWith("/market/photos/"));
  dom.returnProduct.href = tradeUrl("/market/product.html", { product_id: productId });
  dom.productId.textContent = String(product.product_id ?? "—");
  dom.productSeller.textContent =
    product.seller_nickname || (product.seller_id !== null && product.seller_id !== undefined
      ? `校园卖家 #${product.seller_id}`
      : "校园卖家");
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

  renderPrice(product);

  const imageUrls = Array.isArray(product.image_urls)
    ? product.image_urls
    : [];
  const imageUrl = imageUrls.map(safeImageUrl).find(Boolean) || safeImageUrl(product.image_url);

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

function renderWallet(wallet = state.wallet) {
  dom.walletProjection.hidden = true;
  dom.balanceWarning.hidden = true;
  if (!wallet) {
    const placeholder = state.walletRefreshing ? "刷新中…" : "—";
    dom.walletAvailable.textContent = placeholder;
    dom.walletFrozen.textContent = placeholder;
    return;
  }

  dom.walletAvailable.textContent = formatAmount(wallet.available_balance);
  dom.walletFrozen.textContent = formatAmount(wallet.frozen_balance);

  const availableCents = amountToCents(wallet.available_balance);
  const priceCents = amountToCents(state.product?.price);
  if (state.order || state.walletRefreshing || state.productCheckFailed ||
      state.product?.status !== "on_sale" || availableCents === null || priceCents === null) return;

  // 按分计算预估金额。余额可能在其他页面变化，仍交由服务端核验。
  if (availableCents < priceCents) {
    dom.balanceShortfall.textContent = `还差 ${formatCents(priceCents - availableCents)}。`;
    dom.walletLink.href = tradeUrl("/trade/wallet.html");
    dom.balanceWarning.hidden = false;
  } else {
    dom.walletProjection.textContent = priceCents === 0 ? "领取后余额不变"
      : `下单后预计可用 ${formatCents(availableCents - priceCents)}`;
    dom.walletProjection.hidden = false;
  }
}

function updateSubmitState() {
  const product = state.product;
  let label = "确认下单并冻结款项";

  if (state.productRefreshing) {
    label = "正在核对商品信息…";
  } else if (state.submitting) {
    label = isFree(product) ? "正在提交领取申请…" : "正在冻结款项…";
  } else if (state.order) {
    label = "下单成功";
  } else if (state.productCheckFailed) {
    label = "请刷新页面核对商品";
  } else if (product && product.status !== "on_sale") {
    label = `商品${productStatusLabel(product.status)}，无法下单`;
  } else if (isFree(product)) {
    label = "确认免费领取";
  } else if (product?.price != null) {
    label = (product.negotiated_price != null ? "按议定价下单并冻结 " : "确认下单并冻结 ") + formatAmount(product.price);
  }

  dom.placeOrderLabel.textContent = label;
  dom.placeOrderButton.disabled = Boolean(
    state.submitting ||
      state.productRefreshing ||
      state.productCheckFailed ||
      state.order ||
      !canTrade(state.me) ||
      product?.status !== "on_sale" ||
      !state.requestKey,
  );

  if (state.productRefreshing) {
    dom.submitHint.textContent = "正在重新读取商品的最新价格和状态，请稍候。";
  } else if (state.productCheckFailed) {
    dom.submitHint.textContent = "暂时无法确认商品的最新状态，请刷新页面后再试。";
  } else if (state.submitting) {
    dom.submitHint.textContent = "正在提交，请勿关闭或刷新页面。";
  } else if (product && product.status !== "on_sale") {
    dom.submitHint.textContent = "该商品当前不可购买，请返回商品详情重新查看。";
  } else if (isFree(product)) {
    dom.submitHint.textContent = "仅预订商品，不扣减余额。";
  } else if (!dom.balanceWarning.hidden) {
    dom.submitHint.textContent = "余额不足，" + dom.balanceShortfall.textContent;
  } else {
    dom.submitHint.textContent = "确认收货后，冻结的模拟余额才会转给卖家。";
  }
}

function showVerificationGate() {
  if (state.me?.sysu_sso) {
    dom.verificationGate.querySelector("h3").textContent = "先完成在读学生认证";
    dom.walletGateNote.textContent = "完成在读学生认证后可查看钱包余额。";
  }
  dom.checkoutActions.hidden = true;
  dom.successPanel.hidden = true;
  dom.verificationGate.hidden = false;
  dom.walletBlock.hidden = true;
  dom.walletGateNote.hidden = false;
  dom.balanceWarning.hidden = true;
  dom.verifyLink.href = verifyUrl();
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
  dom.successPaymentStatus.textContent = paymentStatusLabel(order.payment_status);
  // 请求丢失后重试，存储过程会返回原订单的最新支付状态，不一定仍在冻结。
  const settled = order.payment_status === "settled";
  const refunded = order.payment_status === "refunded";
  const free = isFree(state.product);
  if (free) dom.successPaymentStatus.textContent = "无需支付";
  if (settled || refunded) {
    dom.successPanel.querySelector(".eyebrow").textContent = "已找到原订单";
    dom.successPanel.querySelector("h2").textContent = settled ? "交易已完成" : "订单已取消";
    dom.successPanel.querySelector(".success-lead").textContent = free
      ? "此次重试未创建新订单，余额不受影响。"
      : settled
      ? "原订单已结算给卖家，本次没有重复下单。"
      : "原订单已退款，本次没有再次冻结余额。如需重新购买，请先查看商品最新状态。";
  } else {
    if (free) dom.successPanel.querySelector("h2").textContent = "已预订，等待卖家交付";
    if (!dom.pilotNote.hidden) {
      dom.successPanel.querySelector(".success-lead").textContent =
        "请在订单详情中模拟交付和确认收货。请勿真实付款或线下面交。";
    }
  }
  // 退款后商品可能重新上架或已再次售出，不能根据旧订单推测当前状态。
  dom.productStatusBadge.hidden = refunded;
  if (!refunded) {
    state.product = { ...state.product, status: settled ? "sold" : "reserved" };
    renderProduct(state.product);
  }

  dom.successOrdersLink.href = tradeUrl("/trade/order.html", {
    order_id: order.order_id,
    side: "buyer",
  });
  dom.successWalletLink.href = tradeUrl("/trade/wallet.html");

  renderSuccessWalletNote();
  dom.successPanel.scrollIntoView?.({ block: "nearest" });
}

function renderSuccessWalletNote() {
  if (state.walletRefreshFailed) {
    dom.successWalletNote.textContent =
      "已收到订单结果，但余额刷新失败。请重新刷新余额核对。";
  } else if (state.walletRefreshing || !state.wallet) {
    dom.successWalletNote.textContent = "正在刷新余额…";
  } else {
    dom.successWalletNote.textContent = `余额已更新：可用 ${formatAmount(
      state.wallet.available_balance,
    )}，冻结 ${formatAmount(state.wallet.frozen_balance)}。`;
  }

  dom.successWalletRetry.hidden = !state.walletRefreshFailed;
  dom.successWalletRetry.disabled = state.walletRefreshing;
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
      message: "登录后才能继续结算，请核对价格后再确认下单。",
      primaryHref: loginUrl(),
      primaryLabel: "去登录",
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

function showOrderFeedback({ title, message, note, tone = "danger" }) {
  dom.orderFeedback.classList.toggle("inline-alert--warning", tone === "warning");
  dom.orderFeedback.classList.toggle("inline-alert--danger", tone !== "warning");
  dom.feedbackTitle.textContent = title;
  dom.feedbackMessage.textContent = message;
  dom.feedbackNote.textContent = note;
  dom.orderFeedback.hidden = false;
  dom.orderFeedback.scrollIntoView?.({ block: "nearest" });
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

  showOrderFeedback({ title, message, note, tone });
}

async function refreshWallet() {
  const wallet = await getWallet();
  if (
    !wallet ||
    amountToCents(wallet.available_balance) === null ||
    amountToCents(wallet.frozen_balance) === null
  ) {
    throw Error("钱包数据格式不正确");
  }
  state.wallet = wallet;
  renderWallet(wallet);
  return wallet;
}

async function retrySuccessWalletRefresh() {
  if (state.walletRefreshing || !state.order) {
    return;
  }

  state.wallet = null;
  state.walletRefreshing = true;
  state.walletRefreshFailed = false;
  renderWallet();
  renderSuccessWalletNote();

  try {
    await refreshWallet();
  } catch {
    state.walletRefreshFailed = true;
  } finally {
    state.walletRefreshing = false;
    renderWallet();
    renderSuccessWalletNote();
  }
}

async function refreshWalletAfterFailure() {
  try {
    await refreshWallet();
  } catch {
    // 下单失败已经给出提示，余额刷新失败不覆盖原提示。
  }
}

async function refreshProductAfterConflict(error) {
  const previousPrice = state.product?.price;
  state.productRefreshing = true;
  state.productCheckFailed = false;
  state.requestKey = null;
  updateSubmitState();

  try {
    const freshProduct = await loadCheckoutProduct(productId);
    state.product = freshProduct;
    renderProduct(freshProduct);

    if (freshProduct.status === "on_sale") {
      state.requestKey = newRequestKey();
      if (error?.code === "PRICE_CHANGED") {
        const priceChanged =
          amountToCents(previousPrice) !== amountToCents(freshProduct.price);
        showOrderFeedback({
          title: priceChanged ? "价格已更新" : "商品信息已更新",
          message: priceChanged
            ? `商品价格已从 ${formatAmount(previousPrice)} 调整为 ${formatAmount(freshProduct.price)}，请核对后再次确认下单。`
            : "商品信息已更新，请核对最新价格后再次确认下单。",
          note: isFree(freshProduct) ? "再次确认即可免费领取。" : "再次确认后将按最新价格冻结款项。",
          tone: "warning",
        });
      } else {
        showOrderFeedback({
          title: "商品状态已更新",
          message: "商品当前仍在售，请核对后再次确认下单。",
          note: "再次确认会使用新的请求编号。",
          tone: "warning",
        });
      }
    } else {
      showOrderFeedback({
        title: "商品已不可购买",
        message: `商品当前${productStatusLabel(freshProduct.status)}，无法继续下单。`,
        note: "请返回商品详情查看最新状态。",
        tone: "warning",
      });
    }

    if (state.wallet) {
      renderWallet(state.wallet);
    }
  } catch {
    state.productCheckFailed = true;
    renderWallet();
    showOrderFeedback({
      title: "无法核对最新商品信息",
      message: "暂时无法读取商品的最新价格和状态，请刷新页面后再试。",
      note: "为避免按旧价格下单，当前按钮已停用。",
      tone: "warning",
    });
  } finally {
    state.productRefreshing = false;
    updateSubmitState();
  }
}

async function loadInitialData() {
  const [meResult, productResult] = await Promise.allSettled([
    getMe(),
    loadCheckoutProduct(productId),
  ]);

  if (meResult.status === "rejected") {
    throw meResult.reason;
  }

  state.me = meResult.value;
  renderTradeNav({ me: state.me, activePage: "" });

  if (!IS_MOCK && state.me.role === "admin" &&
      (state.me.demo_verification || state.me.email_registration || state.me.sysu_sso || state.me.is_test_account === false)) {
    showFatal({
      title: "请切换买家账号",
      message: "管理员负责处理交易争议。请切换为已认证的普通账号或测试买家后下单。",
      primaryHref: "/market/profile.html?api_mode=live",
      primaryLabel: "前往个人中心",
    });
    return;
  }

  if (productResult.status === "rejected") {
    throw productResult.reason;
  }
  state.product = productResult.value;

  renderProduct(state.product);

  if (!canTrade(state.me)) {
    showVerificationGate();
    setView("checkout");
    return;
  }

  try {
    await refreshWallet();
  } catch (error) {
    if (isVerificationRequired(error)) {
      state.me = withoutTradeAccess(state.me);
      renderTradeNav({ me: state.me, activePage: "" });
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
    !canTrade(state.me) ||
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
    if (!Number.isSafeInteger(order?.order_id) || order.order_id < 1 ||
        !["held", "settled", "refunded"].includes(order.payment_status)) {
      // 不能将空响应当作成功，也不能更换请求键再次冻结余额。
      throw new ApiError(502, "INVALID_RESPONSE", "未收到完整的订单结果");
    }

    state.order = order;
    state.requestKey = null;

    state.wallet = null;
    state.walletRefreshing = true;
    state.walletRefreshFailed = false;
    renderWallet();
    showOrderSuccess(order);

    try {
      await refreshWallet();
    } catch {
      state.walletRefreshFailed = true;
    } finally {
      state.walletRefreshing = false;
      renderWallet();
      renderSuccessWalletNote();
    }
  } catch (error) {
    if (isVerificationRequired(error)) {
      state.me = withoutTradeAccess(state.me);
      renderTradeNav({ me: state.me, activePage: "" });
      showVerificationGate();
      return;
    }

    if (error?.status === 401) {
      showFatalForLoadError(error);
      return;
    }

    if (
      error?.code === "PRICE_CHANGED" ||
      error?.code === "PRODUCT_NOT_AVAILABLE"
    ) {
      showOrderFeedback({
        title: "正在核对商品信息",
        message: "商品价格或状态可能已变化，正在重新读取最新信息。",
        note: "核对完成前不会再次提交订单，请稍候。",
        tone: "warning",
      });
      await refreshProductAfterConflict(error);
    } else {
      showOrderError(error);

      if (error?.status === 409) {
        await refreshWalletAfterFailure();
      }

      if (error?.status >= 400 && error?.status < 500) {
        // 明确的业务拒绝没有创建订单；下一次尝试属于新的购买操作。
        state.requestKey = newRequestKey();
      }
    }
  } finally {
    state.submitting = false;
    updateSubmitState();
  }
}

function init() {
  dom.productImage.addEventListener("error", () => {
    dom.productImage.hidden = true;
    dom.productImagePlaceholder.hidden = false;
  });
  dom.fatalRetry.addEventListener("click", () => {
    globalThis.location.reload();
  });
  dom.placeOrderButton.addEventListener("click", () => {
    handlePlaceOrder();
  });
  dom.successWalletRetry.addEventListener("click", () => {
    retrySuccessWalletRefresh();
  });

  initMockToolbar();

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
      state.me = withoutTradeAccess(state.me);
      renderTradeNav({ me: state.me, activePage: "" });
      showVerificationGate();
      setView("checkout");
      return;
    }
    showFatalForLoadError(error);
  });
}

init();
