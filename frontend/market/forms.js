import { esc } from "../shared/nav.js";
import { api, mock, params, returnAfterAuth, verification } from "./service.js";
import { categories } from "./products.js";
export { auth, verify, editor };

function mount({ app, run }, title, content, label, submit, wide = false) {
  app.innerHTML = `<section class="panel ${wide ? "wide" : "narrow"}"><h1>${title}</h1>
    <form class="fields">${content}<output role="alert"></output><button class="btn" type="submit">${label}</button></form></section>`;
  const form = app.querySelector("form");
  const button = form.querySelector("[type=submit]");
  form.oninput = () => {
    form.querySelector("output").textContent = "";
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    run(button, () => submit(Object.fromEntries(new FormData(form))));
  };
  return form;
}
function auth(context, register = false, username = "") {
  if (context.user) return returnAfterAuth();
  const form = mount(
    context,
    register ? "注册校园集市" : "登录校园集市",
    `
    ${mock ? "<aside>本地演示，请使用虚构信息。<br>体验账号 buyer，密码 demo</aside>" : ""}
    <label>用户名<input name="username" value="${esc(username)}" autocomplete="username" maxlength="50" required></label>
    ${register ? '<label>昵称<input name="nickname" maxlength="50" required></label>' : ""}
    <label>密码<input name="password" type="password" autocomplete="${register ? "new" : "current"}-password" required></label>`,
    register ? "注册" : "登录",
    async (data) => {
      data.username = data.username.trim();
      if (!data.username || (register && !data.nickname.trim())) throw Error("请填写用户名和昵称");
      if (register) {
        data.nickname = data.nickname.trim();
        await api("/api/register", { method: "POST", body: data });
        auth(context, false, data.username);
        return context.toast("注册成功，请用新账号登录");
      }
      await api("/api/login", { method: "POST", body: data });
      await api("/api/me");
      returnAfterAuth();
    },
  );
  form.insertAdjacentHTML(
    "afterend",
    `<button class="switch">${register ? "已有账号，去登录" : "没有账号？立即注册"}</button>`,
  );
  form.nextElementSibling.onclick = () => auth(context, !register);
}

function verify(context) {
  if (context.user.is_verified) {
    context.app.innerHTML = `<section class="panel narrow"><h1>${verification(context.user)}</h1>
    <p>当前账号已取得交易资格。</p><button class="btn">返回</button></section>`;
    context.app.querySelector("button").onclick = returnAfterAuth;
    return;
  }
  const form = mount(
    context,
    "校园邮箱认证",
    `
    <aside>${mock ? "模拟模式不会发送邮件。请填入如 lin@campus.example 的虚构地址，获取后输入 123456。" : "请使用学校分配的邮箱收取验证码。"}</aside>
    <label>校园邮箱<input type="email" name="school_email" required maxlength="254"></label>
    <label>验证码<span class="row"><input name="code" autocomplete="one-time-code" required><button type="button" class="btn light">获取验证码</button></span></label>`,
    "确认认证",
    async (data) => {
      await api("/api/verification/email/confirm", { method: "POST", body: data });
      const profile = await api("/api/me");
      if (!profile.is_verified) throw Error("认证状态尚未更新，请稍后重试");
      returnAfterAuth();
    },
  );
  const send = form.querySelector("[type=button]");
  send.onclick = () =>
    context.run(send, async () => {
      if (!form.elements.school_email.reportValidity()) return;
      await api("/api/verification/email/send", {
        method: "POST",
        body: { school_email: form.elements.school_email.value },
      });
      context.toast(mock ? "演示验证码为 123456" : "验证码已发送，请查收邮件");
      form.elements.code.focus();
    });
}

async function editor(context) {
  const id = params.get("product_id");
  if (id !== null && !/^[1-9]\d*$/.test(id)) throw Error("商品编号无效");
  const [groups, p] = await Promise.all([categories(), id ? api("/api/products/" + id) : {}]);
  if (
    id &&
    (Number(p.seller_id) !== Number(context.user.user_id) ||
      !["on_sale", "offline"].includes(p.status))
  )
    throw Error("只能编辑自己在售或已下架的商品");
  mount(
    context,
    id ? "编辑商品" : "发布闲置",
    `
    <label>商品名称<input name="title" required maxlength="120" value="${esc(p.title)}" placeholder="例如，数据库教材"></label>
    <div class="pair"><label>分类<select name="category_id" required><option value="">选择分类</option>
      ${groups.map((g) => `<option value="${Number(g.category_id)}" ${g.category_id == p.category_id ? "selected" : ""}>${esc(g.category_name)}</option>`).join("")}</select></label>
    <label>价格（元）<input name="price" inputmode="decimal" required value="${esc(p.price)}" placeholder="0.00"></label></div>
    <label>商品描述<textarea name="description" rows="4" required placeholder="使用情况、配件和校内交接地点">${esc(p.description)}</textarea></label>
    <label>标签（选填）<input name="listing_tag" maxlength="50" value="${esc(p.listing_tag)}" placeholder="例如，附笔记"></label>
    <label>图片链接（选填）<textarea name="image_urls" rows="3" placeholder="每行一个 http 或 https 地址，首张为封面">${esc((p.image_urls || []).join("\n"))}</textarea></label>`,
    id ? "保存修改" : "确认发布",
    async (data) => {
      const amount = data.price.trim();
      if (!/^\d{1,8}(\.\d{1,2})?$/.test(amount))
        throw Error("请输入非负金额，整数最多 8 位，小数最多 2 位");
      const images = data.image_urls
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
      for (const src of images) {
        if (
          src.length > 1024 ||
          !/^(https?:\/\/|\/(?!\/))/i.test(src) ||
          !URL.canParse(src, location.origin)
        )
          throw Error("图片地址须为有效的 http、https 或站内路径，每条最多 1024 字符");
      }
      const body = {
        title: data.title.trim(),
        description: data.description.trim(),
        category_id: Number(data.category_id),
        price: Number(amount).toFixed(2),
        listing_tag: data.listing_tag.trim() || null,
        image_urls: images,
      };
      if (!body.title || !body.description) throw Error("名称和描述不能为空");
      await api(id ? "/api/products/" + id : "/api/products", {
        method: id ? "PATCH" : "POST",
        body,
      });
      location.replace("/market/mine.html");
    },
    true,
  );
}
