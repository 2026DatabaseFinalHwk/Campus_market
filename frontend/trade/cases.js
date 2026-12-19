import { getMe, IS_MOCK } from "./trade-api.js";
import { requestJson } from "./trade-http.js";
import { loginUrl, renderTradeNav, tradeUrl } from "./trade-shell.js";
import { formatDateTime, formatAmount } from "./trade-utils.js";

const byId = id => document.getElementById(id);
const view = byId("cases-view");
const list = byId("case-list");
const types = document.querySelectorAll("[data-kind]");
const filter = byId("case-status");
const feedback = byId("case-feedback");
const labels = {
  refund: "取消并退款", settle: "确认交付，结算给卖家", takedown: "举报成立，违规下架",
  hide: "举报成立，隐藏商品", dismiss: "驳回举报",
};
const productStates = { on_sale: "在售", reserved: "已预订", offline: "已下架", sold: "已售出" };
const params = new URLSearchParams(location.search);
let kind = params.get("kind") === "report" ? "report" : "dispute";
filter.value = params.get("status") === "resolved" ? "resolved" : "open";
let page = 1;
let requestId = 0;

function element(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function labelFor(type, action) {
  return type === "dispute" && action === "dismiss" ? "驳回争议，恢复交易" : labels[action];
}

function renderForm(item, type) {
  const form = element("form", "case-resolution form-stack", "");
  const text = element("textarea", "text-area", "");
  text.rows = 3;
  text.maxLength = 255;
  text.required = true;
  text.placeholder = "写明依据和处理结果，勿包含个人信息";
  text.setAttribute("aria-label", "处理说明");
  const controls = element("div", "case-controls", "");
  const submit = element("button", "button button--primary button--sm", "确认处理");
  submit.type = "submit";
  const action = document.createElement("select");
  action.setAttribute("aria-label", "处理方式");
  action.required = true;
  action.add(new Option("选择处理方式", ""));
  const delivered = Boolean(item.delivered_at);
  const keepState = item.product_hidden || ["reserved", "sold"].includes(item.product_status);
  const choices = type === "dispute" ? ["refund", delivered ? "settle" : "dismiss"]
    : [keepState ? "hide" : "takedown", "dismiss"];
  for (const key of choices) {
    action.add(new Option(labelFor(type, key), key));
  }
  controls.append(action, submit);
  const hint = type === "dispute"
    ? (delivered
      ? "请核实实际交付和退货情况。结算后卖家收款，退款后商品保持下架。处理说明对双方可见。"
      : "处理说明对买卖双方可见。恢复交易会重新计时 48 小时，未设期限的历史订单除外。")
    : (item.product_hidden
      ? "商品已被限制展示。请独立判断本次举报，确认成立会沿用原限制。"
      : "举报成立会隐藏商品，处理原因对卖家可见。现有订单、余额和交易记录不变。");
  const error = element("p", "case-error", "");
  error.setAttribute("role", "status");
  form.append(text, element("p", "case-help", hint), controls, error);

  form.onsubmit = async event => {
    event.preventDefault();
    const resolution = text.value.trim();
    if (!resolution) {
      error.textContent = "请先写明处理依据。";
      text.focus();
      return;
    }
    const choice = action.value;
    if (!confirm(`确认对「${item.product_title}」执行“${labelFor(type, choice)}”？结案后不可修改。`)) return;
    submit.disabled = text.disabled = action.disabled = true;
    error.textContent = "处理中…";
    try {
      await requestJson(`/api/admin/cases/${type}/${item.case_id}/resolve`, {
        method: "POST", body: { action: choice, resolution },
      });
      if (form.isConnected) await load("已结案，可切换到“已处理”查看记录。");
    } catch (problem) {
      error.textContent = problem.message || "处理失败，请刷新确认。";
    } finally {
      submit.disabled = text.disabled = action.disabled = false;
    }
  };
  return form;
}

function card(item, type) {
  const dispute = type === "dispute";
  const wrap = element("article", "card case-card", "");
  const left = element("div", "case-description", "");
  const code = (dispute ? "争议" : "举报") + " #" + item.case_id;
  const date = element("p", "eyebrow", code + " · " + formatDateTime(item.created_at));
  const title = element("h2", "", item.product_title);
  const detail = dispute
    ? `订单 #${item.order_id} · ${formatAmount(item.deal_price)} · 买家 ${item.buyer_nickname} · 卖家 ${item.seller_nickname}`
    : `商品 #${item.product_id} · ${productStates[item.product_status]} · 卖家 ${item.seller_nickname}`;
  left.append(date, title, element("p", "case-help", detail));
  if (item.product_hidden) {
    left.append(element("p", "case-help", "商品已被平台限制展示"));
    if (item.moderation_reason) left.append(element("p", "case-copy", item.moderation_reason));
  } else if (item.product_status !== "offline") {
    const link = element("a", "text-link", "查看商品 ↗");
    link.href = tradeUrl("/market/product.html", { product_id: item.product_id });
    link.target = "_blank";
    link.rel = "noopener";
    left.append(link);
  }
  if (dispute && item.delivered_at) {
    left.append(element("p", "case-help", "卖家申报交付于 " + formatDateTime(item.delivered_at)));
  }
  const who = dispute ? (item.reporter_role === "buyer" ? "买家" : "卖家") : item.reporter_nickname;
  const caption = item.reporter_role === "system" ? "交付后确认超时，系统转交人工" : who + "提交的说明";
  left.append(element("strong", "", caption), element("p", "case-copy", item.reason));
  if (dispute) {
    for (const [label, statement] of [["买家", item.buyer_statement], ["卖家", item.seller_statement]]) {
      if (statement) {
        left.append(element("strong", "", label + "补充说明"), element("p", "case-copy", statement));
      }
    }
  }
  wrap.append(left);
  if (item.status === "open") {
    wrap.append(item.independent_admin === false
      ? element("p", "case-resolution case-help", "你是本次事项的当事人，请交由其他管理员处理。")
      : renderForm(item, type));
  } else {
    const right = element("div", "case-resolution", "");
    right.append(element("strong", "", labelFor(type, item.action)),
      element("p", "case-copy", item.resolution),
      element("p", "case-help", item.resolver_nickname + " · " + formatDateTime(item.resolved_at)));
    wrap.append(right);
  }
  return wrap;
}

function fail(error) {
  feedback.textContent = error.message || "读取失败，请刷新重试。";
  if ([401, 403].includes(error.status)) view.hidden = true;
  if (error.status === 401) {
    byId("case-login").href = loginUrl();
    byId("case-login").hidden = false;
  }
}

async function load(notice = "") {
  const token = ++requestId;
  const query = { kind, status: filter.value, page, page_size: 10 };
  for (const tab of types) tab.setAttribute("aria-pressed", String(tab.dataset.kind === kind));
  const url = new URL(location.href);
  url.searchParams.set("kind", kind);
  url.searchParams.set("status", filter.value);
  history.replaceState(null, "", url);
  list.replaceChildren();
  byId("case-pages").hidden = true;
  feedback.textContent = "";
  byId("case-total").textContent = "正在读取…";
  try {
    const data = await requestJson("/api/admin/cases", { query });
    if (token !== requestId) return;
    const pages = Math.max(1, Math.ceil(data.total / data.page_size));
    if (page > pages) {
      page = pages;
      return load(notice);
    }
    byId("case-total").textContent = notice + (data.total ? `共 ${data.total} 条` : "当前没有匹配的记录。");
    list.append(...data.items.map(item => card(item, kind)));
    byId("case-pages").hidden = pages <= 1;
    byId("page-count").textContent = `第 ${page} / ${pages} 页`;
    byId("prev").disabled = page === 1;
    byId("next").disabled = page >= pages;
  } catch (error) {
    if (token !== requestId) return;
    byId("case-total").textContent = "";
    fail(error);
  }
}

async function init() {
  if (IS_MOCK) {
    feedback.textContent = "请连接真实后端再处理争议和举报。";
    return;
  }
  try {
    const me = await getMe();
    if (me.role !== "admin") {
      feedback.textContent = "仅管理员可以查看处理记录。";
      return;
    }
    renderTradeNav({ me, activePage: "cases" });
    view.hidden = false;
    for (const tab of types) tab.onclick = () => {
      kind = tab.dataset.kind;
      page = 1;
      load();
    };
    filter.onchange = () => { page = 1; load(); };
    byId("prev").onclick = () => { page -= 1; load(); };
    byId("next").onclick = () => { page += 1; load(); };
    byId("case-refresh").onclick = () => load();
    await load();
  } catch (error) {
    fail(error);
  }
}

init();
