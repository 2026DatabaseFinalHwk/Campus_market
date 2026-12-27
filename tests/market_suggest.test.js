import assert from "node:assert/strict";
import test from "node:test";
import { setImmediate } from "node:timers/promises";

globalThis.location = new URL("https://market.example/?category_id=2&page=4");
const { bindSuggestions } = await import("../frontend/market/suggest.js");
const { listState, submittedState } = await import("../frontend/market/search.js");
const item = { product_id: 9, title: "【样例】教材 <旧>", campus: "北校园", price: "0.00" };
const reply = (entry = item) => Response.json({ items: [entry], total: 6 });

class Element extends EventTarget {
  setAttribute(name, value) { this[name] = value; }
  removeAttribute(name) { delete this[name]; }
  append(list) { this.list = list; }
  replaceChildren(...children) { this.children = children; }
  scrollIntoView() {}
  click() { this.clicked = true; }
}

function setup(t, fetch = async () => reply()) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const request = t.mock.method(globalThis, "fetch", fetch);
  const input = new Element(), form = new Element();
  const fields = { campus: "北校园", deal: "free", item_condition: "全新", sort: "price_asc" };
  globalThis.document = { createElement: () => new Element(), activeElement: input };
  form.elements = Object.assign([input], { q: input });
  bindSuggestions(form, () => submittedState(listState("index"), { ...fields, q: input.value }));
  function type(value) {
    input.value = value;
    input.dispatchEvent(new Event("input"));
  }
  function key(name) {
    const event = Object.assign(new Event("keydown", { cancelable: true }), { key: name });
    input.dispatchEvent(event);
    return event.defaultPrevented;
  }
  async function wait() {
    t.mock.timers.tick(250);
    await setImmediate();
  }
  return { type, input, form, fields, list: form.list, key, wait, request };
}

test("输入联想跳过空词和中文组词，合并连续输入，保留当前筛选和样例标识", async t => {
  const { type, input, request, wait, list } = setup(t);
  type("  ");
  await wait();
  input.dispatchEvent(new Event("compositionstart"));
  type("jiao");
  await wait();
  assert.equal(request.mock.callCount(), 0);
  input.dispatchEvent(new Event("compositionend"));
  type("教");
  type(" 教材 ");
  await wait();
  assert.equal(request.mock.callCount(), 1);
  const [url] = request.mock.calls[0].arguments;
  assert.equal(url.pathname, "/api/products");
  const filters = { q: "教材", campus: "北校园", free: "1", category_id: "2", item_condition: "全新", sort: "price_asc" };
  assert.deepEqual(Object.fromEntries(url.searchParams), { ...filters, page_size: "4", view: "card" });
  assert.equal(list.hidden, false);
  const [one, all] = list.children;
  assert.match(one.innerHTML, /【样例】教材 &lt;旧&gt;.*北校园/s);
  assert.match(one.innerHTML, /免费赠送/);
  assert.deepEqual(Object.fromEntries(new URL(one.href, location).searchParams), { ...filters, product_id: "9" });
  assert.deepEqual(Object.fromEntries(new URL(all.href, location).searchParams), filters);
  assert.match(all.innerHTML, /全部 6 件/);
});

test("键盘默认提交搜索，上下选项后才直达详情，退出和失焦关闭列表", async t => {
  const { type, wait, input, list, key } = setup(t);
  type("教材");
  await wait();
  assert.equal(key("Enter"), false);
  key("ArrowUp");
  assert.equal(input["aria-activedescendant"], list.children[1].id);
  key("ArrowDown");
  assert.equal(list.children[0]["aria-selected"], "true");
  assert.equal(key("Enter"), true);
  assert.equal(list.children[0].clicked, true);
  assert.equal(key("Escape"), true);
  assert.equal(input["aria-activedescendant"], undefined);
  assert.equal(list.hidden, true);
  type("教材");
  await wait();
  input.dispatchEvent(new Event("blur"));
  assert.equal(list.hidden, true);
});

test("网络响应乱序或取消后到达，不得覆盖新结果或重新打开下拉栏", async t => {
  const responses = [];
  const { type, wait, list, key, request } = setup(t, () => new Promise(resolve => responses.push(resolve)));
  type("教材");
  await wait();
  type("笔");
  await wait();
  assert.ok(request.mock.calls[0].arguments[1].signal.aborted);
  responses[1](reply({ ...item, title: "文具笔" }));
  await setImmediate();
  responses[0](reply());
  await setImmediate();
  assert.match(list.children[0].innerHTML, /文具笔/);
  type("教材");
  await wait();
  key("Escape");
  responses[2](reply());
  await setImmediate();
  assert.equal(list.hidden, true);
});

test("价格范围有误不请求，网络故障时仍可正常回车提交表单", async t => {
  const { type, wait, list, key, request, fields } = setup(t, async () => { throw Error("offline"); });
  Object.assign(fields, { deal: "", min_price: "99", max_price: "1" });
  type("教材");
  await wait();
  assert.equal(request.mock.callCount(), 0);
  fields.min_price = "0";
  type("教材");
  await wait();
  assert.equal(request.mock.callCount(), 1);
  assert.equal(list.hidden, true);
  assert.equal(key("Enter"), false);
});
