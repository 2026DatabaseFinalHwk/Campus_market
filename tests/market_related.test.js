// Node.js 22.7+，在仓库根目录执行 node --test tests/market_related.test.js
import assert from "node:assert/strict";
import test from "node:test";

globalThis.location = new URL("https://market.example/market/product.html?product_id=3&from=favorites&page=4");
globalThis.document = { addEventListener() {} };
const { detail } = await import("../frontend/market/products.js");
const item = { product_id: 3, title: "教材", status: "on_sale", campus: "东校园",
  seller_id: 2, category_id: 7, price: "2.50", is_favorite: false };

async function render(t, product, user = null) {
  const app = { querySelectorAll: () => [] };
  const request = t.mock.method(globalThis, "fetch", async () => Response.json(product));
  await detail({ app, user });
  assert.equal(request.mock.callCount(), 1);
  const url = request.mock.calls[0].arguments[0];
  assert.equal(url.pathname + url.search, "/api/products/3?include=related");
  return app.innerHTML;
}

test("推荐卡片保留收藏与同类链接，不继承收藏页和旧页码", async (t) => {
  const other = { ...item, title: "书 <旧>", product_id: 6, is_favorite: true };
  const html = await render(t, { ...item, related: [other] }, { user_id: 4 });
  assert.ok(html.includes("同校区优先"));
  assert.ok(html.includes('href="/?category_id=7#results"'));
  assert.ok(html.includes('href="/market/product.html?product_id=6&amp;category_id=7"'));
  assert.ok(html.includes('data-id="6" aria-pressed="true"'));
  assert.ok(html.includes("书 &lt;旧&gt;"));
  assert.ok(html.includes('loading="lazy"'));
});

test("课程样例在卡片上独立标注，详情保留原名和交易提醒，普通商品不变", async (t) => {
  const sample = { ...item, title: "【样例】二手教材", image_urls: ["/market/photos/textbook.jpg"] };
  const html = await render(t, { ...sample, related: [
    { ...sample, product_id: 8 },
    { ...item, product_id: 9, title: "【样例】习题集", image_url: "/uploads/book.jpg" },
  ] });
  assert.match(html, /<h1>【样例】二手教材<\/h1>/);
  assert.match(html, /请勿真实付款或线下面交/);
  assert.equal(html.match(/class="sample-label">样例/g)?.length, 1);
  assert.match(html, /<h3>二手教材<\/h3>/);
  assert.match(html, /<h3>【样例】习题集<\/h3>/);
});

test("旧商品未填校区时仍展示推荐，无同校区优先提示", async (t) => {
  const html = await render(t, { ...item, campus: null, related: [{ ...item, product_id: 6 }] });
  assert.ok(html.includes("同类在售"));
  assert.ok(!html.includes("同校区优先"));
});

for (const related of [[], undefined]) {
  test(`推荐${related ? "为空" : "未返回"}时只保留原详情`, async (t) => {
    const html = await render(t, { ...item, related });
    assert.ok(html.includes("去结算"));
    assert.ok(!html.includes("同类在售"));
  });
}

test("内测管理员可进后台，普通账号与访客保留发布入口", async (t) => {
  const { renderNav } = await import("../frontend/shared/nav.js");
  const container = { querySelector: () => null };
  const admin = { role: "admin", is_test_account: false };
  renderNav(container, { user: admin });
  assert.ok(container.innerHTML.includes("管理后台"));
  assert.ok(!container.innerHTML.includes("发布闲置"));
  const html = await render(t, item, admin);
  assert.ok(html.includes("管理员负责仲裁"));
  assert.ok(!html.includes("去结算"));
  for (const user of [null, { role: "user", is_test_account: true }]) {
    renderNav(container, { user });
    assert.ok(container.innerHTML.includes("发布闲置"));
    assert.ok(!container.innerHTML.includes("管理后台"));
  }
});
