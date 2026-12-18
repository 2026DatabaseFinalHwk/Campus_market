import { request } from "../shared/api.js";

export const params = new URLSearchParams(location.search);

// 登录和邮箱核验只接受本项目内的页面路径，避免向外站跳转。
export function safeReturn(raw) {
  if (!raw || !/^\/(?!\/)/.test(raw) || /[\\\x00-\x1f]/.test(raw)) return "/";
  const url = new URL(raw, location.origin);
  if (
    url.origin !== location.origin ||
    url.pathname === location.pathname ||
    !/^\/(index\.html|(market|trade)\/[a-z-]+\.html)?$/.test(url.pathname)
  )
    return "/";
  return url.pathname + url.search + url.hash;
}

export const back = safeReturn(params.get("return_to"));
const preview = ["localhost", "127.0.0.1"].includes(location.hostname);
const mode = params.get("api_mode") || new URL(back, location.origin).searchParams.get("api_mode");
if (preview && ["mock", "live"].includes(mode)) sessionStorage.setItem("market-mode", mode);
export const mock =
  preview &&
  (sessionStorage.getItem("market-mode") || (location.port === "8000" ? "mock" : "live")) ===
    "mock";

export async function api(path, options) {
  if (mock) {
    const { simulate } = await import("../mock/market/data.js");
    return simulate(path, options);
  }
  return request(path, options);
}

export const here = location.pathname + location.search;
export const gate = (page, target = here) =>
  "/market/" + page + ".html?return_to=" + encodeURIComponent(target);
export function tradeLink(page, id) {
  const query = new URLSearchParams();
  if (id) query.set("product_id", id);
  if (!mock) query.set("api_mode", "live");
  return "/trade/" + page + ".html" + (query.size ? "?" + query : "");
}
export function returnAfterAuth() {
  const url = new URL(back, location.origin);
  // B 的未认证/访客预览是强制场景，完成演示后回到普通买家场景。
  if (
    mock &&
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
  if (!user.is_verified) return "待认证";
  return user.verification_method === "sso" ? "在读学生已核验" : "校园邮箱已验证";
}
