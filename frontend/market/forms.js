import { esc } from "../shared/nav.js";
import {
  api,
  mock,
  params,
  returnAfterAuth,
  verification,
  productId,
} from "./service.js";
import { categories } from "./products.js";
import { campuses, readCampus, withCampus } from "./campuses.js";
import { amountOf, setupGuide } from "./listing.js";
import { imageUrls, mediaFields, setupMedia } from "./photos.js";
export { auth, verify, editor };

function mount({ app, run }, title, content, label, submit, wide = false) {
  app.innerHTML = `<section class="panel ${wide ? "wide" : "narrow"}"><h1>${title}</h1>
    <form class="fields" method="post">${content}<output role="alert"></output><button class="btn" type="submit">${label}</button></form></section>`;
  const form = app.querySelector("form");
  const button = form.querySelector("[type=submit]");
  form.oninput = () => {
    form.querySelector("output").textContent = "";
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    if (form.getAttribute("aria-busy") === "true") return;
    const values = Object.fromEntries(new FormData(form));
    run(button, async () => {
      form.setAttribute("aria-busy", "true");
      const fields = [
        ...form.querySelectorAll("input, textarea, select, button[type=button]"),
      ].filter((field) => !field.disabled);
      fields.forEach((field) => (field.disabled = true));
      try {
        await submit(values);
        button.dataset.leaving = "true";
      } finally {
        form.removeAttribute("aria-busy");
        if (!form.dataset.confirming) fields.forEach((field) => (field.disabled = false));
      }
    });
  };
  return form;
}
// 登录或核验已经成功后，重试只读取会话，不重复发起登录或消耗验证码。
async function confirmSession(form, requireVerified) {
  form.dataset.confirming = "true";
  const secret = form.querySelector("input[type=password],input[name=code]");
  if (secret) secret.value = "";
  form.querySelector("[type=submit]").textContent = "重新读取账号状态";
  const profile = await api("/api/me").catch((error) => {
    if (error.status === 401 && !requireVerified) {
      // 登录响应成功但会话未建立时，让用户能重新登录。
      delete form.dataset.confirming;
      form.querySelectorAll("input").forEach((field) => (field.disabled = false));
      form.querySelector("[type=submit]").textContent = "登录";
      throw Error("登录会话已失效，请重新输入密码");
    }
    throw error;
  });
  if (requireVerified && !profile.is_verified) throw Error("认证状态尚未更新，请稍后重试");
  returnAfterAuth(profile);
}
function auth(context, register = false, username = "") {
  if (context.user) return returnAfterAuth(context.user);
  const form = mount(
    context,
    register ? "注册中大集市" : "登录中大集市",
    `
    ${mock ? "<aside>本地演示，请使用虚构信息。<br>体验账号 buyer，密码 demo</aside>" : ""}
    <label>用户名<input name="username" value="${esc(username)}" autocomplete="username" maxlength="50" required></label>
    ${register ? '<label>昵称<input name="nickname" maxlength="50" required></label>' : ""}
    <label>密码<input name="password" type="password" autocomplete="${register ? "new" : "current"}-password" required></label>`,
    register ? "注册" : "登录",
    async (data) => {
      if (form.dataset.confirming) return confirmSession(form, false);
      data.username = data.username.trim();
      if (!data.username || (register && !data.nickname.trim())) throw Error("请填写用户名和昵称");
      if (register) {
        data.nickname = data.nickname.trim();
        await api("/api/register", { method: "POST", body: data });
        auth(context, false, data.username);
        return context.toast("注册成功，请用新账号登录");
      }
      await api("/api/login", { method: "POST", body: data });
      return confirmSession(form, false);
    },
  );
  form.insertAdjacentHTML(
    "afterend",
    `<button class="switch">${register ? "已有账号，去登录" : "没有账号？立即注册"}</button>`,
  );
  form.nextElementSibling.onclick = () => {
    if (!form.hasAttribute("aria-busy")) auth(context, !register);
  };
}

function verify(context) {
  if (context.user.is_verified) {
    context.app.innerHTML = `<section class="panel narrow"><h1>${verification(context.user)}</h1>
    <p>当前账号已取得交易资格。</p><button class="btn">返回</button></section>`;
    context.app.querySelector("button").onclick = () => returnAfterAuth(context.user);
    return;
  }
  const form = mount(
    context,
    "校园邮箱认证",
    `
    <aside>${mock ? "模拟模式不会发送邮件。请填入如 lin@campus.example 的虚构地址，获取后输入 123456。" : "中山大学在读学生邮箱格式为 NetID@mail2.sysu.edu.cn。请使用本人的校园邮箱收取验证码。"}</aside>
    <label>校园邮箱<input type="email" name="school_email" required maxlength="100"></label>
    <label>验证码<span class="row"><input name="code" autocomplete="one-time-code" required><button type="button" class="btn light">获取验证码</button></span></label>`,
    "确认认证",
    async (data) => {
      if (form.dataset.confirming) return confirmSession(form, true);
      data.code = data.code.trim();
      if (!data.code) throw Error("请输入验证码");
      await api("/api/verification/email/confirm", { method: "POST", body: data });
      return confirmSession(form, true);
    },
  );
  const send = form.querySelector("[type=button]");
  send.onclick = () =>
    context.run(send, async () => {
      const email = form.elements.school_email;
      if (form.hasAttribute("aria-busy") || !email.reportValidity()) return;
      form.setAttribute("aria-busy", "true");
      email.readOnly = true;
      const confirmButton = form.querySelector("[type=submit]");
      confirmButton.disabled = true;
      try {
        const result = await api("/api/verification/email/send", {
          method: "POST",
          body: { school_email: email.value },
        });
        if (!result?.sent) throw Error("验证码未发出，请稍后重试");
      } finally {
        email.readOnly = false;
        confirmButton.disabled = false;
        form.removeAttribute("aria-busy");
      }
      context.toast(mock ? "演示验证码为 123456" : "验证码已发送，请查收邮件");
      form.elements.code.focus();
    });
}

async function editor(context) {
  const id = params.has("product_id") ? productId(params.get("product_id")) : null;
  const [groups, p] = await Promise.all([categories(), id ? api("/api/products/" + id) : {}]);
  if (
    id &&
    (productId(p.product_id) !== id ||
      Number(p.seller_id) !== Number(context.user.user_id) ||
      !["on_sale", "offline"].includes(p.status))
  )
    throw Error("只能编辑自己在售或已下架的商品");
  const { campus, description } = readCampus(p.description);
  const original = p.image_urls || [];
  const form = mount(
    context,
    id ? "编辑商品" : "发布闲置",
    `
    <section class="listing-main" aria-label="商品信息">
    <label>商品名称<input name="title" required maxlength="120" value="${esc(p.title)}" placeholder="例如，数据库教材"></label>
    <div class="pair"><label>分类<select name="category_id" required><option value="">选择分类</option>
      ${groups.map((g) => `<option value="${Number(g.category_id)}" ${g.category_id == p.category_id ? "selected" : ""}>${esc(g.category_name)}</option>`).join("")}</select></label>
    <label>价格（元）<input name="price" inputmode="decimal" required value="${esc(p.price)}" placeholder="填 0 表示免费赠送"></label></div>
    <div class="pickup">
      <label>交易地点<select name="campus" required aria-describedby="campus-info">
        <option value="" disabled ${campus ? "" : "selected"}>请选择交易校区</option>
        ${[...campuses.keys()].map((name) => `<option value="${name}" ${campus === name ? "selected" : ""}>${name}</option>`).join("")}
      </select></label>
      <small id="campus-info" class="sub" role="status"></small>
    </div>
    <div class="description-field">
      <div class="field-heading">
        <label for="description">商品描述</label>
        <button type="button" class="insert-guide"></button>
      </div>
      <div class="defect-note"><strong>瑕疵提示</strong><span id="defect-tip"></span></div>
      <textarea id="description" name="description" rows="6" required aria-describedby="defect-tip guide-help"
        placeholder="介绍商品的使用情况、配件和公共交接点，请勿填写宿舍门牌或电话">${esc(description)}</textarea>
      <small id="guide-help">模板会补充到原文末尾，空白提示行不会发布。</small>
    </div>
    <label>标签（选填）<input name="listing_tag" maxlength="50" value="${esc(p.listing_tag)}" placeholder="例如，附笔记"></label>
    </section>
    ${mediaFields(original)}`,
    id ? "保存修改" : "确认发布",
    async (data) => {
      const amount = amountOf(data.price);
      if (!amount)
        throw Error("请输入非负金额，整数最多 8 位，小数最多 2 位");
      const images = imageUrls(data.image_urls, original);
      const body = {
        title: data.title.trim(),
        description: withCampus(cleanDescription(data.description), data.campus),
        category_id: Number(data.category_id),
        price: amount,
        listing_tag: data.listing_tag.trim() || null,
        image_urls: images,
      };
      if (!body.title) throw Error("请填写商品名称");
      if (new TextEncoder().encode(body.description).length > 65535)
        throw Error("描述超过数据库容量，请适当缩短");
      await api(id ? "/api/products/" + id : "/api/products", {
        method: id ? "PATCH" : "POST",
        body,
      });
      location.replace("/market/mine.html");
    },
    true,
  );
  const cleanDescription = setupGuide(form);
  setupMedia(form, original);
  const select = form.elements.campus;
  function showDistrict() {
    const district = campuses.get(select.value);
    form.querySelector("#campus-info").textContent = district
      ? district + " · 请约在校内公共区域面交"
      : "南、北、东校园均属广州校区，请选实际面交地点。";
  }
  select.addEventListener("change", showDistrict);
  showDistrict();
}
