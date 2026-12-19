import { progressLabel } from "./order-progress.js";
import { requestJson } from "./trade-http.js";
import { IS_MOCK } from "./trade-api.js";
import { mountMessages } from "./messages.js";
import {
  cancelOrder,
  completeOrder,
  createReview,
  getMe,
  getOrder,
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
  formatAmount,
  formatDateTime,
  orderStatusLabel,
  parsePositiveInteger,
  paymentStatusLabel,
} from "./trade-utils.js";

const params = new URLSearchParams(globalThis.location.search);
const orderId = parsePositiveInteger(params.get("order_id"));
const sideHint = ["buyer", "seller"].includes(params.get("side"))
  ? params.get("side")
  : null;

const dom = {
  loading: document.getElementById("order-loading"),
  fatal: document.getElementById("order-fatal"),
  fatalTitle: document.getElementById("order-fatal-title"),
  fatalMessage: document.getElementById("order-fatal-message"),
  fatalPrimary: document.getElementById("order-fatal-primary"),
  fatalSecondary: document.getElementById("order-fatal-secondary"),
  fatalRetry: document.getElementById("order-fatal-retry"),
  view: document.getElementById("order-view"),
  orderId: document.getElementById("order-id"),
  productTitle: document.getElementById("order-product-title"),
  productTag: document.getElementById("order-tag"),
  statusPill: document.getElementById("order-status-pill"),
  price: document.getElementById("order-price"),
  paymentPill: document.getElementById("order-payment-pill"),
  back: document.getElementById("order-back"),
  timeline: document.getElementById("order-timeline"),
  campus: document.getElementById("order-campus"),
  meetup: document.getElementById("order-meetup"),
  category: document.getElementById("order-category"),
  note: document.getElementById("order-snapshot-note"),
  deadline: document.getElementById("order-deadline"),
  dispute: document.getElementById("dispute"),
  disputeHeading: document.getElementById("dispute-heading"),
  disputeEntry: document.getElementById("dispute-entry"),
  disputeDetails: document.getElementById("dispute-details"),
  disputeForm: document.getElementById("dispute-form"),
  disputeReason: document.getElementById("dispute-reason"),
  disputeFeedback: document.getElementById("dispute-feedback"),
  productId: document.getElementById("order-product-id"),
  buyer: document.getElementById("order-buyer"),
  seller: document.getElementById("order-seller"),
  paymentNote: document.getElementById("order-payment-note"),
  reviewSection: document.getElementById("review-section"),
  reviewBody: document.getElementById("review-body"),
  actionTitle: document.getElementById("order-action-title"),
  actionText: document.getElementById("order-action-text"),
  actionButtons: document.getElementById("order-action-buttons"),
  flash: document.getElementById("order-flash"),
  flashTitle: document.getElementById("order-flash-title"),
  flashMessage: document.getElementById("order-flash-message"),
  flashRetry: document.getElementById("order-flash-retry"),
  walletBlock: document.getElementById("order-wallet-block"),
  walletAvailable: document.getElementById("order-wallet-available"),
  walletFrozen: document.getElementById("order-wallet-frozen"),
  walletNote: document.getElementById("order-wallet-note"),
  walletError: document.getElementById("order-wallet-error"),
  walletLink: document.getElementById("order-wallet-link"),
  confirmDialog: document.getElementById("confirm-dialog"),
  confirmEyebrow: document.getElementById("confirm-dialog-eyebrow"),
  confirmTitle: document.getElementById("confirm-dialog-title"),
  confirmMessage: document.getElementById("confirm-dialog-message"),
  confirmCancel: document.getElementById("confirm-dialog-cancel"),
  confirmOk: document.getElementById("confirm-dialog-ok"),
};

const state = {
  me: null,
  order: null,
  wallet: null,
  walletStatus: "loading",
  walletError: "",
  walletRequestId: 0,
  actionBusy: false,
  actionFlash: null,
  reviewFlash: null,
};

let dialogResolver = null;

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

function isVerificationRequired(error) {
  return (
    error?.status === 403 &&
    error?.code === "STUDENT_VERIFICATION_REQUIRED"
  );
}

function showPageError(error) {
  if (error?.status === 401) {
    state.me = null;
    renderTradeNav({ me: null, activePage: "orders" });
    showFatal({
      title: "请先登录",
      message: "登录后才能查看订单详情。",
      primaryHref: loginUrl(),
      primaryLabel: "去登录",
    });
    return;
  }

  if (isVerificationRequired(error)) {
    showFatal({
      title: "需要完成校园认证",
      message: error.message || "完成校园邮箱认证后才能查看订单。",
      primaryHref: verifyUrl(),
      primaryLabel: "去完成认证",
      secondary: {
        href: tradeUrl("/trade/orders.html"),
        label: "返回我的订单",
      },
    });
    return;
  }

  if (error?.status === 404) {
    showFatal({
      title: "订单不存在",
      message: "没有找到这个订单，可能编号有误或数据已更新。",
      primaryHref: tradeUrl("/trade/orders.html"),
      primaryLabel: "返回我的订单",
    });
    return;
  }

  if (error?.status === 403) {
    showFatal({
      title: "无法查看这个订单",
      message: error.message || "只能查看自己参与的订单。",
      primaryHref: tradeUrl("/trade/orders.html"),
      primaryLabel: "返回我的订单",
    });
    return;
  }

  if (error?.status === 0) {
    showFatal({
      title: "无法读取订单",
      message: "请检查网络或本地预览服务后重试。",
      primaryHref: tradeUrl("/trade/orders.html"),
      primaryLabel: "返回我的订单",
      retry: true,
    });
    return;
  }

  showFatal({
    title: "订单加载失败",
    message: "暂时无法读取订单，请稍后重试。",
    primaryHref: tradeUrl("/trade/orders.html"),
    primaryLabel: "返回我的订单",
    retry: true,
  });
}

function currentRole() {
  const order = state.order;
  const me = state.me;
  if (!order || !me) {
    return null;
  }

  const meId = Number(me.user_id);
  const buyerId = order.buyer_id;
  const sellerId = order.seller_id;

  if (
    buyerId !== null &&
    buyerId !== undefined &&
    Number.isFinite(Number(buyerId)) &&
    Number(buyerId) === meId
  ) {
    return "buyer";
  }
  if (
    sellerId !== null &&
    sellerId !== undefined &&
    Number.isFinite(Number(sellerId)) &&
    Number(sellerId) === meId
  ) {
    return "seller";
  }

  if (
    (buyerId === undefined || buyerId === null) &&
    (sellerId === undefined || sellerId === null)
  ) {
    return sideHint;
  }
  return null;
}

function isBuyer() {
  return currentRole() === "buyer";
}

function isSeller() {
  return currentRole() === "seller";
}

function personLabel(name, own) {
  return (name || "未设置昵称") + (own ? "（我）" : "");
}

function renderTimeline(order) {
  const actors = { buyer: "买家", seller: "卖家", admin: "管理员", system: "系统" };
  const actions = { pending: "提交订单", completed: "确认收货", cancelled: "取消订单" };
  // 模拟数据和部分历史订单只有时间字段，缺失的操作人不做推测。
  const events = [...(order.timeline || [])];
  if (!events.length || events[0].status !== "pending") {
    events.unshift({ status: "pending", changed_at: order.created_at });
  }
  if (events.at(-1).status !== order.status) {
    events.push({
      status: order.status,
      changed_at: order.completed_at || order.cancelled_at,
    });
  }

  if (order.dispute) {
    const dispute = order.dispute;
    // 只受理待交付交易，所以申请与裁定都排在提交和最终结算之间。
    events.splice(1, 0, {
      status: "disputed", actor_role: dispute.reporter_role,
      changed_at: dispute.created_at, label: "申请介入",
    });
    if (dispute.resolved_at) {
      events.splice(2, 0, {
        status: "resolved", actor_role: "admin", changed_at: dispute.resolved_at,
        label: dispute.action === "refund" ? "同意退款" : "恢复交易",
      });
    }
  }
  dom.timeline.replaceChildren();
  for (const event of events) {
    const item = createElement("li", "order-event");
    item.dataset.status = event.status;
    const actor = actors[event.actor_role] || "";
    const action = event.actor_role === "system" && event.status === "cancelled"
      ? "超时取消订单" : event.label || actions[event.status] || orderStatusLabel(event.status);
    const label = createElement("span", "order-event__label", actor + action);
    item.append(label);
    if (event.changed_at) {
      const date = createElement("time", "order-event__time", formatDateTime(event.changed_at));
      date.dateTime = event.changed_at;
      item.append(date);
    }
    dom.timeline.append(item);
  }
  dom.timeline.lastElementChild.setAttribute("aria-current", "step");
}

function setPill(element, status, label) {
  element.className = `status-pill status-pill--${status}`;
  element.textContent = label;
}

function renderSummary() {
  const order = state.order;
  if (!order) {
    return;
  }

  document.title = `订单 #${order.order_id} · Campus_market`;

  dom.orderId.textContent = String(order.order_id ?? "—");
  dom.productTitle.textContent = order.product_title || "订单商品";
  if (order.product_tag_snapshot) {
    dom.productTag.textContent = order.product_tag_snapshot;
    dom.productTag.hidden = false;
  } else {
    dom.productTag.hidden = true;
  }

  setPill(
    dom.statusPill,
    order.status,
    progressLabel(order),
  );
  dom.price.textContent = formatAmount(order.deal_price);
  setPill(
    dom.paymentPill,
    order.payment_status,
    paymentStatusLabel(order.payment_status),
  );

  dom.back.href = tradeUrl("/trade/orders.html", {
    side: currentRole() || sideHint,
    status: params.get("status"),
    page: parsePositiveInteger(params.get("page")),
  });
  dom.campus.textContent = order.campus || "未标注";
  dom.category.textContent = order.category_name || "未标注";
  dom.meetup.textContent = order.meetup_location || "双方协商";
  dom.note.textContent = order.category_snapshot && order.meetup_snapshot
    ? "商品标题、标签、成交价和面交资料取自交易快照，具体交付时间和地点请双方确认。"
    : "标题、标签和成交价取自交易快照。未保存的分类或面交信息参考当前商品资料。";
  renderTimeline(order);
  dom.productId.textContent =
    order.product_id !== null && order.product_id !== undefined
      ? String(order.product_id)
      : "—";
  dom.buyer.textContent = personLabel(order.buyer_nickname, isBuyer());
  dom.seller.textContent = personLabel(order.seller_nickname, isSeller());

  if (order.dispute?.status === "open") {
    dom.paymentNote.textContent = "争议处理中，款项暂时冻结。暂停确认收货和取消订单。";
  } else if (order.expiry_due) {
    dom.paymentNote.textContent = "已超过交付期限。系统将取消订单，退回冻结款项。";
  } else if (order.status === "pending" && order.payment_status === "held") {
    dom.paymentNote.textContent =
      "款项已冻结。买家确认收货后卖家到账，确认前取消则退回买家钱包。";
  } else if (
    order.status === "completed" &&
    order.payment_status === "settled"
  ) {
    dom.paymentNote.textContent = "冻结款项已结算给卖家。";
  } else if (
    order.status === "cancelled" &&
    order.payment_status === "refunded"
  ) {
    dom.paymentNote.textContent = "冻结款项已解冻，退回买家可用余额。";
  } else {
    dom.paymentNote.textContent = "暂无支付记录。";
  }
}

function updateFlash() {
  const flash = state.actionFlash;
  if (!flash) {
    dom.flash.hidden = true;
    dom.flashRetry.hidden = true;
    return;
  }

  dom.flash.className = `inline-alert inline-alert--${flash.tone}`;
  dom.flash.hidden = false;
  dom.flashTitle.textContent = flash.title;
  dom.flashMessage.textContent = flash.message;
  dom.flashRetry.hidden = !flash.retry;
  if (flash.retry) {
    dom.flashRetry.href =
      globalThis.location.pathname + globalThis.location.search;
    dom.flashRetry.textContent = flash.retryLabel || "刷新订单状态";
  }
}

function makeActionButton(label, className, handler) {
  const button = createElement("button", `button ${className} button--block`, label);
  button.type = "button";
  button.disabled = state.actionBusy;
  button.addEventListener("click", handler);
  return button;
}

function renderActionCard() {
  const order = state.order;
  if (!order) {
    return;
  }

  const role = currentRole();
  const amount = formatAmount(order.deal_price);
  dom.actionButtons.replaceChildren();

  const disputed = order.dispute?.status === "open";
  dom.deadline.hidden = disputed || order.expiry_due || order.status !== "pending" || !order.expires_at;
  if (!dom.deadline.hidden) {
    dom.deadline.textContent = `请于 ${formatDateTime(order.expires_at)} 前完成面交并确认收货。超时将自动取消，冻结款项退回买家。`;
  }
  if (disputed) {
    dom.actionTitle.textContent = "等待管理员处理";
    dom.actionText.textContent = "交付倒计时已暂停。双方仍可在面交留言中沟通，请等待处理结果。";
    dom.actionButtons.append(makeActionButton("刷新处理结果", "button--ghost", initializeAfterMe));
  } else if (order.expiry_due) {
    dom.actionTitle.textContent = "等待系统退款";
    dom.actionText.textContent = "订单已超时，请勿继续交付。退款完成后可在钱包查看明细。";
    dom.actionButtons.append(makeActionButton("刷新订单状态", "button--ghost", initializeAfterMe));
  } else if (order.status === "pending") {
    if (role === "buyer") {
      dom.actionTitle.textContent = "等待线下交付";
      dom.actionText.textContent =
        `请与卖家${order.seller_nickname || ""}约好时间和地点。当面核对商品和成色，验收无误再确认收货。确认前可取消订单。`;
      dom.actionButtons.append(
        makeActionButton("确认收货", "button--primary", handleComplete),
        makeActionButton("取消订单", "button--danger-ghost", handleCancel),
      );
    } else if (role === "seller") {
      dom.actionTitle.textContent = "等待买家确认收货";
      dom.actionText.textContent =
        `请与买家${order.buyer_nickname || ""}约好时间和地点。交付后提醒买家当面验收并确认收货，款项随即到账。`;
      dom.actionButtons.append(
        makeActionButton("取消订单", "button--danger-ghost", handleCancel),
      );
    } else {
      dom.actionTitle.textContent = "订单待交付";
      dom.actionText.textContent =
        "当前账号不是该订单的买家或卖家，不能在这里操作这笔订单。";
    }
  } else if (order.status === "completed") {
    dom.actionTitle.textContent = "交易已完成";
    dom.actionText.textContent =
      role === "buyer"
        ? order.reviewed
          ? "你已经评价了这笔交易，可在下方查看评价内容。"
          : "买家确认收货后可以评价卖家，每笔订单只能评价一次。"
        : "买家已经确认收货，冻结款项已结算，交易完成。";
    if (role === "buyer" && order.reviewed !== true) {
      const button = createElement("button", "button button--ghost button--block", "写评价");
      button.type = "button";
      button.addEventListener("click", () => {
        dom.reviewSection.hidden = false;
        dom.reviewSection.scrollIntoView({ block: "start", behavior: "smooth" });
      });
      dom.actionButtons.append(button);
    }
  } else if (order.status === "cancelled") {
    dom.actionTitle.textContent = "订单已取消";
    dom.actionText.textContent =
      role === "buyer"
        ? `冻结的 ${amount} 已退回可用余额。若仍想购买，请回集市查看商品状态。`
        : "无需继续交付。买家冻结的款项已解冻，可在我的发布中查看商品状态。";
  } else {
    dom.actionTitle.textContent = "订单状态待确认";
    dom.actionText.textContent = "当前状态无法执行订单操作，请刷新后重试。";
  }

  updateFlash();
}

function appendReviewFlash(container) {
  if (!state.reviewFlash) {
    return;
  }
  const flash = createElement(
    "div",
    `inline-alert inline-alert--${state.reviewFlash.tone}`,
  );
  flash.role = "status";
  const title = createElement("strong", "", state.reviewFlash.title);
  const message = createElement("p", "", state.reviewFlash.message);
  flash.append(title, message);
  container.append(flash);
}

function starsText(rating) {
  const value = Number(rating);
  if (!Number.isInteger(value) || value < 1 || value > 5) {
    return "暂无评分";
  }
  return `${"★".repeat(value)}${"☆".repeat(5 - value)}`;
}

function renderReviewSummary(review) {
  const role = currentRole();
  const header = createElement("div", "review-header");
  header.append(
    createElement(
      "p",
      "eyebrow",
      role === "buyer" ? "我的评价" : "买家评价",
    ),
    createElement("h2", "", role === "buyer" ? "这次交易的评价" : "买家对这笔订单的评价"),
  );

  const stars = createElement("div", "review-stars", starsText(review.rating));
  stars.setAttribute("aria-label", `评分 ${review.rating} 星`);

  const meta = createElement(
    "p",
    "review-meta",
    review.created_at ? `提交于 ${formatDateTime(review.created_at)}` : "",
  );

  const content = createElement(
    "p",
    "review-content",
    review.content ? review.content : "买家没有填写文字评价。",
  );

  dom.reviewBody.append(header, stars, meta, content);
}

function setRatingLabels(labels, value) {
  for (const label of labels) {
    label.classList.toggle(
      "is-active",
      Number(label.dataset.value) <= value,
    );
  }
}

function renderReviewForm() {
  const header = createElement("div", "review-header");
  header.append(
    createElement("p", "eyebrow", "交易评价"),
    createElement("h2", "", "评价本次交易"),
    createElement(
      "p",
      "review-lead",
      "评分会进入卖家的平均星级。每笔订单只能评价一次，文字内容选填。",
    ),
  );
  dom.reviewBody.append(header);

  const form = createElement("form", "review-form form-stack");
  form.noValidate = true;

  const ratingField = createElement("fieldset", "rating-field");
  ratingField.append(createElement("legend", "form-label", "评分"));
  const ratingChoices = createElement("div", "rating-choices");
  ratingChoices.setAttribute("role", "group");
  ratingChoices.setAttribute("aria-label", "1 到 5 星");

  for (let value = 1; value <= 5; value += 1) {
    const label = createElement("label", "rating-choice");
    label.dataset.value = String(value);

    const input = createElement("input", "sr-only");
    input.type = "radio";
    input.name = "rating";
    input.value = String(value);
    input.setAttribute("aria-label", `${value} 星`);

    const star = createElement("span", "rating-star", "★");
    star.setAttribute("aria-hidden", "true");
    label.append(input, star);
    ratingChoices.append(label);
  }
  ratingField.append(ratingChoices);

  const contentField = createElement("div", "form-field");
  const contentId = "review-content-input";
  const contentLabel = createElement("label", "", "评价内容（选填）");
  contentLabel.htmlFor = contentId;
  const textarea = createElement("textarea", "text-area");
  textarea.id = contentId;
  textarea.name = "content";
  textarea.rows = 4;
  textarea.placeholder = "说说商品成色、交付过程或与卖家的沟通体验。";
  contentField.append(contentLabel, textarea);

  const error = createElement("p", "form-message");
  error.hidden = true;

  const submit = createElement("button", "button button--primary", "提交评价");
  submit.type = "submit";
  submit.disabled = true;

  const labels = [...ratingChoices.querySelectorAll(".rating-choice")];
  const updateSelection = () => {
    const selected = Number(
      ratingChoices.querySelector('input[name="rating"]:checked')?.value ??
        0,
    );
    setRatingLabels(labels, selected);
    submit.disabled = !selected;
  };
  for (const label of labels) {
    label
      .querySelector('input[name="rating"]')
      .addEventListener("change", updateSelection);
  }

  form.append(ratingField, contentField, error, submit);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const selected = Number(
      ratingChoices.querySelector('input[name="rating"]:checked')?.value ??
        0,
    );
    if (!Number.isInteger(selected) || selected < 1 || selected > 5) {
      error.textContent = "请先选择 1 到 5 星的评分。";
      error.hidden = false;
      return;
    }

    error.hidden = true;
    const content = textarea.value.trim();
    const controls = [
      ...ratingChoices.querySelectorAll("input"),
      textarea,
      submit,
    ];
    for (const control of controls) {
      control.disabled = true;
    }
    submit.textContent = "提交中…";

    try {
      await createReview({
        order_id: orderId,
        rating: selected,
        content,
      });

      const localReview = {
        rating: selected,
        content: content || null,
        created_at: new Date().toISOString(),
      };

      try {
        const freshOrder = await getOrder(orderId);
        state.order = {
          ...freshOrder,
          reviewed: true,
          review: freshOrder.review || localReview,
        };
      } catch {
        state.order = {
          ...state.order,
          reviewed: true,
          review: state.order.review || localReview,
        };
      }

      state.actionFlash = null;
      state.reviewFlash = {
        tone: "success",
        title: "评价已提交",
        message: "感谢你的反馈，订单状态已刷新。",
      };
      renderOrderView();
    } catch (reviewError) {
      if (
        reviewError?.status === 409 &&
        reviewError?.code === "ALREADY_REVIEWED"
      ) {
        state.order = {
          ...state.order,
          reviewed: true,
          review: state.order.review || null,
        };
        try {
          const freshOrder = await getOrder(orderId);
          state.order = {
            ...freshOrder,
            reviewed: true,
            review: freshOrder.review || null,
          };
        } catch {
          // 保留本地“已评价”状态，避免重复提交。
        }
        state.actionFlash = null;
        state.reviewFlash = {
          tone: "warning",
          title: "该订单已经评价过",
          message: "已为你刷新订单状态，每笔订单只能评价一次。",
        };
        renderOrderView();
        return;
      }

      if (reviewError?.status === 409) {
        let freshOrder = null;
        try {
          freshOrder = await getOrder(orderId);
        } catch {
          // 重新读取失败时保留当前表单，并显示原始错误。
        }

        if (freshOrder) {
          state.order = freshOrder;
          const hasReview = Boolean(
            freshOrder.review &&
              Number.isInteger(freshOrder.review.rating),
          );

          if (freshOrder.reviewed === true || hasReview) {
            state.actionFlash = null;
            state.reviewFlash = {
              tone: "warning",
              title: "该订单已经评价过",
              message: "已为你刷新订单状态，每笔订单只能评价一次。",
            };
            renderOrderView();
            return;
          }

          if (freshOrder.status !== "completed") {
            state.reviewFlash = null;
            state.actionFlash = {
              tone: "warning",
              title: "订单状态已更新",
              message: `订单当前为“${orderStatusLabel(
                freshOrder.status,
              )}”，暂时不能评价。`,
            };
            renderOrderView();
            return;
          }
        }

        for (const control of controls) {
          control.disabled = false;
        }
        submit.disabled = false;
        submit.textContent = "提交评价";
        error.textContent = freshOrder
          ? `${reviewError?.message || "评价提交失败，请稍后重试。"} 已重新读取订单状态，请核对后重试。`
          : `${reviewError?.message || "评价提交失败，请稍后重试。"} 重新读取订单状态失败，请稍后刷新页面。`;
        error.hidden = false;
        return;
      }

      for (const control of controls) {
        control.disabled = false;
      }
      submit.disabled = false;
      submit.textContent = "提交评价";
      error.textContent =
        reviewError?.message || "评价提交失败，请稍后重试。";
      error.hidden = false;
    }
  });

  dom.reviewBody.append(form);
  updateSelection();
}

function renderReviewSection() {
  const order = state.order;
  if (!order) {
    return;
  }

  dom.reviewBody.replaceChildren();
  if (order.status !== "completed") {
    dom.reviewSection.hidden = true;
    state.reviewFlash = null;
    return;
  }

  const role = currentRole();
  const hasReview = Boolean(order.review && Number.isInteger(order.review.rating));

  if (!(role === "buyer" && !order.reviewed && !hasReview)) {
    dom.reviewSection.hidden = false;
    appendReviewFlash(dom.reviewBody);
  } else {
    dom.reviewSection.hidden = false;
  }

  if (hasReview) {
    renderReviewSummary(order.review);
    return;
  }

  if (order.reviewed === true) {
    const header = createElement("div", "review-header");
    header.append(
      createElement("p", "eyebrow", role === "buyer" ? "我的评价" : "买家评价"),
      createElement("h2", "", "该订单已评价"),
      createElement(
        "p",
        "review-lead",
        "当前接口没有返回评价内容，因此这里只展示已评价状态。",
      ),
    );
    dom.reviewBody.append(header);
    return;
  }

  if (role === "buyer") {
    renderReviewForm();
    return;
  }

  const header = createElement("div", "review-header");
  header.append(
    createElement("p", "eyebrow", "评价"),
    createElement("h2", "", "买家尚未评价"),
    createElement(
      "p",
      "review-lead",
      "订单完成后，买家可以对本次交易进行评价。",
    ),
  );
  dom.reviewBody.append(header);
}

function renderWallet() {
  dom.walletLink.href = tradeUrl("/trade/wallet.html");
  dom.walletError.hidden = true;
  dom.walletError.textContent = "";

  if (state.walletStatus === "verification") {
    dom.walletBlock.hidden = true;
    dom.walletNote.hidden = false;
    dom.walletAvailable.textContent = "—";
    dom.walletFrozen.textContent = "—";
    return;
  }

  if (state.walletStatus === "error") {
    dom.walletBlock.hidden = true;
    dom.walletNote.hidden = true;
    dom.walletError.textContent =
      state.walletError || "余额暂时无法读取，请稍后重试。";
    dom.walletError.hidden = false;
    return;
  }

  dom.walletNote.hidden = true;
  dom.walletBlock.hidden = false;
  if (state.walletStatus === "loading" && !state.wallet) {
    dom.walletAvailable.textContent = "读取中…";
    dom.walletFrozen.textContent = "读取中…";
    return;
  }

  dom.walletAvailable.textContent = state.wallet
    ? formatAmount(state.wallet.available_balance)
    : "—";
  dom.walletFrozen.textContent = state.wallet
    ? formatAmount(state.wallet.frozen_balance)
    : "—";
}

async function loadWallet() {
  const requestId = ++state.walletRequestId;

  if (!state.me) {
    return;
  }

  if (!state.me.is_verified) {
    state.wallet = null;
    state.walletStatus = "verification";
    state.walletError = "";
    renderWallet();
    return;
  }

  if (!state.wallet) {
    state.walletStatus = "loading";
    renderWallet();
  }

  try {
    const wallet = await getWallet();
    if (requestId !== state.walletRequestId) {
      return;
    }
    state.wallet = wallet;
    state.walletStatus = "ready";
    state.walletError = "";
  } catch (error) {
    if (requestId !== state.walletRequestId) {
      return;
    }
    state.wallet = null;
    if (isVerificationRequired(error)) {
      state.me = { ...state.me, is_verified: false };
      state.walletStatus = "verification";
      state.walletError = "";
      renderTradeNav({ me: state.me, activePage: "orders" });
    } else {
      state.walletStatus = "error";
      state.walletError =
        error?.status === 401
          ? "登录状态已失效，请重新登录后查看余额。"
          : "余额暂时无法读取，请稍后重试。";
    }
  }
  renderWallet();
}

function renderDispute(order) {
  const dispute = order.dispute;
  dom.dispute.hidden = IS_MOCK || order.expiry_due || (!dispute && (order.status !== "pending" || order.payment_status !== "held"));
  dom.disputeEntry.hidden = Boolean(dispute);
  dom.disputeDetails.replaceChildren();
  if (!dispute) return;
  dom.disputeHeading.textContent = dispute.status === "open" ? "争议处理中" : "争议已处理";
  const role = dispute.reporter_role === "buyer" ? "买家" : "卖家";
  dom.disputeDetails.append(
    createElement("strong", "", role + "提出的争议"),
    createElement("p", "", dispute.reason),
  );
  if (dispute.resolution) {
    dom.disputeDetails.append(
      createElement("strong", "", dispute.action === "refund" ? "管理员同意退款" : "管理员恢复交易"),
      createElement("p", "", dispute.resolution),
    );
  }
}

async function submitDispute(event) {
  event.preventDefault();
  if (state.actionBusy) return;
  const reason = dom.disputeReason.value.trim();
  if (!reason) {
    dom.disputeFeedback.textContent = "请填写争议原因。";
    return;
  }
  state.actionBusy = true;
  const submit = dom.disputeForm.querySelector("button");
  submit.disabled = true;
  dom.disputeFeedback.textContent = "正在提交…";
  renderActionCard();
  try {
    await requestJson(`/api/orders/${orderId}/disputes`, { method: "POST", body: { reason } });
    dom.disputeForm.reset();
    dom.disputeFeedback.textContent = "";
    await initializeAfterMe();
  } catch (error) {
    dom.disputeFeedback.textContent = error.message || "提交失败，请刷新订单后重试。";
    if (error.status === 409) await initializeAfterMe();
  } finally {
    state.actionBusy = false;
    submit.disabled = false;
    renderActionCard();
  }
}

function renderOrderView() {
  renderDispute(state.order);
  renderSummary();
  mountMessages(state.order);
  renderActionCard();
  renderReviewSection();
  renderWallet();
}

async function refreshAfterAction() {
  try {
    const freshOrder = await getOrder(orderId);
    state.order = freshOrder;
  } catch {
    // 操作已经返回成功，刷新失败时保留本地状态，不覆盖成功提示。
  }
  await loadWallet();
}

function askConfirm({ eyebrow, title, message, confirmLabel, tone = "primary" }) {
  if (
    !dom.confirmDialog ||
    typeof dom.confirmDialog.showModal !== "function"
  ) {
    return Promise.resolve(globalThis.confirm(`${title}\n\n${message}`));
  }
  if (dialogResolver) {
    return Promise.resolve(false);
  }

  dom.confirmEyebrow.textContent = eyebrow || "请确认";
  dom.confirmTitle.textContent = title;
  dom.confirmMessage.textContent = message;
  dom.confirmOk.textContent = confirmLabel || "确认";
  dom.confirmOk.classList.toggle("button--danger", tone === "danger");
  dom.confirmOk.classList.toggle("button--primary", tone !== "danger");
  dom.confirmDialog.returnValue = "";

  return new Promise((resolve) => {
    dialogResolver = resolve;
    dom.confirmDialog.showModal();
  });
}

function closeConfirm(confirmed) {
  if (!dialogResolver) {
    return;
  }
  dom.confirmDialog.close(confirmed ? "confirm" : "cancel");
}

function isUncertainActionError(error) {
  return (
    error?.status === 0 ||
    (typeof error?.status === "number" && error.status >= 500)
  );
}

function successFlashForAction(isComplete) {
  return {
    tone: "success",
    title: isComplete ? "确认收货成功" : "订单已取消",
    message: isComplete
      ? "冻结款项已结算给卖家，订单状态已刷新。"
      : isBuyer()
        ? "冻结款项已解冻回你的可用余额，商品已恢复在售。"
        : "买家冻结的款项已解冻，订单状态已刷新。",
  };
}

async function reconcileUncertainAction(isComplete) {
  const actionLabel = isComplete ? "确认收货" : "取消订单";
  state.actionFlash = {
    tone: "warning",
    title: "操作结果待确认",
    message: `没有收到${actionLabel}的明确结果，正在重新查询订单状态…`,
  };
  renderActionCard();

  let freshOrder;
  try {
    freshOrder = await getOrder(orderId);
  } catch {
    state.actionFlash = {
      tone: "warning",
      title: "操作结果待确认",
      message: `重新查询订单状态失败。${actionLabel}可能已经生效，请刷新页面确认，避免重复操作。`,
      retry: true,
    };
    await loadWallet();
    return;
  }

  state.order = freshOrder;
  const expectedStatus = isComplete ? "completed" : "cancelled";
  if (freshOrder.status === expectedStatus) {
    state.actionFlash = successFlashForAction(isComplete);
  } else {
    state.actionFlash = {
      tone: "warning",
      title: "操作尚未生效",
      message: `重新查询后，订单当前状态为“${orderStatusLabel(
        freshOrder.status,
      )}”。${actionLabel}未生效，请核对后重试。`,
    };
  }

  await loadWallet();
}

async function performOrderAction(kind) {
  if (state.actionBusy) {
    return;
  }

  const order = state.order;
  const amount = formatAmount(order.deal_price);
  const isComplete = kind === "complete";
  const confirmed = await askConfirm(
    isComplete
      ? {
          eyebrow: "确认收货",
          title: "确认已经收到商品？",
          message: `确认后，冻结的 ${amount} 将结算给卖家，订单不能再取消。`,
          confirmLabel: "确认收货",
        }
      : {
          eyebrow: "取消订单",
          title: "确定要取消这笔订单吗？",
          message: isBuyer()
            ? `取消后，冻结的 ${amount} 会解冻回你的可用余额，商品恢复在售。`
            : "取消后，买家冻结的款项会解冻，商品恢复在售。",
          confirmLabel: "确认取消",
          tone: "danger",
        },
  );
  if (!confirmed) {
    return;
  }

  state.actionBusy = true;
  state.actionFlash = null;
  renderActionCard();

  try {
    const result = isComplete
      ? await completeOrder(orderId)
      : await cancelOrder(orderId);

    objectAssignOrder({
      status: isComplete ? "completed" : "cancelled",
      payment_status: result.payment_status,
      ...(isComplete
        ? { completed_at: new Date().toISOString(), cancelled_at: null }
        : { cancelled_at: new Date().toISOString(), completed_at: null }),
    });

    state.actionFlash = successFlashForAction(isComplete);
    await refreshAfterAction();
  } catch (error) {
    if (error?.status === 401) {
      showPageError(error);
      return;
    }

    if (isUncertainActionError(error)) {
      await reconcileUncertainAction(isComplete);
      return;
    }

    state.actionFlash = {
      tone: "danger",
      title: isComplete ? "确认收货失败" : "取消订单失败",
      message:
        error?.message ||
        "操作暂时失败，请稍后重试。确认与取消都可以重复提交，不会重复扣款或退款。",
    };

    if (error?.status === 409) {
      await refreshAfterAction();
    }
  } finally {
    state.actionBusy = false;
    renderOrderView();
  }
}

function objectAssignOrder(patch) {
  state.order = { ...state.order, ...patch };
}

function handleComplete() {
  return performOrderAction("complete");
}

function handleCancel() {
  return performOrderAction("cancel");
}

function bindEvents() {
  dom.disputeForm.addEventListener("submit", submitDispute);
  dom.fatalRetry.addEventListener("click", () => {
    globalThis.location.reload();
  });

  dom.confirmCancel.addEventListener("click", () => closeConfirm(false));
  dom.confirmOk.addEventListener("click", () => closeConfirm(true));
  dom.confirmDialog.addEventListener("close", () => {
    const resolver = dialogResolver;
    dialogResolver = null;
    if (resolver) {
      resolver(dom.confirmDialog.returnValue === "confirm");
    }
  });

  globalThis.addEventListener("pageshow", (event) => {
    if (event.persisted && state.me) {
      initializeAfterMe();
    }
  });
}

async function initializeAfterMe() {
  try {
    const [meResult, orderResult] = await Promise.allSettled([
      getMe(),
      getOrder(orderId),
    ]);

    if (meResult.status === "rejected") {
      throw meResult.reason;
    }

    state.me = meResult.value;
    renderTradeNav({ me: state.me, activePage: "orders" });

    if (orderResult.status === "rejected") {
      throw orderResult.reason;
    }

    state.order = orderResult.value;
    state.actionFlash = null;
    renderOrderView();
    setView("view");
    loadWallet();
  } catch (error) {
    showPageError(error);
  }
}

function initialize() {
  initMockToolbar();
  bindEvents();
  dom.walletLink.href = tradeUrl("/trade/wallet.html");

  if (!orderId) {
    showFatal({
      title: "缺少订单编号",
      message: "请从“我的订单”进入订单详情，链接中应包含 order_id。",
      primaryHref: tradeUrl("/trade/orders.html"),
      primaryLabel: "返回我的订单",
    });
    return;
  }

  initializeAfterMe();
}

initialize();
