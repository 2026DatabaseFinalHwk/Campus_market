/**
 * 交易页面共用的小工具。这里只做展示格式化与请求标识生成，
 * 不用于计算或保存权威余额。
 */

export const PRODUCT_STATUS_LABELS = Object.freeze({
  on_sale: "在售",
  reserved: "已预订",
  sold: "已售出",
  offline: "已下架",
});

const ORDER_STATUS_LABELS = Object.freeze({
  pending: "待交付",
  completed: "已完成",
  cancelled: "已取消",
});

const PAYMENT_STATUS_LABELS = Object.freeze({
  held: "已冻结",
  settled: "已结算",
  refunded: "已退款",
});

const TRANSACTION_KIND_LABELS = Object.freeze({
  top_up: "管理员充值",
  hold: "下单冻结",
  settle_in: "卖家到账",
  settle_out: "确认收货",
  refund: "取消解冻",
});

/** 将接口返回的金额字符串格式化为带千分位的两位小数展示。 */
export function formatAmount(value) {
  if (value === null || value === undefined || value === "") {
    return "—";
  }

  const text = String(value).trim();
  if (!/^-?\d+(?:\.\d+)?$/.test(text)) {
    return text;
  }

  const negative = text.startsWith("-");
  const unsigned = negative ? text.slice(1) : text;
  const [integerPart, fractionPart = ""] = unsigned.split(".");
  const grouped = integerPart.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const fraction = `${fractionPart}00`.slice(0, 2);

  return `${negative ? "-" : ""}¥${grouped}.${fraction}`;
}

/**
 * 将接口金额字符串转成整数分，仅用于页面展示时的金额比较。
 * 无法解析时返回 null，调用方不应据此做任何账务判断。
 */
export function amountToCents(value) {
  const text = String(value ?? "").trim();
  const match = /^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(text);
  if (!match) {
    return null;
  }
  const cents =
    Number(match[2]) * 100 + Number((match[3] ?? "").padEnd(2, "0"));
  return match[1] ? -cents : cents;
}

/** 给正数金额补上“+”，用于流水变化量的展示。 */
export function formatSignedAmount(value) {
  if (value === null || value === undefined || value === "") {
    return "—";
  }
  const text = String(value).trim();
  const cents = amountToCents(text);
  if (cents === null) {
    return text;
  }
  if (cents === 0) {
    return formatAmount(text);
  }
  if (cents > 0) {
    return `+${formatAmount(text.replace(/^\+/, ""))}`;
  }
  return formatAmount(text);
}

/** 把管理员输入的金额规范为接口要求的两位小数字符串；非法输入返回 null。 */
export function normalizeAmountInput(value) {
  const text = String(value ?? "").trim();
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(text);
  if (!match) {
    return null;
  }
  const integerPart = match[1].replace(/^0+(?=\d)/, "");
  const fractionPart = (match[2] ?? "").padEnd(2, "0");
  return `${integerPart}.${fractionPart}`;
}

/** 按浏览器本地时区显示接口返回的 ISO 时间。 */
export function formatDateTime(value) {
  if (!value) {
    return "—";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return String(value);
  }
  const pad = (part) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate(),
  )} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** 解析路径中的正整数编号。非法值返回 null。 */
export function parsePositiveInteger(raw) {
  if (typeof raw !== "string" || !/^[1-9]\d*$/.test(raw)) {
    return null;
  }
  const value = Number(raw);
  return Number.isSafeInteger(value) ? value : null;
}

/**
 * 为一次新的购买操作生成 request_key。
 * 重试同一操作时应由调用方保存并复用该值，不能每次点击都重新生成。
 */
export function newRequestKey() {
  if (globalThis.crypto?.randomUUID) {
    return globalThis.crypto.randomUUID();
  }

  if (globalThis.crypto?.getRandomValues) {
    const bytes = new Uint8Array(16);
    globalThis.crypto.getRandomValues(bytes);
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0"));
    return [
      hex.slice(0, 4).join(""),
      hex.slice(4, 6).join(""),
      hex.slice(6, 8).join(""),
      hex.slice(8, 10).join(""),
      hex.slice(10, 16).join(""),
    ].join("-");
  }

  const timestamp = Date.now().toString(36);
  const random = Math.random().toString(36).slice(2, 12).padEnd(10, "0");
  return `purchase-${timestamp}-${random}`;
}

export function productStatusLabel(status) {
  return PRODUCT_STATUS_LABELS[status] ?? "状态未知";
}

export function orderStatusLabel(status) {
  return ORDER_STATUS_LABELS[status] ?? status ?? "状态未知";
}

export function paymentStatusLabel(status) {
  return PAYMENT_STATUS_LABELS[status] ?? status ?? "状态未知";
}

export function transactionKindLabel(kind) {
  return TRANSACTION_KIND_LABELS[kind] ?? kind ?? "余额变动";
}

export function formatSellerRating(rating, reviewCount) {
  const count = Number.isFinite(Number(reviewCount)) ? Number(reviewCount) : 0;
  if (rating === null || rating === undefined) {
    return "暂无评价";
  }
  const numericRating = Number(rating);
  if (!Number.isFinite(numericRating) || count === 0) {
    return "暂无评价";
  }
  return `${numericRating.toFixed(1)} 分 · ${count} 条评价`;
}

/** 只允许 http(s) 或站内相对地址作为商品图片，返回可直接赋给 img.src 的值。 */
export function safeImageUrl(rawUrl) {
  if (typeof rawUrl !== "string" || rawUrl.trim() === "") {
    return null;
  }
  try {
    const resolved = new URL(rawUrl, globalThis.location?.href);
    if (resolved.protocol !== "http:" && resolved.protocol !== "https:") {
      return null;
    }
    return resolved.href;
  } catch {
    return null;
  }
}
