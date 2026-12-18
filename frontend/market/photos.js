import { esc, icon } from "../shared/nav.js";
import { imagePath, mock } from "./service.js";
import { guideType, priceLabel } from "./listing.js";

const emptyCover = "/market/assets/empty.svg";
const samples = {
  book: ["book", "english"],
  digital: ["phones", "camera"],
  other: ["bag", "mug"],
};

function entries(text, original) {
  return text.split(/\r?\n/).map((src) => src.trim()).filter(Boolean).map((src) => {
    const externalOrSite = /^(https?:\/\/[^/]|\/(?!\/))/i.test(src);
    const href = src.length <= 1024 && (externalOrSite || original.includes(src)) && imagePath(src);
    return { src, href };
  });
}

export function imageUrls(text, original) {
  const pictures = entries(text, original);
  const bad = pictures.findIndex(({ href }) => !href);
  if (bad !== -1)
    throw Error(`第 ${bad + 1} 张图片地址无效。请改用 http、https 或站内路径，每条最多 1024 个字符，或移除该图。`);
  return pictures.map(({ src }) => src);
}

export function mediaFields(urls) {
  return `<section class="listing-media" aria-label="图片与预览">
    <div class="preview-card" aria-label="商品卡片预览">
      <div class="cover">
        <img class="preview-image" referrerpolicy="no-referrer" alt="商品封面预览" src="${emptyCover}">
        <span class="preview-mark">卡片预览</span>
      </div>
      <div class="caption">
        <div class="card-title"><h3></h3><span class="campus">${icon("pin")}<span></span></span></div>
        <div class="row"><span class="preview-price"></span><small class="tag"></small></div>
      </div>
    </div>
    <div class="photo-field">
      <div class="field-heading">
        <label for="image-input">图片链接（选填）</label>
        ${mock ? '<button type="button" class="demo-images">试用示例图</button>' : ""}
      </div>
      <textarea id="image-input" name="image_urls" rows="2" aria-describedby="image-help" placeholder="每行一个 http、https 链接或站内路径">${esc(urls.join("\n"))}</textarea>
      <small id="image-help">第一张为封面。没有图片时使用默认图。</small>
      <ol class="image-list" aria-label="图片顺序"></ol>
      <span class="visually-hidden" role="status" id="image-status"></span>
    </div>
  </section>`;
}

function row({ href }, index, count) {
  const button = (move, text) =>
    `<button type="button" data-move="${move}" aria-label="第 ${index + 1} 张图片${text}">${text}</button>`;
  return `<li data-index="${index}">
    <div class="small-image">${href ? '<img alt="" referrerpolicy="no-referrer">' : "无效"}</div>
    <div class="photo-info">
      <div class="photo-number">第 ${index + 1} 张 ${index === 0 ? '<small class="tag">封面</small>' : ""}</div>
      <small class="image-error" role="status">${href ? "" : "地址无效，请更换链接或移除。"}</small>
      <div class="photo-actions">
        ${index > 0 ? button("first", "设为封面") + button("up", "上移") : ""}
        ${index < count - 1 ? button("down", "下移") : ""}
        ${button("remove", "移除")}
      </div>
    </div>
  </li>`;
}

export function setupMedia(form, original) {
  const fields = form.elements;
  const input = fields.image_urls;
  const card = form.querySelector(".preview-card");
  const cover = card.querySelector("img");
  const list = form.querySelector(".image-list");
  const status = form.querySelector("#image-status");
  const demo = form.querySelector(".demo-images");
  function updateCard() {
    card.querySelector("h3").textContent = fields.title.value.trim() || "商品名称";
    card.querySelector(".campus span").textContent = fields.campus.value || "待选校区";
    card.querySelector(".preview-price").innerHTML = priceLabel(fields.price.value, "待填写价格");
    const tag = card.querySelector(".tag");
    tag.textContent = fields.listing_tag.value.trim();
    tag.hidden = !tag.textContent;
  }
  form.addEventListener("input", (e) => {
    if (["title", "price", "listing_tag", "campus"].includes(e.target.name)) updateCard();
  });
  fields.campus.addEventListener("change", updateCard);
  updateCard();

  let timer;
  const pictures = () => entries(input.value, original);
  function render() {
    clearTimeout(timer);
    const images = pictures();
    list.innerHTML = images.map((image, i) => row(image, i, images.length)).join("");
    input.setAttribute("aria-invalid", String(images.some((image) => !image.href)));
    if (demo) demo.hidden = images.length > 0;
    cover.src = emptyCover;
    images.forEach(({ href }, i) => {
      if (!href) return;
      const item = list.children[i];
      const thumb = item.querySelector("img");
      thumb.onload = () => {
        if (i === 0 && item.isConnected) cover.src = href;
      };
      thumb.onerror = () => {
        if (!item.isConnected) return;
        item.querySelector(".small-image").textContent = "未加载";
        item.querySelector(".image-error").textContent = "加载失败，请更换可访问的链接或移除。";
      };
      thumb.src = href;
    });
  }
  cover.onerror = () => {
    if (cover.getAttribute("src") !== emptyCover) cover.src = emptyCover;
  };
  input.addEventListener("input", () => {
    // 排序立即同步，等一小段输入停顿后再加载外部图片。
    clearTimeout(timer);
    list.replaceChildren();
    if (demo) demo.hidden = !!input.value.trim();
    timer = setTimeout(render, 260);
  });
  function replace(urls, message) {
    input.value = urls.join("\n");
    input.dispatchEvent(new Event("input", { bubbles: true }));
    render();
    status.textContent = message;
  }
  if (demo) demo.onclick = () => {
    if (input.value.trim()) return;
    const urls = samples[guideType(fields.category_id)].map((key) => "/market/assets/" + key + ".svg");
    replace(urls, "已添加两张演示图片");
    input.focus();
  };
  list.onclick = (event) => {
    const control = event.target.closest("button[data-move]");
    if (!control || control.disabled || form.hasAttribute("aria-busy")) return;
    const from = Number(control.closest("li").dataset.index);
    const move = control.dataset.move;
    const urls = pictures().map((image) => image.src);
    const [url] = urls.splice(from, 1);
    const to = { up: from - 1, down: from + 1, first: 0, remove: Math.min(from, urls.length - 1) }[move];
    if (move !== "remove") urls.splice(to, 0, url);
    replace(urls, move === "remove" ? `已移除第 ${from + 1} 张图片` : `图片已移至第 ${to + 1} 位`);
    const item = list.children[to];
    const next = item?.querySelector(`[data-move="${move}"]`) || item?.querySelector("button") || input;
    next.focus();
  };
  render();
}
