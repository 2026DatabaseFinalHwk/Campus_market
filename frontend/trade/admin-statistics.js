import {
  getAdminStatistics,
  getMe,
} from "./trade-api.js";
import {
  initMockToolbar,
  loginUrl,
  renderTradeNav,
  tradeUrl,
  verifyUrl,
} from "./trade-shell.js";
import { formatAmount } from "./trade-utils.js";

const dom = {
  loading: document.getElementById("stat-loading"),
  fatal: document.getElementById("stat-fatal"),
  fatalTitle: document.getElementById("stat-fatal-title"),
  fatalMessage: document.getElementById("stat-fatal-message"),
  fatalPrimary: document.getElementById("stat-fatal-primary"),
  fatalSecondary: document.getElementById("stat-fatal-secondary"),
  fatalRetry: document.getElementById("stat-fatal-retry"),
  denied: document.getElementById("stat-denied"),
  deniedWallet: document.getElementById("stat-denied-wallet"),
  view: document.getElementById("stat-view"),
  form: document.getElementById("stat-filter-form"),
  startDate: document.getElementById("stat-start-date"),
  endDate: document.getElementById("stat-end-date"),
  query: document.getElementById("stat-query"),
  today: document.getElementById("stat-today"),
  week: document.getElementById("stat-week"),
  month: document.getElementById("stat-month"),
  rolling: document.getElementById("stat-rolling"),
  filterError: document.getElementById("stat-filter-error"),
  queryStatus: document.getElementById("stat-query-status"),
  completedOrders: document.getElementById("stat-completed-orders"),
  rangeLabel: document.getElementById("stat-range-label"),
  turnover: document.getElementById("stat-turnover"),
  chart: document.getElementById("stat-chart"),
  chartFallback: document.getElementById("stat-chart-fallback"),
  chartRange: document.getElementById("stat-chart-range"),
  dailyBody: document.getElementById("stat-daily-body"),
  average: document.getElementById("stat-average"),
  empty: document.getElementById("stat-empty"),
  groupingNote: document.getElementById("stat-grouping-note"),
  categoryChart: document.getElementById("stat-category-chart"),
  categoryMetric: document.getElementById("stat-category-metric"),
  categoryBody: document.getElementById("stat-category-body"),
  campusChart: document.getElementById("stat-campus-chart"),
  campusBody: document.getElementById("stat-campus-body"),
  breakdownFallback: document.getElementById("stat-breakdown-fallback"),
};

const state = {
  me: null,
  busy: false,
  requestId: 0,
  chart: null,
  breakdownCharts: new Map(),
  summary: null,
};

const pad2 = (value) => String(value).padStart(2, "0");

function toDateInputValue(date) {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(
    date.getDate(),
  )}`;
}

function parseDateInput(value) {
  if (typeof value !== "string") {
    return null;
  }
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) {
    return null;
  }
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(year, month - 1, day);
  if (
    date.getFullYear() !== year ||
    date.getMonth() !== month - 1 ||
    date.getDate() !== day
  ) {
    return null;
  }
  date.setHours(0, 0, 0, 0);
  return date;
}

function addDays(date, days) {
  const copy = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  copy.setDate(copy.getDate() + days);
  return copy;
}

function todayDate() {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai",
    year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date());
  const part = (type) => parts.find((item) => item.type === type).value;
  return parseDateInput(`${part("year")}-${part("month")}-${part("day")}`);
}

function setView(view) {
  dom.loading.hidden = view !== "loading";
  dom.fatal.hidden = view !== "fatal";
  dom.denied.hidden = view !== "denied";
  dom.view.hidden = view !== "view";
}

function showFatal({
  title,
  message,
  primaryHref = "/",
  primaryLabel = "返回集市",
  secondary = null,
  retry = false,
}) {
  dom.fatalTitle.textContent = title;
  dom.fatalMessage.textContent = message;
  dom.fatalPrimary.href = primaryHref;
  dom.fatalPrimary.textContent = primaryLabel;

  if (secondary) {
    dom.fatalSecondary.href = secondary.href;
    dom.fatalSecondary.textContent = secondary.label;
    dom.fatalSecondary.hidden = false;
  } else {
    dom.fatalSecondary.hidden = true;
  }

  dom.fatalRetry.hidden = !retry;
  setView("fatal");
}

function showDenied() {
  setView("denied");
}

function showPageError(error) {
  if (error?.status === 401) {
    state.me = null;
    renderTradeNav({ me: null, activePage: "admin-statistics" });
    showFatal({
      title: "请先登录",
      message: "登录后才能确认管理员身份并查看交易统计。",
      primaryHref: loginUrl(),
      primaryLabel: "去登录",
    });
    return;
  }

  if (error?.status === 0) {
    showFatal({
      title: "无法读取统计",
      message: "请检查网络或本地预览服务后重试。",
      retry: true,
    });
    return;
  }

  showFatal({
    title: "统计页面加载失败",
    message: "暂时无法确认账号权限或读取统计，请稍后重试。",
    retry: true,
  });
}

function updateUrl(startValue, endValue) {
  const url = new URL(globalThis.location.href);
  url.searchParams.set("start_date", startValue);
  url.searchParams.set("end_date", endValue);
  globalThis.history.replaceState(
    null,
    "",
    `${url.pathname}${url.search}${url.hash}`,
  );
}

function showFilterError(message) {
  dom.filterError.textContent = message;
  dom.filterError.hidden = !message;
}

function setBusy(busy) {
  state.busy = busy;
  for (const button of [dom.query, dom.today, dom.week, dom.rolling, dom.month]) {
    button.disabled = busy;
  }
  dom.query.textContent = busy ? "统计中…" : "查询";
  dom.queryStatus.textContent = busy ? "正在更新统计…" : "";
  dom.view.setAttribute("aria-busy", String(busy));
}

function readRange() {
  const startDate = parseDateInput(dom.startDate.value);
  const endDate = parseDateInput(dom.endDate.value);
  if (!startDate || !endDate) {
    return { error: "请输入有效的开始和结束日期。" };
  }
  if (startDate.getTime() > endDate.getTime()) {
    return { error: "开始日期不能晚于结束日期。" };
  }
  const span = (Date.parse(`${dom.endDate.value}T00:00:00Z`) - Date.parse(`${dom.startDate.value}T00:00:00Z`)) / 86400000;
  if (span >= 366) return { error: "每次最多查看 366 个自然日，请缩小日期区间。" };
  return {
    startDate,
    endDate,
    startValue: dom.startDate.value,
    endValue: dom.endDate.value,
  };
}

function renderKpis(range, startValue, endValue) {
  dom.completedOrders.textContent = String(range.completed_orders ?? 0);
  dom.turnover.textContent = formatAmount(range.turnover);
  const count = Number(range.completed_orders ?? 0);
  dom.average.textContent = count ? formatAmount((Number(range.turnover) / count).toFixed(2)) : "—";
  dom.empty.hidden = count > 0;
  dom.groupingNote.textContent = range.grouping_note ?? "按完成日期统计，缺少分类或校区时归为未标注。";
  dom.rangeLabel.textContent =
    startValue === endValue
      ? `统计日期：${startValue}`
      : `统计区间：${startValue} 至 ${endValue}`;
}

function renderDailyTable(daily) {
  dom.dailyBody.replaceChildren();
  for (const day of daily) {
    const row = document.createElement("tr");
    const dateCell = document.createElement("td");
    dateCell.textContent = day.date;
    const countCell = document.createElement("td");
    countCell.textContent = String(day.completed_orders ?? 0);
    const turnoverCell = document.createElement("td");
    turnoverCell.textContent = formatAmount(day.turnover);

    row.append(dateCell, countCell, turnoverCell);
    dom.dailyBody.append(row);
  }
}

function renderChart(daily, startValue, endValue) {
  const hasEcharts = Boolean(globalThis.echarts);
  dom.chartFallback.hidden = hasEcharts;
  dom.chart.hidden = !hasEcharts;
  dom.chartRange.textContent = `${startValue} 至 ${endValue}，共 ${daily.length} 天；无成交日期记为零。`;

  const totalOrders = daily.reduce(
    (sum, day) => sum + Number(day.completed_orders ?? 0),
    0,
  );
  const totalTurnoverCents = daily.reduce((sum, day) => {
    const value = String(day.turnover ?? "0");
    const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(value);
    return (
      sum +
      (match
        ? Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"))
        : 0)
    );
  }, 0);
  dom.chart.setAttribute(
    "aria-label",
    `所选区间完成订单 ${totalOrders} 笔，成交额 ${formatAmount(
      (totalTurnoverCents / 100).toFixed(2),
    )}。详见下方按日明细表。`,
  );

  if (!hasEcharts) {
    return;
  }

  if (!state.chart) {
    state.chart = globalThis.echarts.init(dom.chart);
  }

  const dates = daily.map((day) => day.date);
  const counts = daily.map((day) => Number(day.completed_orders ?? 0));
  const turnovers = daily.map((day) => Number(day.turnover ?? 0));
  const reduceMotion = globalThis.matchMedia?.(
    "(prefers-reduced-motion: reduce)",
  ).matches;

  state.chart.setOption(
    {
      animation: !reduceMotion,
      aria: { enabled: true },
      color: ["#1f6f57", "#b9632a"],
      grid: { left: 52, right: 62, top: 62, bottom: daily.length > 31 ? 70 : 36 },
      dataZoom: daily.length > 31 ? [{ type: "slider", bottom: 5, height: 18 }, { type: "inside" }] : [],
      legend: {
        top: 4,
        right: 4,
        itemWidth: 12,
        itemHeight: 8,
        textStyle: { color: "#3f4c46", fontSize: 12 },
        data: ["完成订单数", "成交额"],
      },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "cross" },
        confine: true,
        formatter(params) {
          if (!Array.isArray(params) || params.length === 0) {
            return "";
          }
          const lines = [params[0].axisValue];
          for (const item of params) {
            const value =
              item.seriesName === "成交额"
                ? formatAmount(item.value)
                : `${item.value} 笔`;
            lines.push(`${item.marker}${item.seriesName}：${value}`);
          }
          return lines.join("<br/>");
        },
      },
      xAxis: {
        type: "category",
        data: dates,
        boundaryGap: true,
        axisLine: { lineStyle: { color: "#d3c8b6" } },
        axisTick: { show: false },
        axisLabel: {
          color: "#66736c",
          fontSize: 11,
          formatter: (value) => value.slice(5),
        },
      },
      yAxis: [
        {
          type: "value",
          name: "订单数",
          minInterval: 1,
          nameTextStyle: { color: "#66736c", fontSize: 11 },
          axisLabel: { color: "#66736c", fontSize: 11 },
          splitLine: { lineStyle: { color: "#eee7da" } },
        },
        {
          type: "value",
          name: "成交额（元）",
          nameTextStyle: { color: "#66736c", fontSize: 11 },
          axisLabel: { color: "#66736c", fontSize: 11 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "完成订单数",
          type: "bar",
          barMaxWidth: 28,
          itemStyle: { color: "#1f6f57", borderRadius: [6, 6, 0, 0] },
          data: counts,
        },
        {
          name: "成交额",
          type: "line",
          yAxisIndex: 1,
          smooth: false,
          symbol: "circle",
          symbolSize: 7,
          lineStyle: { width: 3, color: "#b9632a" },
          itemStyle: { color: "#b9632a", borderColor: "#fffdf8", borderWidth: 2 },
          areaStyle: { color: "rgba(185, 99, 42, 0.08)" },
          data: turnovers,
        },
      ],
    },
    true,
  );
  state.chart.resize();
}

function renderGroupTable(target, entries, field) {
  target.replaceChildren();
  if (!entries.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 5; cell.className = "stat-table-empty";
    cell.textContent = "所选区间暂无已完成交易";
    row.append(cell); target.append(row); return;
  }
  for (const entry of entries) {
    const row = document.createElement("tr");
    for (const value of [entry[field], Number(entry.completed_orders ?? 0),
      `${Number(entry.count_share ?? 0).toFixed(2)}%`, formatAmount(entry.turnover),
      `${Number(entry.turnover_share ?? 0).toFixed(2)}%`]) {
      const cell = document.createElement("td"); cell.textContent = String(value); row.append(cell);
    }
    target.append(row);
  }
}

function showBreakdownChart(target, options, empty, emptyLabel = "暂无已完成交易") {
  if (!globalThis.echarts) { target.hidden = true; dom.breakdownFallback.hidden = false; return; }
  try {
    target.hidden = false;
    if (!state.breakdownCharts.has(target)) state.breakdownCharts.set(target, globalThis.echarts.init(target));
    const chart = state.breakdownCharts.get(target);
    chart.setOption({ animation: !globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
      aria: { enabled: true }, color: ["#1f6f57", "#b9632a", "#8ba661", "#6496a4", "#b08cbb", "#aaa39a"],
      ...options,
      graphic: empty ? [{ type: "text", left: "center", top: "center",
        style: { text: emptyLabel, fill: "#66736c", fontSize: 14 } }] : [],
    }, true);
    chart.resize();
  } catch {
    target.hidden = true; dom.breakdownFallback.hidden = false;
  }
}

function renderBreakdowns(summary) {
  const categories = Array.isArray(summary.categories) ? summary.categories : [];
  const campuses = Array.isArray(summary.campuses) ? summary.campuses : [];
  renderGroupTable(dom.categoryBody, categories, "category_name");
  renderGroupTable(dom.campusBody, campuses, "campus");
  dom.breakdownFallback.hidden = true;
  const metric = dom.categoryMetric.value;
  const label = metric === "turnover" ? "成交额" : "完成订单数";
  dom.categoryChart.setAttribute("aria-label", `按分类展示${label}占比，${categories.length}个分类，完整数据见分类成交明细表。`);
  showBreakdownChart(dom.categoryChart, {
    tooltip: { trigger: "item", renderMode: "richText", confine: true,
      formatter: (item) => `${item.name}\n${label}：${metric === "turnover" ? formatAmount(item.value) : `${item.value} 笔`}\n占比：${item.percent}%` },
    legend: { type: "scroll", bottom: 0, textStyle: { color: "#66736c" } },
    series: [{ name: label, type: "pie", radius: ["42%", "65%"], center: ["50%", "44%"],
      avoidLabelOverlap: true, stillShowZeroSum: false,
      label: { formatter: "{b}\n{d}%", fontSize: 11, overflow: "truncate", width: 82 },
      data: categories.map((item) => ({ name: item.category_name, value: Number(item[metric] ?? 0) })),
    }],
  }, !categories.length || categories.every((item) => Number(item[metric]) === 0),
  categories.length ? "本区间成交额为零" : "暂无已完成交易");
  dom.campusChart.setAttribute("aria-label", `校区成交分布，共${campuses.length}个校区分组，完整数据见校区成交明细表。`);
  showBreakdownChart(dom.campusChart, {
    tooltip: { trigger: "axis", renderMode: "richText", confine: true },
    legend: { top: 0, data: ["完成订单数", "成交额（元）"] },
    grid: { left: 42, right: 60, top: 58, bottom: 38 },
    xAxis: { type: "category", data: campuses.map((item) => item.campus), axisLabel: { fontSize: 11, interval: 0 } },
    yAxis: [{ type: "value", name: "订单数", minInterval: 1 }, { type: "value", name: "成交额（元）", splitLine: { show: false } }],
    series: [
      { name: "完成订单数", type: "bar", barMaxWidth: 25, data: campuses.map((item) => Number(item.completed_orders)) },
      { name: "成交额（元）", type: "bar", yAxisIndex: 1, barMaxWidth: 25, data: campuses.map((item) => Number(item.turnover)) },
    ],
  }, !campuses.length);
}

async function loadStatistics({ initial = false } = {}) {
  const range = readRange();
  if (range.error) {
    showFilterError(range.error);
    if (initial) {
      showFatal({
        title: "统计日期不正确",
        message: range.error,
        primaryHref: "/",
        primaryLabel: "返回集市",
        retry: true,
      });
    }
    return;
  }

  const requestId = ++state.requestId;
  showFilterError("");
  setBusy(true);
  if (initial) {
    setView("loading");
  }

  try {
    const summary = await getAdminStatistics({ start_date: range.startValue, end_date: range.endValue });
    if (requestId !== state.requestId) {
      return;
    }

    const daily = Array.isArray(summary.daily) ? summary.daily : [];
    state.summary = summary;

    updateUrl(range.startValue, range.endValue);
    renderKpis(summary, range.startValue, range.endValue);
    renderDailyTable(daily);
    setView("view");
    try { renderChart(daily, range.startValue, range.endValue); }
    catch { dom.chart.hidden = true; dom.chartFallback.hidden = false; }
    renderBreakdowns(summary);
  } catch (error) {
    if (requestId !== state.requestId) {
      return;
    }
    if (error?.status === 401) {
      showPageError(error);
      return;
    }
    if (error?.status === 403 && error.code !== "STUDENT_VERIFICATION_REQUIRED") {
      showDenied();
      return;
    }
    if (error?.code === "STUDENT_VERIFICATION_REQUIRED") {
      if (initial) {
        showFatal({
          title: "需要完成校园认证",
          message:
            error.message || "完成校园邮箱认证后才能查看交易统计。",
          primaryHref: verifyUrl(),
          primaryLabel: "去完成认证",
          secondary: {
            href: tradeUrl("/trade/orders.html"),
            label: "返回我的订单",
          },
          retry: true,
        });
      } else {
        showFilterError("当前账号尚未完成校园邮箱认证，暂时无法查看统计。");
      }
      return;
    }
    if (initial) {
      showPageError(error);
      return;
    }
    showFilterError(
      error?.status === 0
        ? "网络异常，统计未能更新，请稍后重试。"
        : error?.message || "统计加载失败，请稍后重试。",
    );
  } finally {
    setBusy(false);
  }
}

function setRange(startDate, endDate) {
  dom.startDate.value = toDateInputValue(startDate);
  dom.endDate.value = toDateInputValue(endDate);
}

function applyQuickRange(startDate, endDate) {
  if (state.busy) {
    return;
  }
  setRange(startDate, endDate);
  loadStatistics();
}

function bindEvents() {
  dom.form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (state.busy) {
      return;
    }
    loadStatistics();
  });

  dom.today.addEventListener("click", () => {
    const today = todayDate();
    applyQuickRange(today, today);
  });
  dom.week.addEventListener("click", () => {
    const today = todayDate();
    applyQuickRange(addDays(today, -6), today);
  });
  dom.rolling.addEventListener("click", () => {
    const today = todayDate();
    applyQuickRange(addDays(today, -29), today);
  });
  dom.month.addEventListener("click", () => {
    const today = todayDate();
    applyQuickRange(new Date(today.getFullYear(), today.getMonth(), 1), today);
  });

  for (const input of [dom.startDate, dom.endDate]) {
    input.addEventListener("input", () => {
      showFilterError("");
    });
  }

  dom.fatalRetry.addEventListener("click", () => {
    globalThis.location.reload();
  });

  globalThis.addEventListener("resize", () => {
    state.chart?.resize();
    state.breakdownCharts.forEach((chart) => chart.resize());
  });
  dom.categoryMetric.addEventListener("change", () => {
    if (state.summary) renderBreakdowns(state.summary);
  });
  if (globalThis.ResizeObserver) {
    const observer = new ResizeObserver(() => {
      state.chart?.resize(); state.breakdownCharts.forEach((chart) => chart.resize());
    });
    observer.observe(dom.view);
  }
}

function chooseInitialRange() {
  const params = new URLSearchParams(globalThis.location.search);
  const today = todayDate();
  const queryEnd = parseDateInput(params.get("end_date"));
  const queryStart = parseDateInput(params.get("start_date"));
  const endDate = queryEnd ?? today;
  const startDate = queryStart ?? addDays(endDate, -6);

  if (startDate.getTime() <= endDate.getTime()) {
    return { startDate, endDate };
  }
  return { startDate: addDays(today, -6), endDate: today };
}

function initializeDates() {
  const todayValue = toDateInputValue(todayDate());
  dom.startDate.max = todayValue;
  dom.endDate.max = todayValue;

  const range = chooseInitialRange();
  setRange(range.startDate, range.endDate);
}

async function initialize() {
  initMockToolbar();
  bindEvents();
  dom.deniedWallet.href = tradeUrl("/trade/wallet.html");
  initializeDates();

  try {
    const me = await getMe();
    state.me = me;
    renderTradeNav({ me: state.me, activePage: "admin-statistics" });

    if (state.me.role !== "admin") {
      showDenied();
      return;
    }

    await loadStatistics({ initial: true });
  } catch (error) {
    showPageError(error);
  }
}

initialize();
