import { request } from "../shared/api.js";
import { accountStatus, canTrade } from "../shared/account.js";

export const params = new URLSearchParams(location.search);

// 登录和身份核验只接受本项目内的页面路径，避免向外站跳转。
export function safeReturn(raw) {
  if (!raw || !/^\/(?!\/)/.test(raw) || /[\\\x00-\x1f]/.test(raw)) return "/";
  const url = new URL(raw, location.origin);
  if (
    url.origin !== location.origin ||
    url.pathname === location.pathname ||
    !/^\/(index\.html|market\/(mine|product|edit|favorites|verify|profile|inbox)\.html|trade\/(checkout|order|orders|wallet|admin-recharge|admin-statistics|report|cases|admin)\.html)?$/.test(
      url.pathname,
    )
  )
    return "/";
  return url.pathname + url.search + url.hash;
}

export const back = safeReturn(params.get("return_to"));
const preview = ["localhost", "127.0.0.1"].includes(location.hostname);
const mode = params.get("api_mode") || new URL(back, location.origin).searchParams.get("api_mode");
function resolveMode() {
  if (!preview) return "live";
  try {
    const saved = sessionStorage.getItem("market-mode");
    if (["mock", "live"].includes(mode)) {
      if (saved !== mode) sessionStorage.setItem("market-mode", mode);
      return mode;
    }
    if (["mock", "live"].includes(saved)) return saved;
    return location.port === "8000" ? "mock" : "live";
  } catch {
    // 无法记住模式时停止本地预览，避免下一页把模拟操作发给真实接口。
    return null;
  }
}
const activeMode = resolveMode();
export const mock = activeMode === "mock";

// 仅信任本页从模拟图片库创建的临时地址。接口返回的任意 blob: 地址仍然无效。
const previews = new Map();
if (mock) window.addEventListener("pagehide", () => {
  for (const url of previews.values()) URL.revokeObjectURL(url);
  previews.clear();
});

export async function api(path, options) {
  if (!activeMode) throw Error("无法读取本地预览设置，请允许本站使用浏览器存储后重新加载。");
  if (mock) {
    const { simulate } = await import("../mock/market/data.js");
    return simulate(path, options, previews);
  }
  return request(path, options);
}

export const here = location.pathname + location.search;
export const gate = (page, target = here) =>
  "/market/" + page + ".html?return_to=" + encodeURIComponent(target);

export function needsVerification(pathname) {
  return ["/trade/checkout.html", "/trade/wallet.html"].includes(pathname);
}

// 仅接受无用户名密码的 HTTP(S) 图片或站内路径。编辑时也兼容已有相对路径。
export function imagePath(value) {
  if (mock && previews.has(value)) return previews.get(value);
  if (typeof value !== "string" || !value.trim() || /[\\\x00-\x1f]/.test(value)) return "";
  try {
    const src = value.trim();
    const url = new URL(src, location.origin);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return "";
    if (
      !/^https?:\/\//i.test(src) &&
      (url.origin !== location.origin || /^(\/{2}|[a-z][a-z0-9+.-]*:)/i.test(src))
    )
      return "";
    return url.href;
  } catch {
    return "";
  }
}

export function productId(value) {
  if (!/^[1-9]\d*$/.test(String(value)) || !Number.isSafeInteger(Number(value))) {
    throw Error("商品编号无效");
  }
  return Number(value);
}
export function tradeLink(page, id) {
  const query = new URLSearchParams();
  if (id) query.set("product_id", id);
  if (!mock) query.set("api_mode", "live");
  else if (location.port !== "8000") query.set("api_mode", "mock");
  return "/trade/" + page + ".html" + (query.size ? "?" + query : "");
}
export function returnAfterAuth(user) {
  const url = new URL(back, location.origin);
  if (!canTrade(user) && needsVerification(url.pathname)) {
    location.replace(gate("verify", back));
    return;
  }
  if (!mock && url.pathname.startsWith("/trade/")) url.searchParams.set("api_mode", "live");
  // B 的未认证/访客预览是强制场景，完成演示后回到普通买家场景。
  if (
    mock &&
    user.is_verified &&
    url.pathname.startsWith("/trade/") &&
    ["unverified", "guest"].includes(url.searchParams.get("scenario"))
  ) {
    url.searchParams.delete("scenario");
  }
  location.replace(url.href);
}
export const statusLabel = {
  on_sale: "在售",
  offline: "已下架",
  reserved: "已预订",
  sold: "已售出",
};
export function verification(user) {
  if (user.sysu_sso) return accountStatus(user);
  if (user.is_test_account) return "测试账号";
  if (user.email_registration && user.role === "admin") return "管理员账号";
  if (!user.is_verified) return "待认证";
  if (user.demo_verification) return "已通过演示认证";
  return user.verification_method === "sso" ? "在读学生已核验" : "校园邮箱已验证";
}
