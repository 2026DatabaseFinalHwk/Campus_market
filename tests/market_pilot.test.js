// Node.js 22.7+，在仓库根目录执行 node --test tests/market_pilot.test.js
import assert from "node:assert/strict";
import test from "node:test";

globalThis.location = new URL("https://market.example/market/login.html");
globalThis.document = { addEventListener() {} };
const { auth } = await import("../frontend/market/forms.js");

async function render(t, options) {
  const request = t.mock.method(globalThis, "fetch", async () => Response.json(options));
  const username = Object.assign(new EventTarget(), { value: "" });
  const password = { focus: t.mock.fn() };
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
    querySelector: () => ({}), insertAdjacentHTML: app.insertAdjacentHTML.bind(app),
  };
  await auth({ app, user: null, run: () => assert.fail("选择身份不应提交表单") });
  const [url, init] = request.mock.calls[0].arguments;
  assert.equal(url.pathname, "/api/auth/options");
  assert.equal(init.method, "GET");
  return { app, buttons, username, password, request };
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

for (const options of [{}, { pilot: false, demo: false }, { email_registration: true }, { sysu_sso: "enabled" }]) {
  test(`非内测登录隐藏内测入口 ${JSON.stringify(options)}`, async t => {
    const { app } = await render(t, options);
    assert.doesNotMatch(app.innerHTML, /role-picker|demo_(buyer|seller|admin)/);
  });
}
