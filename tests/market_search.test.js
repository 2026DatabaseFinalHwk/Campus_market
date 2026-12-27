// Node.js 22.7+，在仓库根目录执行 node --test tests/market_search.test.js
import assert from "node:assert/strict";
import test from "node:test";

globalThis.location = new URL("https://market.example/?api_mode=live&q=旧书&category_id=3&page=4");
const { detailUrl, listState, listUrl, reversedPrices, searchFilters, submittedState } =
  await import("../frontend/market/search.js");

test("切换分类带上尚未提交的输入，清除旧页码，范围允许 0 元", () => {
  const fields = { q: "  教材 & 笔记 ", campus: "东校园", min_price: "0", max_price: "0", sort: "price_asc" };
  const state = submittedState(listState("index"), fields, "1");
  const query = new URL(listUrl(state), location).searchParams;
  assert.deepEqual(Object.fromEntries(query), {
    ...fields, q: "教材 & 笔记", category_id: "1", api_mode: "live",
  });
  assert.equal(state.page, 1);
  const detail = new URL(detailUrl(5, { ...state, page: 2 }), location);
  assert.deepEqual(Object.fromEntries(detail.searchParams), {
    ...Object.fromEntries(query), product_id: "5", page: "2",
  });
});

test("搜索保留当前分类，切回全部时清除分类，默认排序无需传参", () => {
  const state = listState("index");
  const fields = { q: "  ", sort: "latest" };
  assert.deepEqual(searchFilters(submittedState(state, fields)), { category_id: "3" });
  assert.deepEqual(searchFilters(submittedState(state, fields, "")), {});
});

test("按金额比较上下限，允许单边、相等和零元", () => {
  assert.equal(reversedPrices({ min_price: "10", max_price: "9.99" }), true);
  assert.equal(reversedPrices({ min_price: "0.01", max_price: "0" }), true);
  assert.equal(reversedPrices({ min_price: "9.99", max_price: "10" }), false);
  assert.equal(reversedPrices({ min_price: "0", max_price: "0" }), false);
  assert.equal(reversedPrices({ min_price: "10" }), false);
  assert.equal(reversedPrices({ max_price: "0" }), false);
});
