// 在仓库根目录执行 node --test tests/market_saved.test.js
import assert from "node:assert/strict";
import test from "node:test";
import { isSaved, readSaved, removeSaved, savedLabel, toggleSaved } from "../frontend/market/saved.js";

const user = { user_id: 5 };
const search = { source: "index", q: "耳机", page: 1 };

function storage(t) {
  const data = new Map();
  const previous = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
    getItem: key => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, value),
    removeItem: key => data.delete(key),
  } });
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, "localStorage", previous);
    else delete globalThis.localStorage;
  });
  return data;
}

test("只保存用户选定的搜索字段，各账号和访客相互隔离", t => {
  const data = storage(t);
  assert.deepEqual(readSaved(user), []);
  assert.equal(data.size, 0);
  toggleSaved(user, { ...search, page: 4, return_to: "/market/profile.html", seller_id: 2 });
  assert.deepEqual(JSON.parse([...data.values()][0]), [search]);
  assert.deepEqual(readSaved(null), []);
  assert.deepEqual(readSaved({ user_id: 6 }), []);
  toggleSaved(null, { ...search, q: "教材" });
  assert.deepEqual(readSaved({ user_id: "5" }), [search]);
  assert.deepEqual(removeSaved(user, search), []);
  assert.deepEqual(removeSaved(user, search), []);
  assert.equal(readSaved(null)[0].q, "教材");
  assert.equal(data.size, 1);
});

test("忽略页码、空白和金额格式，保留分类、校区、成色、议价及排序差异", t => {
  storage(t);
  const item = { ...search, category_id: "3", campus: "东校园", item_condition: "几乎全新",
    negotiable: "1", min_price: "0", max_price: "50", sort: "price_asc" };
  const entries = toggleSaved(user, { ...item, page: 3, q: " 耳机 ", min_price: "0.00", max_price: "050.00" });
  assert.equal(isSaved(entries, item), true);
  for (const key of ["category_id", "campus", "item_condition", "negotiable", "min_price", "max_price", "sort"]) {
    assert.equal(isSaved(entries, { ...item, [key]: "" }), false);
  }
  assert.equal(savedLabel(entries[0], [{ category_id: 3, category_name: "数码" }]),
    "耳机 · 数码 · 东校园 · 几乎全新 · 可议价 · ¥0–50 · 价格升序");
  assert.deepEqual(toggleSaved(user, item), []);
  assert.deepEqual(toggleSaved(user, { ...search, free: "1", max_price: "20" }), [{ ...search, free: "1" }]);
  assert.equal(savedLabel(readSaved(user)[0]), "耳机 · 免费赠送");
});

test("拒绝无筛选、仅排序、冲突条件和非集市页面", t => {
  const data = storage(t);
  for (const fields of [
    {}, { sort: "price_desc" }, { q: "  " }, { campus: "任意" }, { min_price: "1.222" },
    { category_id: "-1" }, { source: "mine", q: "书" }, { free: "1", negotiable: "1" },
    { min_price: "2", max_price: "1" },
  ]) {
    assert.throws(() => toggleSaved(user, { source: "index", ...fields }), /关键词|筛选/);
  }
  assert.equal(data.size, 0);
});

test("本地记录损坏可恢复，读回时清理未知字段和非法值、去重并限制条数", t => {
  const data = storage(t);
  toggleSaved(user, search);
  const key = [...data.keys()][0];
  data.set(key, "{");
  assert.deepEqual(readSaved(user), []);
  assert.deepEqual(toggleSaved(user, search), [search]);
  data.set(key, JSON.stringify([
    null, [], { source: "mine", q: "书" }, { ...search, page: 9, external: true, category_id: [1],
      sort: "x", campus: "x", item_condition: "x", min_price: "-1", max_price: "1e10", negotiable: true },
    search, ...Array.from({ length: 9 }, (_, i) => ({ ...search, q: String(i) })),
  ]));
  const entries = readSaved(user);
  assert.deepEqual(entries[0], search);
  assert.equal(entries[1].q, "0");
  assert.equal(entries.length, 8);
  assert.throws(() => toggleSaved(user, { ...search, q: "新搜索" }), /最多保存 8 条/);
  assert.deepEqual(readSaved(user), entries);
  assert.equal(removeSaved(user, search).length, 7);
  assert.equal(toggleSaved(user, { ...search, q: "新搜索" })[0].q, "新搜索");
});

test("禁止存储时照常浏览，读取或写入失败时明确报错且不覆盖旧搜索", t => {
  const data = storage(t);
  toggleSaved(user, search);
  const unavailable = () => { throw Error("blocked"); };
  localStorage.setItem = unavailable;
  localStorage.removeItem = unavailable;
  assert.throws(() => toggleSaved(user, { ...search, q: "音箱" }), /浏览器/);
  assert.throws(() => removeSaved(user, search), /浏览器/);
  assert.deepEqual(readSaved(user), [search]);
  Object.defineProperty(globalThis, "localStorage", { configurable: true, get: unavailable });
  assert.deepEqual(readSaved(user), []);
  assert.throws(() => readSaved(user, { strict: true }), /浏览器/);
  assert.throws(() => toggleSaved(user, search), /浏览器/);
  assert.deepEqual(JSON.parse([...data.values()][0]), [search]);
});
