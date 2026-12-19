// 同源 API。传入普通对象或已经序列化的 JSON 均可。
export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    Object.assign(this, { status, code });
  }
}

export async function request(path, { method = "GET", body, query, headers, signal } = {}) {
  const url = new URL(path, location.origin);
  if (url.origin !== location.origin || !url.pathname.startsWith("/api/")) {
    throw new ApiError(0, "INVALID_PATH", "请使用本站 /api/ 地址");
  }
  for (const [key, value] of Object.entries(query || {})) {
    for (const item of [value].flat()) {
      if (item != null && item !== "") url.searchParams.append(key, item);
    }
  }
  const init = {
    method,
    signal,
    credentials: "same-origin",
    cache: "no-store",
    headers: new Headers(headers),
  };
  init.headers.set("Accept", "application/json");
  if (body instanceof Blob) {
    init.headers.set("Content-Type", body.type);
    init.body = body;
  } else if (body !== undefined) {
    init.headers.set("Content-Type", "application/json");
    init.body = typeof body === "string" ? body : JSON.stringify(body);
  }
  let response, payload;
  try {
    response = await fetch(url, init);
    payload = await response.text();
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError(0, "NETWORK_ERROR", "暂时无法连接服务器，请检查网络后重试");
  }
  let data;
  try {
    data = JSON.parse(payload);
  } catch {
    if (response.ok) throw new ApiError(502, "INVALID_RESPONSE", "服务器没有返回 JSON 数据");
  }
  if (!response.ok) {
    throw new ApiError(
      response.status,
      data?.code || "HTTP_ERROR",
      data?.message || "请求失败，状态码 " + response.status,
    );
  }
  return data;
}
