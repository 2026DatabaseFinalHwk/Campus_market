import { icon } from "../shared/nav.js";
import { api, imagePath, mock } from "./service.js";
import { guideType, priceLabel } from "./listing.js";
import { maxFileMB, maxPictures, preparePhoto } from "./image-files.js";

const emptyCover = "/market/assets/empty.svg";
const samples = {
  book: ["book", "english"],
  digital: ["phones", "camera"],
  other: ["bag", "mug"],
};

export function mediaFields() {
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
        <label for="image-input">商品图片 <small id="image-count"></small></label>
        <button type="button" class="demo-images">使用示例图</button>
      </div>
      <label class="photo-picker" id="photo-picker">
        <input id="image-input" type="file" accept="image/*" multiple
          aria-label="选择商品图片" aria-describedby="image-help image-note">
        <svg width="30" height="30" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M18 6H7a3 3 0 0 0-3 3v16a3 3 0 0 0 3 3h18a3 3 0 0 0 3-3V14M4 22l6-6 6 6 5-5 7 7M25 3v8m-4-4h8"/>
          <circle cx="16" cy="12" r="2"/>
        </svg>
        <span><strong>选择图片</strong><small class="picker-hint">可多选，也可拖入图片</small></span>
      </label>
      <small id="image-help">首张为封面，单张限 ${maxFileMB}&nbsp;MB。建议用 JPG、PNG 或 WebP。</small>
      <small id="image-note">${mock
        ? "本机模拟保存，照片不会上传到网络。"
        : "点击发布或保存时上传压缩后的照片。请使用不含个人信息的图片。"}</small>
      ${mock ? "" : `<details class="web-photo">
        <summary>使用已有图片网址</summary>
        <div class="row"><input type="text" inputmode="url" autocomplete="off" placeholder="https:// 或站内路径" aria-label="已有图片网址">
        <button class="btn light" type="button">添加</button></div>
      </details>`}
      <div id="image-status" role="status"></div>
      <div id="file-errors" class="image-error" role="alert"></div>
      <ol class="image-list" aria-label="图片顺序"></ol>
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
      <small class="image-error" role="status">${href ? "" : "图片已失效，请移除后重选。"}</small>
      <div class="photo-actions">
        ${index > 0 ? button("first", "设为封面") + button("up", "上移") : ""}
        ${index < count - 1 ? button("down", "下移") : ""}
        ${button("remove", "移除")}
      </div>
    </div>
  </li>`;
}

function setupCard(form) {
  const fields = form.elements;
  const card = form.querySelector(".preview-card");
  function update() {
    card.querySelector("h3").textContent = fields.title.value.trim() || "商品名称";
    card.querySelector(".campus span").textContent = fields.campus.value || "待选校区";
    card.querySelector(".preview-price").innerHTML = priceLabel(fields.price.value, "待填写价格");
    const tag = card.querySelector(".tag");
    tag.textContent = fields.listing_tag.value.trim();
    tag.hidden = !tag.textContent;
  }
  form.addEventListener("input", (e) => {
    if (["title", "price", "listing_tag", "campus"].includes(e.target.name)) update();
  });
  fields.campus.addEventListener("change", update);
  update();
}

export function setupMedia(form, original) {
  setupCard(form);
  const input = form.querySelector("#image-input");
  const picker = form.querySelector("#photo-picker");
  const cover = form.querySelector(".preview-image");
  const list = form.querySelector(".image-list");
  const status = form.querySelector("#image-status");
  const errors = form.querySelector("#file-errors");
  const demo = form.querySelector(".demo-images");
  const web = form.querySelector(".web-photo input");
  const submit = form.querySelector('[type="submit"]');
  const pictures = original.map((src) => ({ src, href: imagePath(src) }));
  let processing = false;
  const busy = () => processing || form.hasAttribute("aria-busy");

  function render(message = "") {
    form.querySelector("#image-count").textContent = `${pictures.length} / ${maxPictures}`;
    form.querySelector(".picker-hint").textContent = pictures.length >= maxPictures
      ? "已达上限，可先移除图片"
      : matchMedia("(pointer: coarse)").matches ? "可从相册选择多张照片" : "可多选，也可拖入图片";
    form.querySelector("output").textContent = "";
    status.textContent = message;
    errors.textContent = "";
    if (demo) demo.hidden = pictures.length > 0;
    input.disabled = pictures.length >= maxPictures || processing;
    list.innerHTML = pictures.map((image, i) => row(image, i, pictures.length)).join("");
    cover.src = pictures[0]?.href || emptyCover;
    pictures.forEach((image, i) => {
      const { href } = image;
      if (!href) return;
      const item = list.children[i];
      const thumb = item.querySelector("img");
      // 仅校验本次新添加的网址。旧图暂时不可用时，卖家仍可修改原商品。
      if (image.webState) {
        image.webState = "loading";
        thumb.onload = () => {
          if (item.isConnected) image.webState = "ready";
        };
      }
      thumb.onerror = () => {
        if (!item.isConnected) return;
        if (image.webState) image.webState = "failed";
        item.querySelector(".small-image").textContent = "未加载";
        item.querySelector(".image-error").textContent = "加载失败，请重新选择或移除。";
      };
      thumb.src = href;
    });
  }
  cover.onerror = () => {
    if (cover.getAttribute("src") !== emptyCover) cover.src = emptyCover;
  };

  async function addFiles(files) {
    if (busy() || !files.length) return;
    processing = true;
    submit.disabled = input.disabled = true;
    picker.setAttribute("aria-busy", "true");
    errors.textContent = "";
    const skipped = [];
    const start = pictures.length;
    const actions = [...list.querySelectorAll("button")];
    actions.forEach((button) => (button.disabled = true));
    if (demo) demo.disabled = true;
    try {
      // 依次解码，避免手机同时展开多张高分辨率原图。
      for (const [index, file] of files.entries()) {
        if (pictures.length >= maxPictures) {
          skipped.push(`最多添加 ${maxPictures} 张，已跳过剩余图片`);
          break;
        }
        status.textContent = `正在处理第 ${index + 1} 张图片…`;
        try {
          const blob = await preparePhoto(file);
          pictures.push({ blob, href: URL.createObjectURL(blob) });
        } catch (error) {
          skipped.push(`第 ${index + 1} 张：${error.message}`);
        }
      }
    } finally {
      processing = false;
      submit.disabled = false;
      if (demo) demo.disabled = false;
      picker.removeAttribute("aria-busy");
      const total = pictures.length - start;
      render(total ? `已添加 ${total} 张图片${mock ? "" : "，提交时上传"}` : "");
      errors.textContent = skipped.join("。");
    }
  }
  input.onchange = () => {
    const files = Array.from(input.files);
    input.value = ""; // 移除后可以再次选择同一个文件。
    addFiles(files);
  };
  picker.ondragover = (e) => {
    e.preventDefault();
    if (!busy()) picker.classList.add("dragging");
  };
  picker.ondragleave = () => picker.classList.remove("dragging");
  picker.ondrop = (e) => {
    e.preventDefault();
    picker.classList.remove("dragging");
    addFiles(Array.from(e.dataTransfer.files));
  };

  if (demo) demo.onclick = () => {
    if (busy() || pictures.length) return;
    for (const key of samples[guideType(form.elements.category_id)]) {
      const src = "/market/assets/" + key + ".svg";
      pictures.push({ src, href: imagePath(src) });
    }
    render("已添加两张演示图片");
  };
  if (web) {
    const addLink = () => {
      if (busy()) return;
      const src = web.value.trim();
      if (pictures.length >= maxPictures) {
        errors.textContent = `最多添加 ${maxPictures} 张，请先移除图片。`;
      } else if (src.length > 1024 || !/^(https?:\/\/[^/]|\/(?!\/))/i.test(src) || !imagePath(src)) {
        errors.textContent = "请输入有效的 http、https 或站内路径，最多 1024 个字符。";
      } else {
        pictures.push({ src, href: imagePath(src), webState: "loading" });
        web.value = "";
        render("已添加网络图片");
      }
    };
    web.nextElementSibling.onclick = addLink;
    web.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        addLink();
      }
    };
  }

  list.onclick = (event) => {
    const control = event.target.closest("button[data-move]");
    if (!control || control.disabled || busy()) return;
    const from = Number(control.closest("li").dataset.index);
    const move = control.dataset.move;
    const [image] = pictures.splice(from, 1);
    const to = { up: from - 1, down: from + 1, first: 0, remove: Math.min(from, pictures.length - 1) }[move];
    if (move !== "remove") pictures.splice(to, 0, image);
    else if (image.blob) URL.revokeObjectURL(image.href);
    render(move === "remove" ? `已移除第 ${from + 1} 张图片` : `图片已移至第 ${to + 1} 位`);
    const item = list.children[to];
    const next = item?.querySelector(`[data-move="${move}"]`) || item?.querySelector("button") || input;
    next.focus();
  };
  window.addEventListener("pagehide", () => {
    for (const image of pictures) if (image.blob) URL.revokeObjectURL(image.href);
  }, { once: true });
  render();

  return async () => {
    if (processing) throw Error("请等待图片处理完成");
    if (web?.value.trim()) throw Error("图片网址尚未添加，请点添加或清空输入框");
    if (pictures.some((image) => !image.href)) throw Error("请移除失效的图片后再提交");
    const failed = pictures.findIndex((image) => image.webState === "failed");
    if (failed !== -1) throw Error(`第 ${failed + 1} 张网络图片加载失败，请移除或更换网址`);
    if (pictures.some((image) => image.webState === "loading"))
      throw Error("网络图片仍在加载，请稍后再提交或移除该图片");
    if (mock) return pictures.map(({ src, blob }) => blob || src);
    // 保留用户排好的顺序。重试时复用已经上传成功的地址。
    try {
      for (const [i, image] of pictures.entries()) {
        if (!image.blob || image.src) continue;
        status.textContent = `正在上传第 ${i + 1} 张图片…`;
        const result = await api("/api/images", { method: "POST", body: image.blob });
        if (!result?.image_url) throw Error("未收到图片地址，请重试");
        image.src = result.image_url;
      }
      return pictures.map(({ src }) => src);
    } finally {
      status.textContent = "";
    }
  };
}
