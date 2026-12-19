import { esc } from "../shared/nav.js";

export const conditions = ["全新", "几乎全新", "轻微使用痕迹", "明显使用痕迹", "需维修"];

export function listingTraits(p) {
  const original = amountOf(p.original_price);
  const canBargain = p.negotiable && Number(p.price) > 0;
  if (!original && !canBargain && !p.item_condition) return "";
  return `<div class="listing-traits">
    ${p.item_condition ? `<span>${esc(p.item_condition)}</span>` : ""}
    ${canBargain ? '<strong>可议价</strong>' : ""}
    ${original ? `<span>原价 ¥${original}</span>` : ""}
  </div>`;
}

// 同一套规则用于发布校验、实时预览和商品展示。空值、布尔值等不能当作 0 元。
export function amountOf(input) {
  if (typeof input !== "number" && typeof input !== "string") return "";
  const text = String(input).trim();
  return /^\d{1,8}(\.\d{1,2})?$/.test(text) ? Number(text).toFixed(2) : "";
}

export function priceLabel(input, missing = "价格待确认") {
  const price = amountOf(input);
  if (!price) return `<span class="sub">${esc(missing)}</span>`;
  if (price === "0.00")
    return `<strong class="gift"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      stroke-width="1.8" stroke-linejoin="round"><path d="M3 8h18v5H3zM5 13v8h14v-8M12 8v13M12 8C1 9 5-2 10 4l2 4c11 1 7-10 2-4l-2 4Z"/></svg>免费赠送</strong>`;
  return `<strong class="price"><small>¥</small>${price}</strong>`;
}

const guides = {
  book: {
    button: "插入教材模板",
    lines: ["适用课程", "书名", "版次", "笔记情况", "缺页与破损", "配套资料"],
    tip: "写清版次、笔记范围和缺页情况。比如第 2 章有铅笔标注，封底有折痕。",
  },
  digital: {
    button: "插入数码模板",
    lines: ["品牌与型号", "功能测试", "维修情况", "电池与续航", "外观瑕疵", "配件"],
    tip: "说明划痕位置、功能故障和维修经历。未测试的项目请如实注明。",
  },
  other: {
    button: "插入填写提示",
    lines: ["使用情况", "瑕疵说明", "随附物品", "公共交接点"],
    tip: "写清磨损、破损或缺件的位置，以及是否影响使用。建议拍一张瑕疵近照。",
  },
};

export function guideType(select) {
  const category = select.selectedOptions[0]?.textContent || "";
  if (/教材|书籍|图书/.test(category)) return "book";
  if (/数码|电子产品|电子设备/.test(category)) return "digital";
  return "other";
}

export function setupGuide(form) {
  const { category_id: category, description } = form.elements;
  const insert = form.querySelector(".insert-guide");
  const tip = form.querySelector("#defect-tip");
  const generated = new Set();
  const heading = (line) => line.match(/^([^：:]+)[：:]/)?.[1].trim();
  const emptyPrompt = (line) => generated.has(heading(line)) && /^[^：:]+[：:]\s*$/.test(line);
  function update() {
    const guide = guides[guideType(category)];
    insert.textContent = guide.button;
    tip.textContent = guide.tip;
  }
  category.addEventListener("change", update);
  update();
  insert.onclick = () => {
    const lines = description.value.split("\n");
    const headings = new Set(lines.map(heading));
    const additions = [];
    const names = guides[guideType(category)].lines;
    for (const name of names) {
      if (headings.has(name)) continue;
      additions.push(name + "：");
      generated.add(name);
    }
    if (additions.length) {
      const original = description.value;
      const separator = original && !original.endsWith("\n") ? "\n" : "";
      const start = original.length + separator.length;
      description.value = original + separator + additions.join("\n");
      const caret = start + additions[0].length;
      description.setSelectionRange(caret, caret);
      description.dispatchEvent(new Event("input", { bubbles: true }));
    } else {
      const blank = lines.findIndex((line) => emptyPrompt(line) && names.includes(heading(line)));
      const caret = blank < 0 ? description.value.length : lines.slice(0, blank + 1).join("\n").length;
      description.setSelectionRange(caret, caret);
    }
    description.focus();
  };
  // 只清理本次由按钮插入、尚未填写的提示，原有商品文字不作结构化拆解。
  return (text) => text.split(/\r?\n/).filter((line) => !emptyPrompt(line)).join("\n");
}
