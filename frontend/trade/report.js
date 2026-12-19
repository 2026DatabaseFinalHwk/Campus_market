import { getMe, getProduct, IS_MOCK } from "./trade-api.js";
import { requestJson } from "./trade-http.js";
import { loginUrl, tradeUrl } from "./trade-shell.js";
import { parsePositiveInteger } from "./trade-utils.js";

const id = parsePositiveInteger(new URLSearchParams(location.search).get("product_id"));
const form = document.getElementById("report-form");
const reason = document.getElementById("report-reason");
const title = document.getElementById("report-product");
const link = document.getElementById("product-link");
const info = document.getElementById("report-status");
const login = document.getElementById("report-login");

function showError(error) {
  info.textContent = error.message || "请求暂时无法完成，请稍后再试。";
  if (error.status === 401) {
    form.hidden = true;
    login.href = loginUrl();
    login.hidden = false;
  }
}

async function init() {
  if (!id || IS_MOCK) {
    title.textContent = IS_MOCK ? "请在正式交易模式下提交举报。" : "缺少有效的商品编号。";
    return;
  }
  link.href = tradeUrl("/market/product.html", { product_id: id });
  link.textContent = "← 返回商品";
  title.textContent = "商品 #" + id;
  try {
    const me = await getMe();
    const product = await getProduct(id);
    title.textContent += " · " + product.title;
    if (product.seller_id === me.user_id) {
      info.textContent = "不能举报自己发布的商品。";
      return;
    }
    form.hidden = false;
  } catch (error) {
    showError(error);
  }
}

form.onsubmit = async event => {
  event.preventDefault();
  const text = reason.value.trim();
  if (!text) {
    info.textContent = "请填写举报原因。";
    reason.focus();
    return;
  }
  const submit = form.querySelector("button");
  submit.disabled = reason.disabled = true;
  info.textContent = "正在提交…";
  try {
    const result = await requestJson("/api/reports", {
      method: "POST", body: { product_id: id, reason: text },
    });
    form.hidden = true;
    info.textContent = `举报 #${result.report_id} 已提交，等待管理员核实。感谢你维护校园交易秩序。`;
  } catch (error) {
    showError(error);
    if (error.code === "REPORT_EXISTS") form.hidden = true;
  } finally {
    submit.disabled = reason.disabled = false;
  }
};

init();
