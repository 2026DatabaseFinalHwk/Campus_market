import { esc, icon } from "../shared/nav.js";
import { canTrade, managementOnly } from "../shared/account.js";
import {
  api,
  back,
  mock,
  params,
  returnAfterAuth,
  verification,
  productId,
} from "./service.js";
import { categories } from "./products.js";
import { campuses, readCampus, withCampus } from "./campuses.js";
import { amountOf, conditions, listingTraits, setupGuide } from "./listing.js";
import { mediaFields, setupMedia } from "./photos.js";
export { auth, verify, editor };

function mount({ app, run }, title, content, label, submit, wide = false) {
  app.innerHTML = `<section class="panel ${wide ? "wide" : "narrow"}"><h1>${title}</h1>
    <form class="fields" method="post">${content}<output role="alert"></output><button class="btn" type="submit">${label}</button></form></section>`;
  return bindForm(app.querySelector("form"), run, submit);
}

function bindForm(form, run, submit) {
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
async function confirmSession(form, requireVerified, onExpired) {
  form.dataset.confirming = "true";
  form.querySelectorAll("input[type=password],input[name=code]").forEach((field) => {
    field.value = "";
  });
  form.querySelector("[type=submit]").textContent = "重新读取账号状态";
  const profile = await api("/api/me").catch((error) => {
    if (error.status === 401 && onExpired) {
      onExpired();
      return null;
    }
    if (error.status === 401 && !requireVerified) {
      // 登录响应成功但会话未建立时，让用户能重新登录。
      delete form.dataset.confirming;
      form.querySelectorAll("input, select").forEach((field) => (field.disabled = false));
      form.querySelector("[type=submit]").textContent = "登录";
      throw Error("登录会话已失效，请重新输入密码");
    }
    throw error;
  });
  if (!profile) return;
  if (requireVerified && !profile.is_verified) throw Error("认证状态尚未更新，请稍后重试");
  returnAfterAuth(profile);
}

const trialRoles = [
  { role: "buyer", label: "测试买家", symbol: "bag" },
  { role: "seller", label: "测试卖家", symbol: "plus" },
];

function publicPasswords(options) {
  const input = options.public_trials;
  if (!input || !options.pilot || options.demo || options.sysu_sso || options.email_registration) return null;
  const result = {};
  for (const { role } of trialRoles) {
    const value = input["demo_" + role];
    if (typeof value !== "string" || !value.trim() || value.length > 128) return null;
    result[role] = value;
  }
  return result;
}

function addDemoPicker(form, pilot = false, passwords = null) {
  const cards = trialRoles.map(({ role, label, symbol }) =>
    `<button type="button" data-role="${role}">
       <strong>${icon(symbol)}${label}<i aria-hidden="true">✓</i></strong>
       <small>demo_${role}</small>
       ${passwords ? `<span class="trial-pass"><span>密码</span><code>${esc(passwords[role])}</code></span>` : ""}
     </button>`).join("");
  form.insertAdjacentHTML("beforebegin", pilot ? `
    <div class="role-picker pilot-picker" role="group" aria-label="填入内测账号">${cards}</div>`
    : `<div class="role-picker" role="group" aria-label="填入演示用户名">
      <span>演示账号</span>
      <button type="button" data-role="buyer">买家</button>
      <button type="button" data-role="seller">卖家</button>
    </div><p class="role-hint">选角色填入用户名，再输入首次启动时设置的演示密码。</p>`);
  const buttons = form.parentElement.querySelectorAll(".role-picker button");
  const { username: name, password } = form.elements;
  name.autocapitalize = "none";
  name.spellcheck = false;
  let filled;
  const sync = () => buttons.forEach(b => {
    const role = b.dataset.role;
    const match = name.value === "demo_" + role && (!passwords || password.value === passwords[role]);
    b.setAttribute("aria-pressed", String(match));
  });
  buttons.forEach(b => {
    b.onclick = () => {
      if (name.disabled || password.disabled || form.dataset?.confirming) return;
      const role = b.dataset.role;
      name.value = "demo_" + role;
      filled = passwords?.[role] || "";
      password.value = filled;
      form.querySelector("output").textContent = "";
      sync();
      if (filled) form.querySelector("[type=submit]").focus({ preventScroll: true });
      else password.focus();
    };
  });
  name.addEventListener("input", () => {
    if (filled && password.value === filled) password.value = "";
    filled = "";
    sync();
  });
  if (passwords) password.addEventListener("input", sync);
  sync();
}

async function auth(context) {
  if (context.user) return returnAfterAuth(context.user);
  const options = mock ? {} : await api("/api/auth/options", { query: { include: "public_trials" } });
  if (options.sysu_sso) return renderSso(context, options);
  renderAuth(context, options);
}

const ssoErrors = new Map([
  ["denied", "本次认证已取消或未获授权，请重新登录。"],
  ["expired", "登录请求已过期，请在当前浏览器重新登录。"],
  ["unavailable", "学校认证服务暂时无法连接，请稍后重试。"],
  ["incomplete", "学校返回的身份资料不完整，集市暂时无法核验。请联系集市管理员检查授权字段。"],
  ["ineligible", "当前账号的用户类型或在校状态不符合在读学生条件。如有疑问，请联系集市管理员。"],
  ["conflict", "学校身份与已有账号冲突，请联系集市管理员。"],
  ["suspended", "集市账号已暂停使用，请联系集市管理员。"],
  ["failed", "本次认证未完成，请重新登录。"],
]);

function renderSso({ app, run }, options) {
  const enabled = options.sysu_sso === "enabled";
  const target = "/api/auth/sysu/login?return_to=" + encodeURIComponent(back);
  document.title = "登录 · 中山大学校园二手集市";
  app.innerHTML = `<section class="panel narrow sso-access">
    <h1>登录中大集市</h1>
    <p class="sso-note">${enabled
      ? "请在学校网站完成认证。首次通过在读学生核验后，集市会自动创建账号并登录。"
      : "统一身份认证尚待学校开通。你可以先浏览商品，发布和下单需要登录。"}</p>
    <p class="sso-error" role="alert" hidden></p>
    ${enabled ? `<a class="btn" href="${esc(target)}">中山大学统一身份认证登录</a>` : ""}
    <a class="${enabled ? "browse-link" : "btn"}" href="/">以访客身份浏览商品</a>
  </section>`;
  if (params.has("sso_error")) {
    const warning = app.querySelector(".sso-error");
    warning.textContent = ssoErrors.get(params.get("sso_error")) || ssoErrors.get("failed");
    warning.hidden = false;
  }
  if (options.pilot !== true) return;

  app.querySelector(".sso-access").insertAdjacentHTML("beforeend", `<details>
    <summary>使用内测账号登录</summary>
    <p class="role-hint" id="pilot-note">仅供集市测试使用。请勿输入学校 NetID 密码。</p>
    <form class="fields" method="post">
      <label>测试账号<input name="username" autocomplete="username" maxlength="50" required></label>
      <label>集市测试密码<input name="password" type="password" autocomplete="current-password" aria-describedby="pilot-note" maxlength="128" required></label>
      <output role="alert"></output>
      <button class="btn" type="submit">登录</button>
    </form>
  </details>`);
  const form = bindForm(app.querySelector("form"), run, async (data) => {
    if (!form.dataset.confirming) await api("/api/login", { method: "POST", body: data });
    return confirmSession(form, false);
  });
  form.elements.username.oninput = () => { form.elements.password.value = ""; };
}

function emailFields(options) {
  const domains = options.email_domains.map((domain) => "@" + domain).join(" 或 ");
  return `
    <label>校园邮箱
      <input type="email" name="school_email" required maxlength="100" autocomplete="email"
        autocapitalize="none" spellcheck="false" aria-describedby="mail-domains">
      <small id="mail-domains">支持 ${esc(domains)}</small>
    </label>
    <div class="mail-code">
      <label for="mail-code">邮箱验证码</label>
      <div class="row">
        <input id="mail-code" name="code" inputmode="numeric" autocomplete="one-time-code"
          required pattern="[0-9]{6}" maxlength="6" placeholder="6 位数字" aria-describedby="mail-status">
        <button type="button" class="btn light">发送验证码</button>
      </div>
      <small id="mail-status" role="status"></small>
    </div>
    <small class="mail-privacy">验证仅确认你可以使用该邮箱，无法核实在读学籍。</small>`;
}

// 注册和老用户补验使用不同接口。验证码只从输入框随提交发送，不保存到浏览器存储。
function setupMail(context, form, options, path) {
  form.classList.add("mail-fields");
  const { school_email: email, code } = form.elements;
  const send = form.querySelector(".mail-code button");
  const submit = form.querySelector("[type=submit]");
  const status = form.querySelector("#mail-status");
  let timer;
  const address = () => email.value.trim().toLowerCase();
  function countdown(result) {
    clearTimeout(timer);
    const seconds = result.expires_in || 300;
    const retryAt = Date.now() + 1000 * (result.retry_after || 60);
    const expiresAt = Date.now() + 1000 * seconds;
    const target = address();
    status.textContent = `验证码已发送，请在 ${Math.ceil(seconds / 60)} 分钟内回到本页填写。若未收到，请检查垃圾邮件。`;
    function update() {
      if (!form.isConnected || form.dataset.confirming) return;
      const left = Math.ceil((retryAt - Date.now()) / 1000);
      if (left <= 0 && !form.hasAttribute("aria-busy")) {
        send.disabled = false;
        send.textContent = "重新发送";
        timer = setTimeout(() => {
          if (form.isConnected && !form.dataset.confirming && address() === target) {
            status.textContent = "验证码已过期，请重新发送。";
          }
        }, expiresAt - Date.now());
        return;
      }
      send.disabled = true;
      send.textContent = `${Math.max(0, left)} 秒后重发`;
      timer = setTimeout(update, 1000);
    }
    update();
  }
  email.oninput = () => {
    email.setCustomValidity("");
    status.textContent = "";
    code.value = "";
  };
  send.onclick = async () => {
    if (form.hasAttribute("aria-busy") || send.disabled || !email.reportValidity()) return;
    const target = address();
    if (!options.email_domains.includes(target.split("@")[1])) {
      email.setCustomValidity("请使用下方列出的校园邮箱后缀");
      email.reportValidity();
      return;
    }
    let delivered;
    await context.run(send, async () => {
      form.setAttribute("aria-busy", "true");
      email.readOnly = submit.disabled = true;
      status.textContent = "";
      send.textContent = "发送中…";
      try {
        const result = await api(path, { method: "POST", body: { school_email: target } });
        if (!result?.sent) throw Error("验证码未发出，请稍后重试");
        delivered = result;
        code.value = "";
        code.focus();
      } finally {
        email.readOnly = submit.disabled = false;
        form.removeAttribute("aria-busy");
        send.textContent = "发送验证码";
      }
    });
    if (delivered) countdown(delivered);
  };
}

function renderAuth(context, options, register = false, username = "") {
  const mail = options.email_registration === true;
  const pilot = options.pilot === true && !mail;
  const registered = () => {
    renderAuth(context, options, false, form.elements.username.value.trim());
    context.toast("注册成功，请用新账号登录");
  };
  const form = mount(
    context,
    register ? "注册中大集市" : "登录中大集市",
    `
    ${mock ? "<aside>本地演示，请使用虚构信息。<br>体验账号 buyer，密码 demo</aside>" : ""}
    <label>${pilot || mail ? "集市用户名" : "用户名"}<input name="username" value="${esc(username)}" autocomplete="username" maxlength="50" required></label>
    ${register ? '<label>昵称<input name="nickname" autocomplete="nickname" maxlength="50" required></label>' : ""}
    <label>${pilot || mail ? "集市密码" : "密码"}${register && !mock ? "（8～128 位）" : ""}<input name="password" type="password" autocomplete="${register ? "new" : "current"}-password" ${register && mail ? 'minlength="8" maxlength="128"' : ""} required></label>
    ${register && mail ? emailFields(options) : ""}`,
    register ? (mail ? "验证并注册" : "注册") : "登录",
    async (data) => {
      if (form.dataset.confirming) return confirmSession(form, register, register ? registered : undefined);
      data.username = data.username.trim();
      if (!data.username || (register && !data.nickname.trim())) throw Error("请填写用户名和昵称");
      if (register) {
        data.nickname = data.nickname.trim();
        if (mail) {
          if (/^demo_/i.test(data.username)) throw Error("demo_ 开头的用户名仅供测试，请换一个用户名");
          data.school_email = data.school_email.trim().toLowerCase();
          data.code = data.code.trim();
        }
        await api("/api/register", { method: "POST", body: data });
        return mail ? confirmSession(form, true, registered) : registered();
      }
      await api("/api/login", { method: "POST", body: data });
      return confirmSession(form, false);
    },
  );
  if (pilot) {
    const passwords = publicPasswords(options);
    document.title = "内测登录 · 中山大学校园二手集市";
    form.parentElement.classList.add("pilot-access");
    form.insertAdjacentHTML("beforebegin", `<div class="pilot-welcome">
      <p>中山大学校园二手集市 · 课程内测</p>
      <a href="/">先逛逛商品 ${icon("arrow")}</a>
    </div>
    <div class="pilot-intro">
      <h2>内测账号</h2>
      <p class="role-hint">${passwords ? "点选身份，自动填入账号和密码" : "点选身份填写用户名，再输入内测密码"}</p>
    </div>`);
    addDemoPicker(form, true, passwords);
    form.elements.password.placeholder = "请输入集市密码";
    form.elements.username.placeholder = "请输入集市用户名";
    form.insertAdjacentHTML("afterend", `<p class="pilot-note">${passwords
      ? "账号由访客共用，订单和消息也会共享。仅限模拟交易，请勿填写个人信息或真实付款。"
      : "校方统一认证暂未开通，请勿输入学校密码。"}</p>`);
    return;
  }
  form.insertAdjacentHTML(
    "afterend",
    `<button class="switch">${register ? "已有账号，去登录" : "没有账号？立即注册"}</button>`,
  );
  if (mail) {
    document.title = (register ? "注册" : "登录") + " · 中山大学校园二手集市";
    form.parentElement.classList.add("mail-access");
    form.insertAdjacentHTML("beforebegin", `<p class="access-intro">${register
      ? "用校园邮箱注册后自动登录。请设置独立的集市密码，勿使用邮箱或 NetID 密码。"
      : "使用集市用户名和密码登录。首次使用请先通过校园邮箱注册。"}</p>`);
    form.parentElement.insertAdjacentHTML("beforeend", '<a class="browse-link" href="/">先逛逛 →</a>');
    if (register) setupMail(context, form, options, "/api/register/email/send");
  } else if (!register) {
    if (options.demo) addDemoPicker(form);
  }
  form.nextElementSibling.onclick = () => {
    if (!form.hasAttribute("aria-busy")) renderAuth(context, options, !register, form.elements.username.value.trim());
  };
}

function verify(context) {
  renderVerification(context);
}

function renderVerification(context) {
  const user = context.user;
  if ((user.email_registration || user.sysu_sso) && user.role === "admin") {
    context.app.innerHTML = '<section class="panel narrow"><h1>管理员账号</h1><p>管理员负责审核和处理交易争议。请切换到普通账号后再交易。</p><a class="btn" href="/trade/admin.html">进入管理后台</a></section>';
    return;
  }
  if (canTrade(context.user)) {
    context.app.innerHTML = `<section class="panel narrow"><h1>${verification(context.user)}</h1>
    <p>${user.is_test_account ? "该账号仅用于模拟交易，未核验学生身份。" :
      user.sysu_sso && user.verification_method === "sso" ? "已通过中山大学统一身份认证，确认在读学生身份。你可以发布和购买商品。" :
      user.email_registration && user.verification_method === "email" ? "你可以发布和购买商品。该验证仅确认校园邮箱的使用权，无法核实在读学籍。" : "当前账号已取得交易资格。"}</p><button class="btn">返回</button></section>`;
    context.app.querySelector("button").onclick = () => returnAfterAuth(context.user);
    return;
  }
  if (user.sysu_sso) {
    context.app.innerHTML = `<section class="panel narrow"><h1>尚未核验学生身份</h1>
      <p>${user.sysu_sso === "enabled" ? "请在个人中心退出当前账号，再通过中山大学统一身份认证登录。" : "统一身份认证尚待学校开通。你可以先浏览商品。"}</p>
      <a class="btn" href="/market/profile.html">前往个人中心</a></section>`;
    return;
  }
  if (user.email_registration) {
    const form = mount(context, "验证校园邮箱", emailFields(user), "确认验证", async (data) => {
      if (!form.dataset.confirming) {
        data.school_email = data.school_email.trim().toLowerCase();
        data.code = data.code.trim();
        await api("/api/verification/email/confirm", { method: "POST", body: data });
      }
      return confirmSession(form, true);
    });
    form.parentElement.classList.add("mail-access");
    form.insertAdjacentHTML("beforebegin", '<p class="access-intro">为当前集市账号验证校园邮箱后，就能发布和购买商品。</p>');
    setupMail(context, form, user, "/api/verification/email/send");
    return;
  }
  if (!mock && !context.user.demo_verification) {
    context.app.innerHTML = '<section class="panel narrow"><h1>校园邮箱认证</h1><p>当前尚未开放校园邮件服务。课堂练习请使用演示库。</p><a class="btn" href="/">返回集市</a></section>';
    return;
  }
  const form = mount(
    context,
    mock ? "校园邮箱认证" : "课堂演示认证",
    `
    <aside>${mock ? "模拟模式不会发送邮件。请填入如 lin@campus.example 的虚构地址，获取后输入 123456。" : "请填写虚构邮箱，如 lin@campus.example。验证码显示在启动网站的 PowerShell 窗口，5 分钟内有效。不会发送邮件。"}</aside>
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
      context.toast(mock ? "演示验证码为 123456" : "请到运行后端的 PowerShell 窗口查看验证码");
      form.elements.code.focus();
    });
}

async function editor(context) {
  const id = params.has("product_id") ? productId(params.get("product_id")) : null;
  if (!id && !mock && managementOnly(context.user)) {
    context.app.innerHTML = `<section class="panel narrow">
      <h1>请切换卖家账号</h1>
      <p>管理员负责处理交易争议。请退出后用有交易权限的普通账号发布闲置。</p>
      <a class="btn" href="/market/profile.html?api_mode=live">前往个人中心</a></section>`;
    return;
  }
  const [groups, p] = await Promise.all([categories(), id ? api("/api/products/" + id) : {}]);
  if (
    id &&
    (productId(p.product_id) !== id ||
      Number(p.seller_id) !== Number(context.user.user_id) ||
      !["on_sale", "offline"].includes(p.status))
  )
    throw Error("只能编辑自己在售或已下架的商品");
  if (p.moderation_reason != null)
    throw Error("管理员已限制展示此商品，暂时不能编辑。请到「我的发布」查看原因。");
  const { campus, description } = readCampus(p.description, p.campus);
  const original = p.image_urls || [];
  const form = mount(
    context,
    id ? "编辑商品" : "发布闲置",
    `
    <section class="listing-main" aria-label="商品信息">
    <label>商品名称<input name="title" required maxlength="120" value="${esc(p.title)}" placeholder="例如，数据库教材"></label>
    <div class="pair"><label>分类<select name="category_id" required><option value="">选择分类</option>
      ${groups.map((g) => `<option value="${Number(g.category_id)}" ${g.category_id == p.category_id ? "selected" : ""}>${esc(g.category_name)}</option>`).join("")}</select></label>
    <label>成色（选填）<select name="item_condition"><option value="">请选择成色</option>
      ${conditions.map((value) => `<option${p.item_condition === value ? " selected" : ""}>${value}</option>`).join("")}
    </select></label></div>
    <div class="pair">
      <label>价格（元）<input name="price" inputmode="decimal" required maxlength="11" value="${esc(p.price)}" placeholder="填 0 表示免费赠送"></label>
      <label>原价（元，选填）<input name="original_price" inputmode="decimal" maxlength="11" value="${esc(p.original_price)}" placeholder="购入时的价格"></label>
    </div>
    <label class="negotiation"><input type="checkbox" name="negotiable" ${p.negotiable ? "checked" : ""}>
      <span>接受议价</span><small class="sub" aria-live="polite"></small>
    </label>
    <div class="pickup">
      <label>交易地点<select name="campus" required aria-describedby="campus-info">
        <option value="" disabled ${campus ? "" : "selected"}>请选择交易校区</option>
        ${[...campuses.keys()].map((name) => `<option value="${name}" ${campus === name ? "selected" : ""}>${name}</option>`).join("")}
      </select></label>
      <small id="campus-info" class="sub" role="status"></small>
    </div>
    <label>面交地点（选填，公开显示）<input name="meetup_location" maxlength="100"
      value="${esc(p.meetup_location)}" placeholder="例如，图书馆正门。请勿填写电话或宿舍门牌"></label>
    <div class="description-field">
      <div class="field-heading">
        <label for="description">商品描述</label>
        <button type="button" class="insert-guide"></button>
      </div>
      <div class="defect-note"><strong>瑕疵提示</strong><span id="defect-tip"></span></div>
      <textarea id="description" name="description" rows="6" required aria-describedby="defect-tip guide-help"
        placeholder="介绍商品的使用情况、配件和瑕疵，请勿填写宿舍门牌或电话">${esc(description)}</textarea>
      <small id="guide-help">模板会补充到原文末尾，空白提示行不会发布。</small>
    </div>
    <label>标签（选填）<input name="listing_tag" maxlength="50" value="${esc(p.listing_tag)}" placeholder="例如，附笔记"></label>
    </section>
    ${mediaFields()}`,
    id ? "保存修改" : "确认发布",
    async (data) => {
      const amount = amountOf(data.price);
      if (!amount)
        throw Error("请输入非负金额，整数最多 8 位，小数最多 2 位");
      const originalPrice = data.original_price.trim() ? amountOf(data.original_price) : null;
      if (originalPrice === "") throw Error("原价应为非负金额，整数最多 8 位，小数最多 2 位");
      const detail = cleanDescription(data.description);
      if (!detail.trim()) throw Error("请填写商品描述");
      if (!campuses.has(data.campus)) throw Error("请选择交易校区");
      const body = {
        title: data.title.trim(),
        description: mock ? withCampus(detail, data.campus) : detail,
        ...(mock ? {} : { campus: data.campus }),
        category_id: Number(data.category_id),
        price: amount,
        original_price: originalPrice,
        item_condition: data.item_condition || null,
        negotiable: data.negotiable === "on" && amount !== "0.00",
        meetup_location: data.meetup_location.trim() || null,
        listing_tag: data.listing_tag.trim() || null,
      };
      if (!body.title) throw Error("请填写商品名称");
      if (new TextEncoder().encode(body.description).length > 65535)
        throw Error("描述超过数据库容量，请适当缩短");
      body.image_urls = await readImages();
      await api(id ? "/api/products/" + id : "/api/products", {
        method: id ? "PATCH" : "POST",
        body,
      });
      location.replace("/market/mine.html");
    },
    true,
  );
  const cleanDescription = setupGuide(form);
  const readImages = setupMedia(form, original);
  const traits = document.createElement("div");
  form.querySelector(".preview-card .caption").append(traits);
  const { item_condition, original_price, price, negotiable } = form.elements;
  function showTraits() {
    const amount = amountOf(price.value);
    negotiable.disabled = amount === "0.00";
    if (negotiable.disabled) negotiable.checked = false;
    form.querySelector(".negotiation small").textContent = negotiable.disabled
      ? "免费赠送不支持议价。"
      : id ? "改价、关闭议价或下架后，原有报价失效。"
      : negotiable.checked ? "买家可以向你报价。" : "勾选后，买家可向你报价。";
    traits.innerHTML = listingTraits({
      item_condition: item_condition.value,
      original_price: original_price.value,
      price: amount,
      negotiable: negotiable.checked,
    });
  }
  for (const input of [item_condition, original_price, price, negotiable])
    input.addEventListener("input", showTraits);
  showTraits();
  const select = form.elements.campus;
  function showDistrict() {
    const district = campuses.get(select.value);
    form.querySelector("#campus-info").textContent = district
      ? district + " · 请约在校内公共区域面交"
      : "南、北、东校园均属广州校区，请选实际面交地点。";
  }
  select.addEventListener("change", showDistrict);
  showDistrict();
  const { setupListingPreview } = await import("./listing-preview.js");
  setupListingPreview(form, cleanDescription);
}
