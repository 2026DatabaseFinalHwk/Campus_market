// 全站共用一份未读提醒。切换页面、重新渲染导航或退出登录时停止旧的轮询。
let previous;
export function watchUnread(link) {
  previous?.();
  if (!link) return;
  const badge = document.createElement("span");
  badge.className = "cm-unread";
  badge.hidden = true;
  badge.setAttribute("aria-live", "polite");
  link.append(badge);
  let pending = false;
  let again = false;
  const controller = new AbortController();
  const { signal } = controller;
  async function refresh() {
    if (!link.isConnected || signal.aborted) return stop();
    if (document.hidden) return;
    if (pending) {
      again = true;
      return;
    }
    pending = true;
    try {
      const response = await fetch("/api/inbox/unread", { credentials: "same-origin", cache: "no-store", signal });
      if (response.status === 401 || response.status === 403) {
        badge.hidden = true;
        return stop();
      }
      if (!response.ok) return;
      const count = Number((await response.json()).unread_count);
      if (signal.aborted || !Number.isSafeInteger(count) || count < 0) return;
      badge.hidden = !count;
      badge.textContent = count > 99 ? "99+" : String(count);
      badge.setAttribute("aria-label", count + " 条未读消息");
    } catch {
      // 网络中断时保留上一次的计数，下一轮重试。
    } finally {
      pending = false;
      if (again && !signal.aborted) {
        again = false;
        refresh();
      }
    }
  }
  const timer = setInterval(refresh, 12000);
  function stop() {
    clearInterval(timer);
    controller.abort();
  }
  previous = stop;
  document.addEventListener("visibilitychange", refresh, { signal });
  window.addEventListener("cm:unread", refresh, { signal });
  refresh();
}
