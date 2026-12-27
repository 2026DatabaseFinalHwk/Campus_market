import { renderNav } from "../shared/nav.js";
import { canTrade, managementOnly } from "../shared/account.js";
import { api, gate, params, back, mock, tradeLink, here, needsVerification } from "./service.js";
import { catalog, detail, manage } from "./products.js";

const app = document.querySelector("#app");
const page = document.body.dataset.page;
let user, timer;
function toast(message) {
  const box = document.querySelector("#toast");
  box.textContent = message;
  box.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (box.hidden = true), 4500);
}
// 仅在用户操作时重定向，避免资源接口持续拒绝请求时在两个页面间循环跳转。
function redirect(error) {
  if (error.status === 401 && page !== "login") {
    location.replace(gate("login"));
    return true;
  }
  if (error.status === 403 && error.code === "STUDENT_VERIFICATION_REQUIRED" && page !== "verify") {
    location.replace(gate("verify"));
    return true;
  }
}
async function run(button, action) {
  if (button?.disabled) return;
  if (button) button.disabled = true;
  const output = button?.form?.querySelector("output");
  if (output) output.textContent = "";
  try {
    await action();
  } catch (error) {
    if (redirect(error)) return;
    if (output) output.textContent = error.message;
    else toast(error.message);
  } finally {
    if (button && !button.dataset.leaving) button.disabled = false;
  }
}

async function start() {
  try {
    const [account, forms] = await Promise.all([
      api("/api/me").catch((error) => {
        if (error.status !== 401) throw error;
        return null;
      }),
      ["login", "verify", "edit"].includes(page) ? import("./forms.js") : {},
    ]);
    user = account;
    renderNav(document.querySelector("#cm-nav"), {
      user,
      login: gate("login", page === "login" ? back : here),
      orders: tradeLink("orders"),
      mock,
    });
    if (!user && !["index", "product", "login"].includes(page))
      return location.replace(gate("login"));
    if (page === "edit" && !params.has("product_id") && !canTrade(user) && !managementOnly(user))
      return location.replace(gate("verify"));
    const context = { app, user, run, toast, page };
    const render = {
      login: forms.auth,
      verify: forms.verify,
      edit: forms.editor,
      index: catalog,
      mine: catalog,
      favorites: catalog,
      product: detail,
    };
    await render[page](context);
    app.addEventListener("click", (e) => {
      const button = e.target.closest("button[data-action]");
      if (button) run(button, () => manage(button, context));
    });
  } catch (error) {
    app.innerHTML =
      '<section class="panel narrow"><h1>暂时无法显示</h1><p></p><a class="btn" href="/">返回首页</a> <button class="btn light" id="retry">重新加载</button></section>';
    app.querySelector("p").textContent = error.message;
    document.querySelector("#retry").onclick = () => location.reload();
  }
}

// 独立预览时保留 B 的真实跳转地址，缺少页面时给出提示。
document.addEventListener("click", async (e) => {
  const link = e.target.closest("a[data-trade]");
  if (!link || e.ctrlKey || e.metaKey) return;
  e.preventDefault();
  if (mock) {
    if (link.dataset.trade && !["101", "105"].includes(link.dataset.trade))
      return toast("B 组模拟结算支持商品 101 和 105，请试试数据库教材。");
    const res = await fetch(link.href, { method: "HEAD" }).catch(() => null);
    if (!res?.ok) return toast("交易页尚未合入，当前可独立预览账号与商品功能。");
    sessionStorage.setItem("market-trade-preview", "1");
  }
  if (!user) return location.assign(gate("login", link.pathname + link.search));
  if (!canTrade(user) && needsVerification(link.pathname))
    return location.assign(gate("verify", link.pathname + link.search));
  location.assign(link.href);
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) location.reload();
});
start();
