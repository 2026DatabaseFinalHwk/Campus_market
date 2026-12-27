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

test("按校区、成色、价格组合议价商品，分页进详情仍保留条件", () => {
  const fields = {
    q: "计算器", campus: "东校园", item_condition: "轻微使用痕迹",
    deal: "negotiable", max_price: "50", sort: "price_asc",
  };
  const state = submittedState(listState("index"), fields, "");
  assert.deepEqual(searchFilters(state), {
    q: "计算器", campus: "东校园", item_condition: "轻微使用痕迹",
    negotiable: "1", max_price: "50", sort: "price_asc",
  });
  const detail = new URL(detailUrl(107, { ...state, page: 2 }), location);
  assert.deepEqual(Object.fromEntries(detail.searchParams), {
    ...searchFilters(state), product_id: "107", page: "2", api_mode: "live",
  });
});

test("切换免费赠送清除价格和议价，取消偏好恢复默认查询", () => {
  const current = { ...listState("index"), min_price: "2", negotiable: "1" };
  const free = submittedState(current, { q: "", deal: "free", min_price: "22", max_price: "3" }, "");
  assert.deepEqual(searchFilters(free), { free: "1" });
  assert.deepEqual(searchFilters(submittedState(free, { q: "", deal: "" })), {});
});

test("链接中免费优先，忽略未知成色和多余筛选，保留返回定位", async () => {
  const { params } = await import("../frontend/market/service.js");
  const { breadcrumb } = await import("../frontend/market/search.js");
  const original = new URLSearchParams(params);
  try {
    params.set("free", "1");
    params.set("negotiable", "1");
    params.set("min_price", "52");
    params.set("item_condition", "未知成色");
    assert.deepEqual(searchFilters(listState("index")), { q: "旧书", category_id: "3", free: "1" });
    assert.deepEqual(searchFilters(listState("favorites")), {});
    const back = new URL(breadcrumb(107).href, location);
    assert.equal(back.hash, "#item-107");
    assert.equal(back.searchParams.get("page"), "4");
    assert.equal(back.searchParams.get("free"), "1");
    assert.equal(back.searchParams.has("negotiable"), false);
  } finally {
    for (const key of [...params.keys()]) params.delete(key);
    for (const [key, value] of original) params.append(key, value);
  }
});
