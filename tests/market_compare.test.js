import assert from "node:assert/strict";
import test from "node:test";

globalThis.location = new URL("https://market.example/?q=教材");
const { selectedIds, comparisonTable, fetchComparison } = await import("../frontend/market/compare.js");
const state = { source: "index", q: "教材", page: 2 };

test("对比只接收最多三个不同的正整数商品编号，不接收商品快照", () => {
  for (const value of [null, "bad", "null", '{"1":1}', "[]"]) assert.deepEqual(selectedIds(value), []);
  assert.deepEqual(selectedIds('[0,1,1,"2",null,true,{"id":3},2.5,-3,9007199254740992,5,4,6]'), [1,5,4]);
});

test("每次打开更新公开标价，核算到分，保留详情返回路径，不记录账号和议定价", async t => {
  let prices = ["19.99", "20.10"];
  const calls = t.mock.method(globalThis, "fetch", async (url, init) => {
    const id = Number(url.pathname.split("/").pop());
    assert.equal(init.method, "GET");
    assert.equal(init.cache, "no-store");
    return Response.json({ product_id: id, status: "on_sale", title: "教材 <旧>",
      seller_nickname: "禁止缓存的昵称", negotiated_price: "15.50", item_condition: "全新", campus: "东校园",
      price: prices[id - 1], negotiable: true, image_url: "javascript:invalid" });
  });
  const items = await fetchComparison([1, 2]);
  const html = comparisonTable(items, state);
  assert.ok(html.includes("+¥0.11"));
  assert.match(html, /最低价/);
  assert.match(html, /教材 &lt;旧&gt;/);
  assert.match(html, /东校园/);
  assert.match(html, /可议价/);
  assert.match(html, /全新/);
  assert.match(html, /product_id=1&amp;q=.*&amp;page=2/);
  assert.doesNotMatch(JSON.stringify(items), /禁止缓存的昵称|15\.50|javascript:/);
  prices = ["0.00", "0.00"];
  const gifts = comparisonTable(await fetchComparison([1, 2]), state);
  assert.equal(calls.mock.callCount(), 4);
  assert.match(gifts, /免费赠送/);
  assert.match(gifts, /同价/);
  assert.doesNotMatch(gifts, /可议价|最低价/);
});

test("失效或无法交易的商品不参与低价比较，其他商品照常显示", async t => {
  const products = [
    { status:"on_sale", price:"9.00", title:"在售" },
    { status:"sold" }, { status:"offline" }, { status:"reserved" },
    { status:"on_sale", can_purchase:false }
  ];
  t.mock.method(globalThis, "fetch", async url => {
    const id = Number(url.pathname.split("/").pop());
    return Response.json({ product_id:id, price:"1.00", title:"过期商品", ...products[id-1] });
  });
  for (const [id, text] of [[2, "已售出"],[3, "已下架"],[4, "已预订"],[5, "暂不可交易"]]) {
    const html = comparisonTable(await fetchComparison([1,id]), state);
    assert.ok(html.includes(text));
    assert.match(html, /在售/);
    assert.doesNotMatch(html, /过期商品|最低价|价差|product_id=[2345]/);
  }
});

test("下架、无访问权限和网络错误独立处理，不展示错误正文", async t => {
  t.mock.method(globalThis, "fetch", async url => {
    const status = Number(url.pathname.split("/").pop());
    return Response.json({ message: "内部信息" }, { status });
  });
  const html = comparisonTable(await fetchComparison([404,403,500]), state);
  assert.match(html, /已下架或不存在/);
  assert.match(html, /暂无查看权限/);
  assert.match(html, /加载失败/);
  assert.doesNotMatch(html, /内部信息/);
});
