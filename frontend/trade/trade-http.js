import { ApiError } from "./api-error.js";

/**
 * 前端 B 的真实 HTTP 请求封装。
 *
 * 正式联调时由 trade-api.js 调用。它只处理同源 JSON 接口：
 * - 2xx 返回解析后的 JSON；
 * - 非 2xx 读取后端的 code/message，统一抛出 ApiError；
 * - 网络失败转换为 status=0 的 ApiError，页面按网络错误提示。
 *
 * 如果前端 A 的 shared/api.js 合并后提供相同能力的 request()，
 * 可以在 trade-api.js 中替换此模块的调用，页面不需要改动。
 */

const JSON_HEADERS = Object.freeze({ Accept: "application/json" });

export function withQuery(path, params = {}) {
  const url = new URL(path, globalThis.location.origin);
  for (const [key, value] of Object.entries(params)) {
    if (
      value !== undefined &&
      value !== null &&
      value !== "" &&
      !(Array.isArray(value) && value.length === 0)
    ) {
      if (Array.isArray(value)) {
        for (const item of value) {
          url.searchParams.append(key, String(item));
        }
      } else {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return `${url.pathname}${url.search}`;
}

function errorMessageFor(status) {
  if (status === 401) {
    return "请先登录";
  }
  if (status === 403) {
    return "没有权限执行此操作";
  }
  if (status === 404) {
    return "请求的资源不存在";
  }
  if (status === 409) {
    return "操作与当前数据状态冲突";
  }
  if (status === 429) {
    return "操作过于频繁，请稍后再试";
  }
  if (status >= 500) {
    return "服务暂时不可用";
  }
  return "请求失败";
}

export async function requestJson(path, options = {}) {
  const { method = "GET", body, query, headers = {} } = options;
  const target = query ? withQuery(path, query) : path;
  const requestHeaders = { ...JSON_HEADERS, ...headers };
  const init = {
    method,
    credentials: "same-origin",
    cache: "no-store",
    headers: requestHeaders,
  };

  if (body !== undefined) {
    requestHeaders["Content-Type"] = "application/json";
    init.body = typeof body === "string" ? body : JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(target, init);
  } catch {
    throw new ApiError(
      0,
      "NETWORK_ERROR",
      "无法连接服务器，请检查网络或服务是否启动",
    );
  }

  let text = "";
  try {
    text = await response.text();
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "读取服务器响应失败");
  }

  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const code =
      data && typeof data === "object" && typeof data.code === "string"
        ? data.code
        : "HTTP_ERROR";
    const message =
      data &&
      typeof data === "object" &&
      typeof data.message === "string" &&
      data.message.trim()
        ? data.message
        : errorMessageFor(response.status);
    throw new ApiError(response.status, code, message);
  }

  if (text && data === null) {
    throw new ApiError(
      502,
      "INVALID_RESPONSE",
      "服务器返回了无法识别的响应",
    );
  }

  return data;
}
