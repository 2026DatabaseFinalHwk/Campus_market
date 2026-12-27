// node --test tests/checkout.test.js。加载真实结算页脚本，所有请求都在内存中响应。
import assert from "node:assert/strict";
import { setImmediate as tick } from "node:timers/promises";
import test from "node:test";

globalThis.location = new URL("https://market.example.test/trade/checkout.html?product_id=8");

let caseId = 0;
async function openCheckout({ paymentStatus = "held", product = {}, balance = "99.00", retry = false } = {}) {
  const elements = new Map();
  function element(id) {
    if (id === "trade-nav" || id === "mock-toolbar") return null;
    if (!elements.has(id)) elements.set(id, {
      dataset: {},
      classList: { add() {}, remove() {}, toggle() {} },
      removeAttribute() {},
      addEventListener(name, handler) { this[name] = handler; },
      querySelector: element,
    });
    return elements.get(id);
  }
  globalThis.document = { getElementById: element };
  const orders = [];
  globalThis.fetch = async (path, init) => {
    switch (path) {
      case "/api/me": return Response.json({ user_id: 7, is_test_account: true });
      case "/api/products/8": return Response.json({
        product_id: 8, status: "on_sale", price: "30.00", negotiated_price: "25.00",
        ...product,
      });
      case "/api/wallet": return Response.json({ available_balance: balance, frozen_balance: "0.00" });
      case "/api/orders":
        orders.push(JSON.parse(init.body));
        if (retry && orders.length === 1) return new Response("");
        return Response.json({ order_id: 81, payment_status: paymentStatus });
      default: throw Error(path);
    }
  };
  await import("../frontend/trade/checkout.js?case=" + ++caseId);
  await tick();
  return { element, orders, submit: element("place-order-button") };
}

async function checkout(paymentStatus) {
  const { element, orders, submit } = await openCheckout({ paymentStatus, retry: true });
  assert.equal(submit.disabled, false);
  submit.click();
  submit.click();
  await tick();
  assert.equal(orders.length, 1);
  assert.equal(element("feedback-title").textContent, "下单结果未确认");
  assert.equal(submit.disabled, false);
  submit.click();
  await tick();
  assert.equal(orders.length, 2);
  assert.ok(orders[0].request_key);
  assert.equal(orders[0].expected_price, "25.00");
  assert.deepEqual(orders[1], orders[0]);
  assert.equal(submit.disabled, true);
  assert.equal(element("success-panel").hidden, false);
  assert.equal(element("success-orders-link").href, "/trade/order.html?order_id=81&side=buyer");
  return element;
}

test("校区、地点与商品描述分开展示，按议定价预估剩余余额", async () => {
  const { element } = await openCheckout({
    product: { price: "30.15", negotiated_price: "25.07", description: "完好", campus: "东校园",
      meetup_location: "教学楼", item_condition: "几乎全新" },
    balance: "25.08",
  });
  assert.equal(element("product-campus").textContent, "东校园");
  assert.equal(element("product-meetup").textContent, "教学楼");
  assert.equal(element("product-condition").textContent, "几乎全新");
  assert.equal(element("product-description").textContent, "完好");
  assert.equal(element("pilot-note").hidden, false);
  assert.equal(element("price-note").textContent, "标价 ¥30.15 · 已省 ¥5.08");
  assert.equal(element("checkout-price").textContent, "¥25.07");
  assert.equal(element("wallet-projection").textContent, "下单后预计可用 ¥0.01");
  assert.equal(element("balance-warning").hidden, true);
});

test("余额不足时提示精确差额，不显示负余额预测", async () => {
  const { element } = await openCheckout({ balance: "24.99" });
  assert.equal(element("balance-warning").hidden, false);
  assert.equal(element("balance-shortfall").textContent, "还差 ¥0.01。");
  assert.equal(element("wallet-projection").hidden, true);
  assert.equal(element("wallet-link").href, "/trade/wallet.html");
});

test("免费赠送仍创建零元订单，提示领取并保留模拟交易说明", async () => {
  const { element, submit, orders } = await openCheckout({
    product: { price: "0.00", negotiated_price: null }, balance: "0.00",
  });
  assert.equal(element("price-note").hidden, true);
  assert.equal(element("payment-title").textContent, "免费赠送");
  assert.equal(element("place-order-label").textContent, "确认免费领取");
  assert.equal(element("wallet-projection").textContent, "领取后余额不变");
  submit.click();
  await tick();
  assert.equal(orders[0].expected_price, "0.00");
  assert.equal(element("wallet-projection").hidden, true);
  assert.equal(element("success-payment-status").textContent, "无需支付");
  assert.match(element(".success-lead").textContent, /请勿真实付款/);
});

test("结算失败可重试，连点只提交一次，保留议定价和同一请求键", async () => {
  const element = await checkout("held");
  assert.equal(element("product-status-badge").textContent, "已预订");
  assert.equal(element("success-payment-status").textContent, "已冻结");
});

test("原订单已退款时不再显示等待交付或商品已预订", async () => {
  const element = await checkout("refunded");
  assert.equal(element("h2").textContent, "订单已取消");
  assert.equal(element("product-status-badge").hidden, true);
  assert.equal(element("success-payment-status").textContent, "已退款");
});

test("重试已结算的订单呈现完成状态", async () => {
  const element = await checkout("settled");
  assert.equal(element("h2").textContent, "交易已完成");
  assert.equal(element("product-status-badge").textContent, "已售出");
  assert.equal(element("success-payment-status").textContent, "已结算");
});
