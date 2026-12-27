import { amountOf } from "./listing.js";

const required = [
  ["title", "商品名称"],
  ["category_id", "分类"],
  ["price", "价格"],
  ["campus", "交易校区"],
  ["description", "商品描述"],
];

// 只检查编辑页必填项。选填的成色、照片等不影响完成度。
export function missingFields(fields, cleanDescription) {
  return required.filter(([name]) => {
    const value = fields[name].value;
    if (name === "price") return !amountOf(value);
    if (name === "description") return !cleanDescription(value).trim();
    return !value.trim();
  });
}

// 按分计算折扣，最后四舍五入到分，避免 1.15 的半价显示为 0.57。
export function discountPrice(original, rate) {
  const cents = Number(amountOf(original).replace(".", ""));
  if (!cents || ![5, 8].includes(rate)) return "";
  return (Math.round(cents * rate / 10) / 100).toFixed(2);
}

export function priceTip(price, original) {
  const sale = amountOf(price);
  const base = amountOf(original);
  if (price.trim() && !sale) return "售价请填非负数，整数最多 8 位，小数最多 2 位。";
  if (original.trim() && !base) return "原价请填非负数，整数最多 8 位，小数最多 2 位。";
  if (sale === "0.00") return "售价为 0，商品将标为免费赠送。";
  if (!Number(base)) return "填写原价后，可以按折扣快速定价。";
  if (!sale) return "选择折扣即可填入售价，也可手动定价。";
  const diff = Number(base) - Number(sale);
  if (diff < 0) return "售价高于原价，请核对金额。";
  return diff ? `比原价低 ¥${diff.toFixed(2)}` : "售价与原价相同。";
}

export function setupListingPreview(form, cleanDescription) {
  const { price, original_price: original, category_id: category } = form.elements;
  const card = form.querySelector(".preview-card");
  card.tabIndex = -1;
  card.setAttribute("role", "group");
  form.insertAdjacentHTML("afterbegin", `<div class="listing-progress">
    <span role="status"></span><progress max="${required.length}" aria-label="必填项进度"></progress>
    <button type="button" class="next-field"></button>
    <button type="button" class="jump-preview">查看预览</button>
  </div>`);
  price.closest(".pair").insertAdjacentHTML("afterend", `<div class="listing-pricing">
    <div role="group" aria-label="快捷定价">
      <button type="button" data-rate="0">免费赠送</button>
      <button type="button" data-rate="5">原价 5 折</button>
      <button type="button" data-rate="8">原价 8 折</button>
    </div>
    <small id="price-tip"></small>
  </div>`);
  for (const field of [price, original]) field.setAttribute("aria-describedby", "price-tip");
  const count = form.querySelector(".listing-progress [role=status]");
  const meter = form.querySelector("progress");
  const jump = form.querySelector(".next-field");
  const rates = form.querySelectorAll("[data-rate]");
  const mark = card.querySelector(".preview-mark");
  const tip = form.querySelector("#price-tip");
  function goTo(target) {
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "center" });
  }
  form.querySelector(".jump-preview").onclick = () => goTo(card);
  jump.onclick = () => goTo(form.elements[jump.dataset.field]);
  for (const button of rates) {
    button.onclick = () => {
      if (price.disabled) return;
      const rate = Number(button.dataset.rate);
      const next = rate ? discountPrice(original.value, rate) : "0.00";
      if (!next) return;
      price.value = next;
      // 沿用原有的商品预览、议价开关和价格校验。
      price.dispatchEvent(new Event("input", { bubbles: true }));
      price.focus();
      price.select();
    };
  }
  // 主区域会播报动态内容，避免每次输入都重读未变化的提示。
  function setText(node, value) {
    if (node.textContent !== value) node.textContent = value;
  }
  function refresh() {
    const missing = missingFields(form.elements, cleanDescription);
    const done = required.length - missing.length;
    if (meter.getAttribute("value") !== String(done)) {
      meter.value = done;
      count.textContent = `必填 ${done} / ${required.length}`;
    }
    jump.hidden = !missing.length;
    if (missing.length) {
      jump.dataset.field = missing[0][0];
      setText(jump, "填写" + missing[0][1] + " →");
    }
    setText(mark, category.value ? category.selectedOptions[0].textContent + " · 预览" : "卡片预览");
    setText(tip, priceTip(price.value, original.value));
    for (const button of rates) {
      const rate = Number(button.dataset.rate);
      const target = rate ? discountPrice(original.value, rate) : "0.00";
      button.disabled = !target;
      button.classList.toggle("chosen", !!target && amountOf(price.value) === target);
    }
  }
  form.addEventListener("input", refresh);
  form.addEventListener("change", refresh);
  refresh();
}
