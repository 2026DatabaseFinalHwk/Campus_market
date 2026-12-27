// 仅在用户打开大图时创建对话框。复用已通过图片路径校验的图片元素。
function viewer(multiple) {
  const dialog = document.createElement("dialog");
  dialog.className = "photo-viewer";
  dialog.setAttribute("aria-label", "商品大图");
  dialog.innerHTML = `<div class="photo-toolbar">
    <span aria-live="polite"></span>
    <button type="button" class="photo-close" autofocus aria-label="关闭大图">×</button>
  </div>
  <div class="photo-stage"></div>
  ${multiple ? `<button type="button" class="photo-prev" aria-label="上一张">‹</button>
    <button type="button" class="photo-next" aria-label="下一张">›</button>` : ""}`;
  dialog.querySelector(".photo-close").onclick = () => dialog.close();
  dialog.onclick = (event) => {
    if (event.target === dialog) dialog.close();
  };
  dialog.onclose = () => dialog.remove();
  return dialog;
}

function swipe(stage, step) {
  let start;
  stage.ontouchstart = (event) => {
    start = event.touches.length === 1 ? event.touches[0] : null;
  };
  stage.ontouchcancel = () => { start = null; };
  stage.ontouchend = (event) => {
    if (!start || event.touches.length || window.visualViewport?.scale > 1) return;
    const end = event.changedTouches[0];
    const dx = end.clientX - start.clientX;
    const dy = end.clientY - start.clientY;
    start = null;
    if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy) * 1.5) step(dx < 0 ? 1 : -1);
  };
}

export function bindGallery(root) {
  const cover = root.querySelector(".view-photo");
  const hero = cover.querySelector("img");
  const thumbs = [...root.querySelectorAll(".thumbs button")];
  const counter = cover.querySelector(".zoom-hint span");
  let index = 0;
  const count = () => `${index + 1} / ${thumbs.length || 1}`;
  function select(i) {
    index = i;
    const image = thumbs[i].querySelector("img").cloneNode();
    image.alt = hero.alt;
    image.loading = "eager";
    cover.querySelector("img").replaceWith(image);
    thumbs.forEach((button, n) => button.setAttribute("aria-pressed", n === i));
    counter.textContent = count();
    const strip = thumbs[i].parentElement;
    const bounds = thumbs[i].getBoundingClientRect();
    const frame = strip.getBoundingClientRect();
    if (bounds.left < frame.left) strip.scrollLeft += bounds.left - frame.left;
    if (bounds.right > frame.right) strip.scrollLeft += bounds.right - frame.right;
  }
  thumbs.forEach((button, i) => { button.onclick = () => select(i); });

  cover.onclick = () => {
    const dialog = viewer(thumbs.length > 1);
    const stage = dialog.querySelector(".photo-stage");
    function refresh() {
      dialog.querySelector(".photo-toolbar span").textContent = count();
      stage.replaceChildren(cover.querySelector("img").cloneNode());
    }
    if (thumbs.length > 1) {
      const step = (delta) => {
        select((index + delta + thumbs.length) % thumbs.length);
        refresh();
      };
      dialog.querySelector(".photo-prev").onclick = () => step(-1);
      dialog.querySelector(".photo-next").onclick = () => step(1);
      dialog.onkeydown = (event) => {
        if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
          event.preventDefault();
          step(event.key === "ArrowLeft" ? -1 : 1);
        }
      };
      swipe(stage, step);
    }
    refresh();
    root.append(dialog);
    dialog.showModal(); // 浏览器原生处理焦点约束、Esc 关闭与焦点恢复。
  };
}
