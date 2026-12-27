import { IS_MOCK } from "./trade-api.js";
import { requestJson } from "./trade-http.js";
import { formatDateTime } from "./trade-utils.js";

let current;
function bubble(message) {
  const li = document.createElement("li");
  li.className = message.is_mine ? "mine" : "theirs";
  li.dataset.messageId = message.message_id;
  const meta = document.createElement("small");
  const who = message.is_mine ? "我" : message.sender_role === "seller" ? "卖家" : "买家";
  meta.textContent = who + " · " + formatDateTime(message.created_at);
  const text = document.createElement("p");
  text.textContent = message.content;
  li.append(meta, text);
  return li;
}

// 同一用户刷新待交付订单时保留草稿和阅读位置。切换用户、订单或终态时重建。
export function mountMessages(order, userId, onProgress) {
  const root = document.getElementById("order-messages");
  if (IS_MOCK || !root || !order) return;
  if (current && current.userId === userId && current.orderId === order.order_id &&
      current.status === order.status) return;
  current?.controller.abort();
  const controller = new AbortController();
  current = { userId, orderId: order.order_id, status: order.status, controller };
  const active = () => !controller.signal.aborted;
  const path = "/api/orders/" + order.order_id + "/messages";
  root.hidden = false;
  root.innerHTML = `
    <div class="chat-head">
      <h2>面交留言</h2>
      <button type="button" class="chat-load">刷新留言</button>
    </div>
    <p class="chat-tip">仅本单买卖双方可见。请约在校园公共场所，避免留下电话、学号等个人信息。</p>
    <button class="chat-earlier" type="button" hidden>查看更早留言</button>
    <p class="chat-empty">正在读取留言…</p>
    <ol class="chat-thread" aria-label="买卖双方的留言" aria-live="polite" tabindex="0"></ol>
    <p class="chat-feedback" role="status"></p>
    <form hidden>
      <textarea aria-label="面交留言" name="content" rows="2" maxlength="500" placeholder="例如，明天下午四点在图书馆正门见，方便吗？" required></textarea>
      <div><span class="chat-limit">0 / 500</span>
        <button class="button button--primary button--sm" type="submit">发送留言</button>
      </div>
    </form>
    <p class="chat-closed" hidden>订单已结束，留言仅可查看。</p>`;
  const select = selector => root.querySelector(selector);
  const form = select("form");
  const field = select("textarea");
  const send = select("[type=submit]");
  const list = select(".chat-thread");
  const load = select(".chat-load");
  const earlier = select(".chat-earlier");
  const empty = select(".chat-empty");
  const feedback = select(".chat-feedback");
  const closed = select(".chat-closed");
  let pending = order.status === "pending";
  let fetching = false;
  let sending = false;
  let timer;
  function readOnly() {
    pending = false;
    clearInterval(timer);
    form.hidden = true;
    closed.hidden = false;
    if (order.status === "pending") {
      closed.innerHTML = '对方已更新订单，留言已关闭。<a href="">刷新订单状态</a>';
    }
  }
  function showError(error) {
    if (error.status === 401 || error.status === 403) {
      list.replaceChildren();
      form.hidden = earlier.hidden = true;
      clearInterval(timer);
    }
    if (error.code === "ORDER_CLOSED") readOnly();
    feedback.textContent = error.message || "暂时无法读取留言，请重试。";
  }
  function insert(rows, prepend) {
    const oldHeight = list.scrollHeight;
    const nearEnd = oldHeight - list.scrollTop - list.clientHeight < 55;
    const nodes = rows.map(bubble);
    if (prepend) {
      list.prepend(...nodes);
      list.scrollTop += list.scrollHeight - oldHeight;
    } else if (nodes.length) {
      list.append(...nodes);
      if (nearEnd || nodes.at(-1).classList.contains("mine")) list.scrollTop = list.scrollHeight;
    }
    empty.hidden = list.childElementCount > 0;
    empty.textContent = pending ? "还没有留言，可以先和对方约个时间。" : "这笔订单没有留言。";
  }
  async function refresh(older = false, silent = false) {
    if (fetching || sending || !active()) return;
    fetching = true;
    load.disabled = earlier.disabled = true;
    try {
      const tail = Number(list.lastElementChild?.dataset.messageId || 0);
      const query = older ? { before_id: list.firstElementChild.dataset.messageId }
        : tail ? { after_id: tail } : {};
      const result = await requestJson(path, { query });
      if (!active()) return;
      if (result.order_status !== "pending") readOnly();
      if (!silent) feedback.textContent = "";
      const rows = result.items;
      if (older) {
        earlier.hidden = !result.has_more;
        insert(rows, true);
      } else {
        // 留言编号为全表共享，编号跳跃并不表示本单漏读。仅增量溢出时重载窗口。
        if (tail && result.has_more && rows[0]?.message_id > tail) list.replaceChildren();
        if (!list.childElementCount) earlier.hidden = !result.has_more;
        const messages = rows.filter(row => row.message_id > tail);
        insert(messages, false);
        if (messages.some(row => !row.is_mine)) window.dispatchEvent(new Event("cm:unread"));
      }
      form.hidden = !pending;
      onProgress(result);
    } catch (error) {
      if (!active()) return;
      empty.hidden = true;
      showError(error);
    } finally {
      fetching = false;
      load.disabled = earlier.disabled = false;
      if (active()) send.disabled = sending;
    }
  }
  load.onclick = () => refresh();
  earlier.onclick = () => refresh(true);
  field.oninput = () => {
    select(".chat-limit").textContent = field.value.length + " / 500";
    feedback.textContent = "";
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (sending || !pending || !active()) return;
    const content = field.value.trim();
    if (!content) {
      feedback.textContent = "请输入留言内容。";
      field.focus();
      return;
    }
    sending = send.disabled = field.disabled = true;
    feedback.textContent = "";
    try {
      const saved = await requestJson(path, { method: "POST", body: { content } });
      if (!active()) return;
      field.value = "";
      field.oninput();
      // 重新读最新页，同时取回对方在本次发送前后的留言。
      if (!fetching) {
        sending = false;
        await refresh();
      }
      if (active() && !list.querySelector('[data-message-id="' + Number(saved.message_id) + '"]')) {
        feedback.textContent = "已发送，请刷新留言查看。";
      }
    } catch (error) {
      if (active()) showError(error);
    } finally {
      field.disabled = send.disabled = sending = false;
      if (active() && pending) field.focus();
    }
  };
  if (pending) {
    timer = setInterval(() => {
      if (!document.hidden && !root.closest("[hidden]")) refresh(false, true);
    }, 8000);
    controller.signal.addEventListener("abort", () => clearInterval(timer), { once: true });
  } else readOnly();
  refresh();
}
