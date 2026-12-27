// Node.js 22.7+，在仓库根目录执行 node --test tests/market_pilot.test.js
import assert from "node:assert/strict";
import test from "node:test";

globalThis.location = new URL("https://market.example/market/login.html");
globalThis.document = { addEventListener() {} };
const { auth } = await import("../frontend/market/forms.js");

async function render(t, options) {
  const request = t.mock.method(globalThis, "fetch", async () => Response.json(options));
  const username = Object.assign(new EventTarget(), { value: "" });
  const password = Object.assign(new EventTarget(), { value: "", focus: t.mock.fn() });
  const submit = { focus: t.mock.fn() };
  const buttons = [];
  const app = {
    classList: { add() {} },
    querySelector: () => form,
    querySelectorAll: selector => selector === ".role-picker button" ? buttons : [],
    insertAdjacentHTML(position, html) {
      this.innerHTML += html;
      for (const [tag, role] of html.matchAll(/<button\b[^>]*data-role="([^"]+)"[^>]*>/g)) {
        assert.equal(position, "beforebegin");
        assert.match(tag, /type="button"/);
        buttons.push({ dataset: { role }, setAttribute(k, v) { this[k] = String(v); } });
      }
    },
  };
  const form = {
    elements: { username, password }, parentElement: app, nextElementSibling: {},
    querySelector: selector => selector === "[type=submit]" ? submit : {},
    insertAdjacentHTML: app.insertAdjacentHTML.bind(app),
  };
  await auth({ app, user: null, run: () => assert.fail("选择身份不应提交表单") });
  const [url, init] = request.mock.calls[0].arguments;
  assert.equal(url.pathname, "/api/auth/options");
  assert.equal(init.method, "GET");
  assert.equal(url.searchParams.get("include"), "public_trials");
  return { app, buttons, username, password, request, submit };
}

test("内测访客切换买卖身份只填用户名，清空并聚焦密码框，手动改名取消选中", async t => {
  const { app, buttons, username, password, request } = await render(t, { pilot: true, demo: false });
  assert.deepEqual(buttons.map(b => b.dataset.role).sort(), ["buyer", "seller"]);
  assert.match(app.innerHTML, />demo_buyer</);
  assert.match(app.innerHTML, />demo_seller</);
  assert.doesNotMatch(app.innerHTML, /demo_admin/);
  const selected = () => buttons.filter(b => b["aria-pressed"] === "true");
  assert.deepEqual(selected(), []);
  for (const button of buttons) {
    password.value = Symbol(); // 用非空哨兵验证清空行为
    button.onclick();
    assert.equal(username.value, "demo_" + button.dataset.role);
    assert.equal(password.value, "");
    assert.deepEqual(selected(), [button]);
  }
  assert.equal(password.focus.mock.callCount(), 2);
  username.value = "another";
  username.dispatchEvent(new Event("input"));
  assert.deepEqual(selected(), []);
  assert.equal(request.mock.callCount(), 1);
});

test("公开内测只展示两位交易者，点击填入两项且不自动登录", async t => {
  const pair = { demo_buyer: "fixture<buyer>01", demo_seller: "fixture&seller02", demo_admin: "should-never-render" };
  const { app, buttons, username, password, request, submit } =
    await render(t, { pilot: true, demo: false, public_trials: pair });
  assert.doesNotMatch(app.innerHTML, /demo_admin|should-never-render|管理员|<buyer>/);
  assert.match(app.innerHTML, /fixture&lt;buyer&gt;01/);
  assert.match(app.innerHTML, /fixture&amp;seller02/);
  assert.deepEqual(buttons.map(b => b.dataset.role), ["buyer", "seller"]);
  assert.equal(password.value, "");
  for (const b of buttons) {
    b.onclick();
    assert.equal(username.value, "demo_" + b.dataset.role);
    assert.equal(password.value, pair[username.value]);
    assert.deepEqual(buttons.filter(x => x["aria-pressed"] === "true"), [b]);
  }
  assert.equal(submit.focus.mock.callCount(), 2);
  username.value = "someone";
  username.dispatchEvent(new Event("input"));
  assert.equal(password.value, "");
  buttons[0].onclick();
  password.value = "typed";
  password.dispatchEvent(new Event("input"));
  assert.ok(buttons.every(x => x["aria-pressed"] === "false"));
  assert.equal(request.mock.callCount(), 1);
});

for (const flags of [{ pilot: true }, { pilot: true, email_registration: true },
                     { pilot: true, sysu_sso: "enabled" }, { demo: true }]) {
  test(`配置不全或非独立内测时不展示密码 ${JSON.stringify(flags)}`, async t => {
    const pair = { demo_buyer: "fixture-buyer-01", demo_admin: "should-never-render" };
    if (flags.sysu_sso || flags.demo || flags.email_registration) pair.demo_seller = "fixture-seller-02";
    const { app } = await render(t, { ...flags, public_trials: pair });
    assert.doesNotMatch(app.innerHTML, /fixture-|demo_admin|should-never-render|trial-pass/);
  });
}

for (const options of [{}, { pilot: false, demo: false }, { email_registration: true }, { sysu_sso: "enabled" }]) {
  test(`非内测登录隐藏内测入口 ${JSON.stringify(options)}`, async t => {
    const { app } = await render(t, options);
    assert.doesNotMatch(app.innerHTML, /role-picker|demo_(buyer|seller|admin)/);
  });
}
