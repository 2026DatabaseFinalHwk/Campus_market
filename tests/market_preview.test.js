// 在仓库根目录运行 node --test tests/market_preview.test.js
import assert from "node:assert/strict";
import test from "node:test";
import { discountPrice, missingFields, priceTip } from "../frontend/market/listing-preview.js";
import { setupGuide } from "../frontend/market/listing.js";

test("必填项按表单顺序提示，免费赠送可不填写成色、原价和图片", () => {
  const fields = {
    title: { value: "   " }, category_id: { value: "" }, price: { value: "1.234" },
    campus: { value: "" }, description: { value: " " },
  };
  const pending = () => missingFields(fields, text => text).map(([name]) => name);
  assert.deepEqual(pending(), ["title", "category_id", "price", "campus", "description"]);
  fields.price.value = "0";
  fields.title.value = "教材";
  fields.description.value = "九成新";
  assert.deepEqual(pending(), ["category_id", "campus"]);
  fields.category_id.value = "1";
  fields.campus.value = "东校园";
  assert.deepEqual(pending(), []);
});

test("只插入空白描述模板时仍提示补充内容", () => {
  const description = Object.assign(new EventTarget(), { value: "", setSelectionRange() {}, focus() {} });
  const fields = {
    title: { value: "教材" }, category_id: Object.assign(new EventTarget(), {
      value: "1", selectedOptions: [{textContent: "教材书籍"}],
    }),
    price: { value: "9.99" }, campus: { value: "东校园" }, description,
  };
  const insert = {};
  const clean = setupGuide({ elements: fields, querySelector: s => s === ".insert-guide" ? insert : {} });
  insert.onclick();
  assert.ok(description.value.length);
  assert.deepEqual(missingFields(fields, clean), [["description", "商品描述"]]);
  description.value += "有配套练习册";
  assert.deepEqual(missingFields(fields, clean), []);
});

test("折扣使用分精度，拒绝空值、零元、无效金额和非预设折扣", () => {
  assert.equal(discountPrice("1.15", 5), "0.58");
  assert.equal(discountPrice("99.99", 8), "79.99");
  assert.equal(discountPrice("0.01", 5), "0.01");
  assert.equal(discountPrice("99999999.99", 8), "79999999.99");
  for (const value of ["", "0", "0.00", "4.333", "-1", "1e2", "123456789", null])
    assert.equal(discountPrice(value, 8), "");
  assert.equal(discountPrice("8", 0), "");
});

test("定价提示区分免费、倒挂、金额格式和差价", () => {
  assert.match(priceTip("0", ""), /免费赠送/);
  assert.match(priceTip("30", "20"), /高于/);
  assert.match(priceTip("20", "20"), /相同/);
  assert.match(priceTip("29.01", "39.10"), /10\.09/);
  assert.match(priceTip("1", "-9"), /原价请填/);
  assert.match(priceTip("-5", "6"), /售价请填/);
});
