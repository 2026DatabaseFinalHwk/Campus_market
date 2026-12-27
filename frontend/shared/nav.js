import { managementOnly } from "./account.js";
import { watchUnread } from "./unread.js";

// 所有动态文本均通过 textContent 或转义写入页面。
export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch],
  );

const icons = {
  chat: '<path d="M21 14a4 4 0 0 1-4 4H9l-6 4V6a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3Z"/><path d="M7 9h10M7 13h6"/>',
  search: '<circle cx="10.5" cy="10.5" r="7.2"/><path d="m16 16 5 5"/>',
  heart:
    '<path d="M20.5 5.5c-2.4-2.4-6-2-8.5.9-2.5-2.9-6.1-3.3-8.5-.9C-2 11 8 18 12 21c4-3 14-10 8.5-15.5Z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  pin: '<path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.7"/>',
  user: '<circle cx="12" cy="7" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  bag: '<path d="M4 7h16l1 14H3zM8 9V6a4 4 0 0 1 8 0v3"/>',
  arrow: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
};
export function icon(name) {
  return (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">' +
    icons[name] +
    "</svg>"
  );
}

export function renderNav(container, { user, login, orders, mock = false }) {
  const active = location.pathname;
  const manage = !mock && managementOnly(user);
  const link = (name, text, symbol) =>
    '<a href="/market/' +
    name +
    '.html" ' +
    (active.endsWith("/" + name + ".html") ? 'aria-current="page"' : "") +
    ">" +
    icon(symbol) +
    text +
    "</a>";
  container.innerHTML =
    '<div class="cm-inner">' +
    '<a class="cm-brand" href="/"><img src="/market/assets/logo.svg" alt="">中大集市</a>' +
    '<nav aria-label="主导航"><a href="/" ' +
    (active === "/" ? 'aria-current="page"' : "") +
    ">逛集市</a>" +
    link("favorites", "收藏", "heart") +
    '<a href="' +
    esc(orders) +
    '" data-trade>' +
    icon("bag") +
    "订单</a>" +
    (user && !mock ? link("inbox", "消息", "chat") : "") +
    (manage ? '<a href="/trade/admin-statistics.html">交易统计</a>' : user?.role === "admin" && !mock ? '<a href="/trade/admin.html">管理后台</a>' : "") +
    "</nav>" +
    '<div class="cm-user">' +
    (mock ? "<small>模拟预览</small>" : user?.is_test_account ? "<small>测试账号</small>" : "") +
    '<a class="cm-account" href="' +
    (user ? (mock ? "/market/mine.html" : "/market/profile.html") : esc(login)) +
    '">' +
    (/^\/uploads\/avatars\/[a-f0-9-]{36}\.jpg$/.test(user?.avatar_url)
      ? '<img class="cm-avatar" src="' + esc(user.avatar_url) + '" alt="">'
      : icon("user")) +
    "<span>" +
    esc(user?.nickname || "登录") +
    "</span></a>" +
    (manage ? '<a class="cm-publish" href="/trade/admin.html">管理后台</a>'
      : '<a class="cm-publish" href="/market/edit.html">' + icon("plus") + "发布闲置</a>") +
    "</div></div>";
  watchUnread(container.querySelector('a[href="/market/inbox.html"]'));
}
