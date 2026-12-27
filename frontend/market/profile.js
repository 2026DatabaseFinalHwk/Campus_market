import { request } from "../shared/api.js";
import { canTrade } from "../shared/account.js";
import { renderNav } from "../shared/nav.js";
import { campuses } from "./campuses.js";
import { preparePhoto } from "./image-files.js";
import { mock, verification } from "./service.js";

const $ = (id) => document.getElementById(id);
const profilePath = "/market/profile.html?api_mode=live";
const login = "/market/login.html?api_mode=live&return_to=" + encodeURIComponent(profilePath);
const orders = "/trade/orders.html?api_mode=live";
const details = $("details");
const password = $("password");
const avatar = $("avatar");
const fileInput = $("avatar-input");
let user;
let busy = false;

for (const name of campuses.keys()) details.elements.campus.add(new Option(name, name));

function message(id, text, ok = false) {
  $(id).dataset.ok = String(ok);
  $(id).textContent = text;
}

function signedOut(text) {
  user = null;
  password.reset();
  details.reset();
  $("account").hidden = true;
  renderNav($("cm-nav"), { user, login, orders });
  const link = document.createElement("a");
  link.href = login;
  link.className = "btn";
  link.textContent = "重新登录";
  const info = document.createElement("p");
  info.textContent = text;
  $("loading").replaceChildren(info, link);
  $("loading").hidden = false;
}

function showError(error, target) {
  if (error.status === 401) return location.replace(login);
  if (error.code === "ACCOUNT_SUSPENDED") return signedOut(error.message);
  message(target, error.message || "请求失败，请稍后重试");
}

function updateCounter() {
  $("counter").textContent = details.elements.bio.value.length + " / 200";
}

function renderIdentity() {
  renderNav($("cm-nav"), { user, login, orders });
  $("display-name").textContent = user.nickname;
  $("uid").textContent = "@" + user.username + " · 用户编号 " + user.user_id;
  const schoolLogin = user.verification_method === "sso";
  password.closest("details").hidden = schoolLogin || !!user.shared_trial;
  $("trial-note").hidden = !user.shared_trial;
  $("sso-note").hidden = !schoolLogin;
  $("logout").textContent = schoolLogin ? "退出集市" : "退出登录";
  const admin = user.role === "admin";
  $("my-shortcuts").hidden = admin;
  $("admin-shortcuts").hidden = !admin;
  $("worklist-title").textContent = admin ? "管理待办" : "交易待办";
  if (admin) {
    $("verification").removeAttribute("href");
    $("verification").textContent = "管理员账号";
  } else {
    $("verification").href = "/market/verify.html?api_mode=live&return_to=" + encodeURIComponent(profilePath);
    $("verification").textContent = canTrade(user) ? verification(user) : user.email_registration ? "验证校园邮箱" : "去认证";
  }
  $("initial").textContent = Array.from(user.nickname)[0] || "我";
  $("initial").hidden = false;
  avatar.hidden = true;
  $("remove").hidden = !user.avatar_url;
  if (user.avatar_url) avatar.src = user.avatar_url;
  else avatar.removeAttribute("src");
}

avatar.onload = () => {
  $("initial").hidden = true;
  avatar.hidden = false;
};
avatar.onerror = () => {
  avatar.hidden = true;
  $("initial").hidden = false;
  message("avatar-note", "头像暂时无法显示，请刷新重试");
};

function renderProfile(profile) {
  user = profile;
  renderIdentity();
  details.elements.nickname.value = user.nickname;
  details.elements.bio.value = user.bio || "";
  details.elements.campus.value = user.campus || "";
  password.elements.username.value = user.verification_method === "sso" ? "" : user.username;
  updateCounter();
}

// 个人中心使用真实接口。保存、上传和改密不可重叠，避免界面显示过期结果。
async function submit(note, action) {
  if (busy) return;
  busy = true;
  const controls = $("account").querySelectorAll("button, input, select, textarea");
  controls.forEach((node) => { node.disabled = true; });
  message(note, "正在处理…", true);
  try {
    await action();
  } catch (error) {
    showError(error, note);
  } finally {
    controls.forEach((node) => { node.disabled = false; });
    busy = false;
  }
}

details.oninput = () => {
  updateCounter();
  message("details-note", "");
};
details.onsubmit = (event) => {
  event.preventDefault();
  const body = Object.fromEntries(new FormData(details));
  submit("details-note", async () => {
    renderProfile(await request("/api/me", { method: "PATCH", body }));
    message("details-note", "个人资料已保存", true);
  });
};

$("choose").onclick = () => fileInput.click();
fileInput.onchange = () => {
  const file = fileInput.files[0];
  fileInput.value = "";
  if (!file) return;
  submit("avatar-note", async () => {
    const response = await fetch("/api/avatar", {
      method: "POST",
      headers: { "Content-Type": "image/jpeg", Accept: "application/json" },
      credentials: "same-origin",
      body: await preparePhoto(file),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok || !data?.avatar_url) {
      throw Object.assign(new Error(data?.message || "头像上传失败，请重试"), {
        status: response.status, code: data?.code,
      });
    }
    user.avatar_url = data.avatar_url;
    renderIdentity();
    message("avatar-note", "头像已保存", true);
  });
};
$("remove").onclick = () => {
  if (!window.confirm("确定移除当前头像？")) return;
  submit("avatar-note", async () => {
    await request("/api/avatar", { method: "DELETE" });
    user.avatar_url = null;
    renderIdentity();
    message("avatar-note", "已移除头像", true);
  });
};

password.oninput = () => message("password-note", "");
password.onsubmit = (event) => {
  event.preventDefault();
  if (!user || user.shared_trial || user.verification_method === "sso") return;
  const { old_password, new_password, confirm } = Object.fromEntries(new FormData(password));
  if (new_password !== confirm) return message("password-note", "两次输入的新密码不一致");
  submit("password-note", async () => {
    await request("/api/me/password", { method: "POST", body: { old_password, new_password } });
    signedOut("密码修改成功，请使用新密码重新登录。");
  });
};
$("logout").onclick = () => submit("avatar-note", async () => {
  await request("/api/logout", { method: "POST" });
  location.replace("/?api_mode=live");
});

function countLink(label, count, target) {
  const link = document.createElement("a");
  const number = document.createElement("strong");
  link.href = target;
  number.textContent = count;
  link.append(label, number);
  return link;
}

function orderHint(order) {
  if (order.phase === "dispute") return "争议处理中，可在订单中补充说明";
  if (order.phase === "history") return "历史订单，暂无冻结款项";
  if (order.phase === "expired") return order.delivered ? "已到期，等待系统转交管理员" : "已到期，请勿继续交付";
  const hint = order.delivered
    ? (order.side === "buyer" ? "请核实收货情况" : "等待买家确认收货")
    : (order.side === "buyer" ? "当面验收后再确认收货" : "面交后请标记交付");
  if (!order.expires_at) return hint;
  const deadline = new Date(order.expires_at).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
  });
  return hint + " · " + deadline + " 截止（北京时间）";
}

// 待办只在进入页面或手动刷新时更新，不随导航未读数轮询。
let readingWorklist = false;
async function loadWorklist() {
  if (readingWorklist || !user) return;
  readingWorklist = true;
  const button = $("refresh-worklist");
  const links = $("worklist-links");
  const item = $("worklist-order");
  const note = $("worklist-note");
  button.disabled = true;
  button.textContent = "读取中…";
  try {
    const result = await request("/api/me/worklist");
    if (!user) return;
    const admin = user.role === "admin";
    if (result.user_id !== user.user_id || admin !== ("disputes" in result)) return location.reload();
    const cases = "/trade/cases.html?api_mode=live&status=open&kind=";
    links.replaceChildren(...(admin ? [
      countLink("待处理争议", result.disputes, cases + "dispute"),
      countLink("待处理举报", result.reports, cases + "report"),
    ] : [
      countLink("买入进行中", result.buying, orders + "&status=pending&side=buyer"),
      countLink("卖出进行中", result.selling, orders + "&status=pending&side=seller"),
    ]));
    links.hidden = false;
    const order = result.order;
    item.hidden = !order;
    if (order) {
      const params = new URLSearchParams({ api_mode: "live", order_id: order.order_id, side: order.side, status: "pending" });
      item.href = "/trade/order.html?" + params;
      $("worklist-item").textContent = (order.side === "buyer" ? "买入" : "卖出") + " #" + order.order_id + " · " + order.product_title;
      $("worklist-hint").textContent = orderHint(order);
    }
    note.hidden = true;
  } catch (error) {
    links.hidden = item.hidden = true;
    note.hidden = false;
    showError(error, "worklist-note");
  } finally {
    readingWorklist = false;
    button.disabled = busy;
    button.textContent = "刷新待办";
  }
}
$("refresh-worklist").onclick = loadWorklist;

let reportPage = 1;
let readingReports = false;
async function loadReports(page) {
  if (readingReports || !user || !$("reports").open) return;
  readingReports = true;
  const list = $("report-list");
  const prev = $("previous-page");
  const next = $("next-page");
  prev.disabled = next.disabled = $("refresh-reports").disabled = true;
  $("reports-note").textContent = "正在查询处理进度…";
  try {
    const result = await request("/api/me/reports?page_size=5&page=" + page);
    if (!user) return;
    reportPage = page;
    const labels = { takedown: "举报成立 · 违规下架", hide: "举报成立 · 限制展示", dismiss: "已处理 · 驳回举报" };
    const dateText = (date) => new Date(date).toLocaleString("zh-CN", { hour12: false });
    list.replaceChildren(...result.items.map((item) => {
      const entry = document.createElement("article");
      const heading = document.createElement("strong");
      heading.textContent = "#" + item.report_id + " · " + (item.product_title || "商品 #" + item.product_id);
      const resultText = document.createElement("span");
      resultText.className = "tag";
      resultText.textContent = labels[item.action] || "待核实";
      const note = document.createElement("p");
      note.textContent = item.reason;
      const date = document.createElement("small");
      date.className = "sub";
      date.textContent = "提交于 " + dateText(item.created_at) +
        (item.resolved_at ? " · 处理于 " + dateText(item.resolved_at) : "");
      entry.append(heading, resultText, note, date);
      return entry;
    }));
    $("reports-note").textContent = result.total ? "共 " + result.total + " 条 · 第 " + page + " 页" : "暂无举报记录";
    prev.hidden = page <= 1;
    next.hidden = page * result.page_size >= result.total;
  } catch (error) {
    showError(error, "reports-note");
  } finally {
    readingReports = false;
    prev.disabled = next.disabled = $("refresh-reports").disabled = false;
  }
}
$("reports").ontoggle = () => loadReports(reportPage);
$("previous-page").onclick = () => loadReports(reportPage - 1);
$("next-page").onclick = () => loadReports(reportPage + 1);
$("refresh-reports").onclick = () => loadReports(reportPage);

async function start() {
  try {
    renderProfile(await request("/api/me"));
    $("loading").hidden = true;
    $("account").hidden = false;
    loadWorklist();
    if (location.hash === "#reports") {
      $("reports").open = true;
      $("reports").scrollIntoView({ block: "start" });
    }
  } catch (error) {
    showError(error, "loading");
  }
}

window.addEventListener("pageshow", (event) => {
  if (event.persisted) location.reload();
});
if (mock) location.replace("/market/mine.html?api_mode=mock");
else start();
