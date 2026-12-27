import { esc } from "../shared/nav.js";
import { accountStatus } from "../shared/account.js";
import { request } from "../shared/api.js";
import { loginUrl } from "./trade-shell.js";
import {
  formatAmount, formatDateTime, orderStatusLabel, paymentStatusLabel,
  productStatusLabel, parsePositiveInteger,
} from "./trade-utils.js";

const el = (id) => document.getElementById(id);
const actions = {
  suspend: ["停用账号", "该账号将退出登录，恢复前无法使用。若仍有待交付订单，请先处理订单。"],
  resume: ["恢复账号", "用户可以重新登录。旧登录状态不会恢复。"],
  takedown: ["限制展示", "商品将停止展示，待回复及已同意的报价将失效。处理原因会告知卖家。"],
  release: ["解除限制", "预订和成交记录不变。已下架商品需卖家自行重新上架，已失效的报价不会恢复。"],
  cancel_order: ["取消并退款", "将解冻买家款项。受限商品不会自动上架。此操作无法撤回，提交前请核对订单。"],
};
const groups = {
  users: {
    name: "用户", hint: "用户编号、昵称或用户名",
    filters: { active: "正常", suspended: "已停用", unverified: "未认证", admin: "管理员" },
  },
  products: {
    name: "商品", hint: "商品编号、标题、标签或卖家昵称",
    filters: { on_sale: "在售", reserved: "已预订", sold: "已售出", offline: "已下架", moderated: "限制展示", hidden: "卖家已停用" },
  },
  orders: {
    name: "订单", hint: "订单编号、商品标题或买卖双方昵称",
    filters: { pending: "进行中", completed: "已完成", cancelled: "已取消" },
  },
  actions: {
    name: "操作记录", hint: "记录编号、处理原因或管理员昵称",
    filters: Object.fromEntries(Object.entries(actions).map(([key, [name]]) => [key, name])),
  },
  reconciliation: { name: "资金核账" },
};

const params = new URLSearchParams(location.search);
const scope = {};
const targets = { user_id: "用户", product_id: "商品", order_id: "订单" };
for (const key of Object.keys(targets)) {
  if (params.has(key)) scope[key] = params.get(key);
}
const tab = Object.hasOwn(groups, params.get("tab")) ? params.get("tab")
  : scope.order_id ? "orders" : scope.product_id ? "products" : "users";
const group = groups[tab];
const q = params.get("q") || "";
const status = params.get("status") || "";
const page = parsePositiveInteger(params.get("page")) || 1;
const pageSize = 10;
const dialog = el("confirmation");
let adminId;
let emailRegistration = false;
let sysuSso = false;
let current = null;
let busy = false;

function url(section, options = {}) {
  return "./admin.html?" + new URLSearchParams({ tab: section, ...options });
}

function link(section, options, label) {
  return `<a href="${esc(url(section, options))}">${esc(label)}</a>`;
}

function setup() {
  el("sections").innerHTML = Object.entries(groups).map(([key, item]) =>
    `<a href="${url(key)}" ${key === tab ? 'aria-current="page"' : ""}>${item.name}</a>`,
  ).join("");
  if (tab === "reconciliation") {
    el("tab").form.hidden = true;
    el("count").parentElement.hidden = true;
    return;
  }
  el("tab").value = tab;
  el("keyword").value = q;
  el("keyword").placeholder = group.hint;
  el("status").add(new Option("全部状态", ""));
  for (const [key, label] of Object.entries(group.filters)) {
    el("status").add(new Option(label, key));
  }
  el("status").value = status;
  el("clear").href = url(tab);
  for (const [name, value] of Object.entries(scope)) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    el("tab").form.append(input);
  }
  el("all").hidden = !Object.keys(scope).length;
  el("all").href = url(tab, { q, status });
}

const actionButton = (kind, index) => {
  const color = ["resume", "release"].includes(kind) ? "ghost" : "danger-ghost";
  return `<button class="button button--sm button--${color}" data-action="${kind}"
    data-index="${index}">${actions[kind][0]}</button>`;
};

const userLink = (id, nickname) => link("users", { user_id: id }, `${nickname} #${id}`);

function record(title, subtitle, detail, badge, warn, tools = "") {
  return `<article class="record">
    <div><h2>${esc(title)}</h2><p>${subtitle}</p>${detail ? `<p class="detail">${esc(detail)}</p>` : ""}</div>
    <span class="flag ${warn ? "warn" : ""}">${esc(badge)}</span>
    <div class="tools">${tools}</div>
  </article>`;
}

function render(row, index) {
  const time = esc(formatDateTime(row.created_at));
  if (tab === "users") {
    const id = row.user_id;
    const admin = row.role === "admin";
    const badge = admin ? "管理员" : row.is_suspended ? "已停用" : "正常";
    const detail = `${esc(row.username)} · ${accountStatus(row, emailRegistration, sysuSso)} · ${time} 注册`;
    const tools = link("products", { user_id: id }, "已发商品") +
      link("orders", { user_id: id }, "相关订单") +
      (admin ? "" : actionButton(row.is_suspended ? "resume" : "suspend", index));
    return record(`#${id}　${row.nickname}`, detail, "", badge, row.is_suspended, tools);
  }
  if (tab === "products") {
    const id = row.product_id;
    const seller = userLink(row.seller_id, row.seller_nickname);
    const restricted = Boolean(row.moderation_reason);
    const hidden = row.is_suspended && row.status === "on_sale";
    const badge = restricted ? productStatusLabel(row.status) + " · 限制展示"
      : hidden ? "卖家已停用" : productStatusLabel(row.status);
    const info = `卖家 ${seller} · ${esc(formatAmount(row.price))} · ${time} 发布`;
    const tools = (restricted || hidden ? "" : `<a href="/market/product.html?product_id=${Number(id)}&amp;api_mode=live">查看商品</a>`) +
      link("orders", { product_id: id }, "相关订单") +
      (restricted ? actionButton("release", index) : ["on_sale", "offline"].includes(row.status) ? actionButton("takedown", index) : "");
    return record(`#${id}　${row.title}`, info, row.moderation_reason, badge, restricted || hidden, tools);
  }
  if (tab === "orders") {
    const buyer = userLink(row.buyer_id, row.buyer_nickname);
    const seller = userLink(row.seller_id, row.seller_nickname);
    const info = `买家 ${buyer} · 卖家 ${seller} · ${time} 下单`;
    const delivered = row.status === "pending" && row.delivered_at;
    const detail = `${formatAmount(row.deal_price)} · ${paymentStatusLabel(row.payment_status)}` +
      (delivered ? " · 申报交付于 " + formatDateTime(delivered) + "，逾期将转入争议处理" : "");
    const disputed = row.dispute_status === "open";
    let tools = link("products", { product_id: row.product_id }, "对应商品");
    if (disputed) tools += '<a href="./cases.html">去处理争议</a>';
    else if ([row.buyer_id, row.seller_id].includes(adminId)) {
      const side = row.buyer_id === adminId ? "buyer" : "seller";
      tools += `<a href="./order.html?order_id=${Number(row.order_id)}&amp;side=${side}">本人订单</a>`;
    } else if (!delivered && row.status === "pending" && row.payment_status === "held") {
      tools += actionButton("cancel_order", index);
    }
    return record(`订单 #${row.order_id}　${row.product_title}`, info, detail,
      disputed ? "争议中" : delivered ? "待买家确认" : orderStatusLabel(row.status), disputed, tools);
  }
  const target = row.target_user_id ? link("users", { user_id: row.target_user_id }, `用户 #${row.target_user_id}`)
    : row.product_id ? link("products", { product_id: row.product_id }, `商品 #${row.product_id}`)
    : link("orders", { order_id: row.order_id }, `订单 #${row.order_id}`);
  return record(`记录 #${row.action_id}`, `${esc(row.admin_nickname)} #${Number(row.admin_id)} · ${time}`,
    row.reason, actions[row.action][0], false, target);
}

function begin(kind, row) {
  const id = row.user_id || (tab === "orders" ? row.order_id : row.product_id);
  const summary = tab === "users" ? row.nickname : tab === "products" ? row.title
    : `${row.product_title} · ${formatAmount(row.deal_price)}`;
  current = {
    path: kind === "cancel_order" ? `/api/orders/${id}/cancel` : `/api/admin/${tab}/${id}/${kind}`,
    label: actions[kind][0],
  };
  el("decision").textContent = current.label;
  el("subject").textContent = `${group.name} #${id}　${summary}`;
  el("effect").textContent = actions[kind][1];
  el("failure").hidden = true;
  el("reason").value = "";
  el("proceed").textContent = "确认" + current.label;
  el("proceed").className = "button button--" + (["resume", "release"].includes(kind) ? "primary" : "danger");
  dialog.showModal();
}

async function reconcile() {
  const report = await request("/api/admin/reconciliation");
  const status = !report.balanced ? "核账发现差异" : report.unlinked_orders ? "有订单待核实" : "模拟资金账实相符";
  const metrics = [
    ["累计充值", report.issued], ["可用余额", report.available],
    ["冻结余额", report.frozen], ["收支差额", report.difference],
  ];
  const followUp = (section, key, id) => id ? link(section, { [key]: id }, "查看首条记录") : "";
  const auditRow = (title, text, count, target) => record(
    title, esc(text), "", count ? count + " 条待核实" : "一致", Boolean(count), target,
  );
  el("records").innerHTML = `
    <div class="audit">
      <div class="audit-head">
        <div><h2>${status}</h2><p>${esc(formatDateTime(report.checked_at))} · 全部模拟钱包</p></div>
        <a class="button button--ghost button--sm" href="${url(tab)}">重新核账</a>
      </div>
      <dl class="audit-numbers">
        ${metrics.map(([title, amount], i) => `
          <div class="${i === 3 && amount !== "0.00" ? "discrepancy" : ""}">
            <dt>${title}</dt><dd>${esc(formatAmount(amount))}</dd>
          </div>`).join("")}
      </dl>
      <p>差额 = 累计充值 − 可用余额 − 冻结余额。交易只在钱包间转账，退款会解冻买家余额。</p>
    </div>
    ${auditRow("逐户余额", `按 ${report.entries_checked} 条流水复算 ${report.users_checked} 个账号，逐户比对冻结额与待结算款（合计 ${formatAmount(report.held)}）。`,
      report.wallet_errors, followUp("users", "user_id", report.first_user_id))}
    ${auditRow("订单与支付", `核对 ${report.payments_checked} 笔支付的买卖双方、金额、订单状态及对应流水。`,
      report.payment_errors, followUp("orders", "order_id", report.first_order_id))}
    ${report.unlinked_orders ? auditRow("未关联支付的订单", "可能包含启用钱包前的历史订单，未计入支付核对。请逐笔确认。",
      report.unlinked_orders, followUp("orders", "order_id", report.first_unlinked_id)) : ""}`;
  el("notice").hidden = true;
  el("editor").hidden = false;
}

async function refresh() {
  if (tab === "reconciliation") return reconcile();
  const query = { q, status, ...scope, page, page_size: pageSize };
  const { items, total } = await request("/api/admin/" + tab, { query });
  const last = Math.max(1, Math.ceil(total / pageSize));
  const pageOptions = (n) => ({ ...scope, q, status, page: n });
  if (page > last) {
    location.replace(url(tab, pageOptions(last)));
    return;
  }
  const scopeText = Object.entries(scope).map(([key, value]) => targets[key] + " #" + value);
  el("count").textContent = [...scopeText, `共 ${total} 条记录`].join(" · ");
  el("records").innerHTML = items.map(render).join("");
  el("records").onclick = (event) => {
    const button = event.target.closest("button[data-action]");
    if (button && !busy) begin(button.dataset.action, items[button.dataset.index]);
  };
  el("pagination").innerHTML = last === 1 ? "" : [
    page > 1 ? link(tab, pageOptions(page - 1), "上一页") : "",
    `第 ${page} / ${last} 页`,
    page < last ? link(tab, pageOptions(page + 1), "下一页") : "",
  ].join("");
  el("notice").hidden = true;
  el("editor").hidden = false;
}

function failed(error) {
  el("editor").hidden = true;
  el("notice").hidden = false;
  el("tip").textContent = error.message || "管理页面暂时不可用";
  el("home").hidden = false;
  el("retry").hidden = false;
  el("retry").href = error.status === 401 ? loginUrl() : error.status === 403
    ? "/market/mine.html" : url(tab);
  el("retry").textContent = error.status === 401 ? "去登录" : error.status === 403
    ? "查看我的账号" : "重新加载";
}

el("close").onclick = () => dialog.close();
dialog.oncancel = (event) => { if (busy) event.preventDefault(); };
el("action-form").onsubmit = async (event) => {
  event.preventDefault();
  if (!current || busy) return;
  const reason = el("reason").value.trim();
  if (!reason) {
    el("failure").textContent = "请填写处理原因";
    el("failure").hidden = false;
    el("reason").focus();
    return;
  }
  const operation = current;
  busy = el("proceed").disabled = el("close").disabled = el("reason").disabled = true;
  try {
    await request(operation.path, { method: "POST", body: { reason } });
    dialog.close();
    el("feedback").textContent = operation.label + "已完成。可在操作记录中查看处理原因。";
    el("feedback").hidden = false;
    await refresh().catch(failed);
  } catch (error) {
    el("failure").textContent = error.message;
    el("failure").hidden = false;
    if ([401, 403].includes(error.status)) {
      dialog.close();
      failed(error);
    }
  } finally {
    busy = el("proceed").disabled = el("close").disabled = el("reason").disabled = false;
  }
};

async function init() {
  const me = await request("/api/me");
  if (me.role !== "admin") {
    failed({ status: 403, message: "当前账号没有管理权限，请使用管理员账号登录。" });
    return;
  }
  adminId = me.user_id;
  emailRegistration = me.email_registration === true;
  sysuSso = Boolean(me.sysu_sso);
  el("account").textContent = me.nickname + " · 管理员";
  setup();
  await refresh();
}

init().catch(failed);
