const labels = {
  en: {title:"Listening history", recent:"Last 12 days", scheduled:"Scheduled listening", manual:"Manual playback",
    date:"Date", total:"Total", previous:"Previous 12 days", next:"Next 12 days", loading:"Loading history…",
    unavailable:"History could not be loaded.", retry:"Retry", since:"Recording started", daily:"Daily totals", unrecorded:"Not recorded",
    plans:"Plan breakdown", plan:"Plan", unknown:"Unknown plan", empty:"No listening on this day.",
    missing:"Plan details unavailable.", dayTotal:"Day total", back:"Back to daily totals", auto:"Auto", byHand:"Manual"},
  "zh-Hans": {title:"熏听历史", recent:"最近 12 天", scheduled:"定时熏听", manual:"手动播放",
    date:"日期", total:"合计", previous:"前 12 天", next:"后 12 天", loading:"正在读取历史记录…",
    unavailable:"暂时无法读取历史记录。", retry:"重试", since:"开始记录于", daily:"每日汇总", unrecorded:"未记录",
    plans:"计划明细", plan:"计划", unknown:"未知计划", empty:"当天没有熏听记录。",
    missing:"暂无计划明细。", dayTotal:"当日合计", back:"返回每日汇总", auto:"定时", byHand:"手动"}
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function calendarDate(day) {
  return new Date(day + "T12:00:00Z");
}

function shift(day, delta) {
  const date = calendarDate(day);
  date.setUTCDate(date.getUTCDate() + delta);
  return date.toISOString().slice(0, 10);
}

function duration(seconds, language) {
  if (seconds === null) return "—";
  if (seconds === 0) return language === "zh-Hans" ? "0 分钟" : "0 min";
  const units = [["hour", Math.floor(seconds / 3600)], ["minute", Math.floor(seconds / 60) % 60], ["second", seconds % 60]];
  return units.filter(([, value]) => value)
    .map(([unit, value]) => new Intl.NumberFormat(language, {style:"unit", unit,
      unitDisplay:"short"}).format(value)).join(" ");
}

function historyTable(t, byPlan) {
  const table = element("table");
  const head = table.createTHead().insertRow();
  for (const [label, short] of [[byPlan ? t.plan : t.date], [t.scheduled, t.auto], [t.manual, t.byHand], [t.total]]) {
    const th = element("th");
    if (short) {
      th.setAttribute("aria-label", label);
      th.append(element("span", label, "history-full-label"), element("span", short, "history-compact-label"));
    } else th.textContent = label;
    th.scope = "col";
    head.append(th);
  }
  table.createTBody();
  return table;
}

function addRow(group, heading, entry, language) {
  const row = group.insertRow();
  const th = element("th");
  th.scope = "row";
  th.append(heading);
  row.append(th);
  const {scheduled, manual} = entry;
  for (const seconds of [scheduled, manual, scheduled === null ? null : scheduled + manual]) {
    row.insertCell().textContent = duration(seconds, language);
  }
  return row;
}

function positionTooltip(chart, column, tooltip) {
  const gap = 10;
  const bounds = chart.getBoundingClientRect();
  const anchor = column.getBoundingClientRect();
  const right = anchor.right - bounds.left + gap;
  const left = anchor.left - bounds.left - tooltip.offsetWidth - gap;
  const stack = column.firstElementChild;
  const barHeight = [...stack.children].reduce((sum, part) => sum + part.getBoundingClientRect().height, 0);
  let x = right;
  let y = Math.max(0, stack.clientHeight - Math.max(barHeight, tooltip.offsetHeight));
  if (right + tooltip.offsetWidth > bounds.width) {
    x = left;
    if (left < 0) {
      // On narrow screens the middle days may have too little room on either side.
      x = Math.max(0, Math.min(bounds.width - tooltip.offsetWidth, (right + left) / 2));
      y = -tooltip.offsetHeight - gap;
    }
  }
  tooltip.style.left = x + "px";
  tooltip.style.top = y + "px";
}

export class ListeningHistory {
  constructor(panel, api, expired, language, plan) {
    this.panel = panel;
    this.api = api;
    this.expired = expired;
    this.language = language;
    this.plan = plan;
  }

  open() {
    this.close();
    this.panel.hidden = false;
    this.load(null);
  }

  close() {
    clearTimeout(this.timer);
    this.request?.abort();
    this.chartCleanup?.();
    this.panel.hidden = true;
    this.data = null;
    this.lastDay = this.selected = null;
    this.panel.replaceChildren();
  }

  async load(end) {
    clearTimeout(this.timer);
    this.request?.abort();
    const request = new AbortController();
    this.request = request;
    if (this.end !== end) {
      this.data = null;
      this.lastDay = this.selected = null;
    }
    this.end = end;
    this.failed = false;
    if (!this.data) this.render();
    try {
      const data = await this.api("/api/history" + (end ? "?end=" + end : ""), {signal:request.signal});
      if (request.signal.aborted) return;
      this.data = data;
    } catch (error) {
      if (request.signal.aborted) return;
      if (error.status === 401) { this.expired(); return; }
      this.failed = true;
    }
    this.render();
    if (!end || this.failed) this.timer = setTimeout(() => this.load(end), 15000);
  }

  planTable(day, t, language) {
    const entries = this.data.by_plan?.[day.date] || [];
    const table = historyTable(t, true);
    if (!entries.length) {
      const cell = table.tBodies[0].insertRow().insertCell();
      cell.colSpan = 4;
      cell.className = "history-empty";
      cell.textContent = day.scheduled === null ? t.unrecorded :
        day.scheduled || day.manual ? t.missing : t.empty;
    }
    for (const entry of entries) {
      const plan = this.plan(entry.plan_id);
      const heading = element("span", undefined, "history-plan");
      if (plan?.config) {
        const cover = element("cq-plan-cover");
        cover.configure(plan.config, plan.fallback_cover);
        heading.append(cover);
      }
      heading.append(element("span", plan?.config?.name || t.unknown));
      addRow(table.tBodies[0], heading, entry, language);
    }
    if (day.scheduled !== null) addRow(table.createTFoot(), t.dayTotal, day, language);
    return table;
  }

  details(days, t, dateLabel, language, hideTooltip) {
    const section = element("section", undefined, "history-details");
    const header = element("div", undefined, "history-tools");
    const tabs = element("div", undefined, "history-tabs");
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", t.title);
    const dailyRows = new Map();
    const daily = historyTable(t, false);
    const breakdown = element("div");
    const clear = element("button", undefined, "history-clear");
    clear.type = "button";
    clear.dataset.historyFocus = "clear";
    clear.onclick = () => select(null, true);
    const views = [daily, breakdown].map((content, index) => {
      const name = index ? "plans" : "daily";
      const button = element("button", t[name]);
      const panel = element("div");
      button.type = "button";
      button.dataset.historyFocus = name;
      button.id = "history-tab-" + name;
      panel.id = "history-view-" + name;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-controls", panel.id);
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", button.id);
      panel.append(content);
      button.onclick = () => select(index ? this.lastDay || days.at(-1).date : null);
      button.onkeydown = event => {
        if (!["ArrowLeft","ArrowRight","Home","End"].includes(event.key)) return;
        event.preventDefault();
        const target = event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - index;
        views[target].button.click();
        views[target].button.focus({preventScroll:true});
      };
      tabs.append(button);
      return {button, panel};
    });
    header.append(tabs, clear);
    section.append(header, ...views.map(view => view.panel));
    for (const day of [...days].reverse()) {
      const button = element("button", dateLabel(day.date), "history-date");
      button.type = "button";
      button.dataset.historyFocus = "date-" + day.date;
      button.setAttribute("aria-label", dateLabel(day.date) + " · " + t.plans);
      const row = addRow(daily.tBodies[0], button, day, language);
      row.onclick = () => select(day.date, true);
      dailyRows.set(day.date, row);
    }
    const update = focus => {
      const day = days.find(item => item.date === this.selected);
      views.forEach(({button, panel}, i) => {
        const active = i === (day ? 1 : 0);
        button.setAttribute("aria-selected", String(active));
        button.tabIndex = active ? 0 : -1;
        panel.hidden = !active;
        if (active && focus) button.focus({preventScroll:true});
      });
      clear.hidden = !day;
      if (day) {
        clear.textContent = dateLabel(day.date) + " ×";
        clear.setAttribute("aria-label", dateLabel(day.date) + " · " + t.back);
        breakdown.replaceChildren(this.planTable(day, t, language));
      }
    };
    const select = (date, focus = false) => {
      hideTooltip();
      this.selected = date;
      if (date) this.lastDay = date;
      for (const button of this.panel.querySelectorAll(".history-column")) {
        button.setAttribute("aria-pressed", String(button.dataset.historyFocus === date));
      }
      update(focus);
    };
    update(false);
    return {section, dailyRows, select};
  }

  render() {
    if (this.panel.hidden) return;
    const language = this.language(), t = labels[language];
    const action = (label, end, disabled = false) => {
      const button = element("button", label);
      button.type = "button";
      button.disabled = disabled;
      button.onclick = () => this.load(end);
      return button;
    };
    // Hover is transient. Only an explicit selection changes the breakdown.
    const focused = this.panel.contains(document.activeElement) ? document.activeElement.dataset.historyFocus : null;
    const previousDay = this.panel.querySelector(".history-column.active")?.dataset.historyFocus;
    this.chartCleanup?.();
    const title = element("h2", t.title);
    this.panel.replaceChildren(title);
    if (this.failed || !this.data) {
      const message = element("p", this.failed ? t.unavailable : t.loading);
      message.setAttribute("role", "status");
      this.panel.append(message);
      if (this.failed) this.panel.append(action(t.retry, this.end));
      return;
    }
    const {days, recording_since:since, today} = this.data;
    if (!days.some(day => day.date === this.lastDay)) this.lastDay = this.selected = null;
    const first = days[0].date, last = days.at(-1).date;
    const dateFormat = new Intl.DateTimeFormat(language, {timeZone:"UTC", month:"short", day:"numeric"});
    const dateLabel = day => dateFormat.format(calendarDate(day));
    const range = dateLabel(first) + " – " + dateLabel(last);
    const header = element("div", undefined, "history-heading");
    header.append(element("h3", last === today ? t.recent : range));
    if (last === today) header.append(element("span", range));
    const period = days.reduce((sum, day) => sum + (day.scheduled || 0) + (day.manual || 0), 0);
    if (days.some(day => day.scheduled !== null)) header.append(element("strong", duration(period, language)));
    const legend = element("div", undefined, "history-legend");
    for (const key of ["scheduled", "manual"]) {
      const sum = days.reduce((total, day) => total + (day[key] || 0), 0);
      legend.append(element("span", t[key] + " · " + duration(sum, language), "legend-" + key));
    }
    const chart = element("div", undefined, "history-chart");
    chart.setAttribute("role", "group");
    chart.setAttribute("aria-label", t.title);
    const tooltip = element("div", undefined, "history-tooltip");
    tooltip.setAttribute("role", "tooltip");
    tooltip.hidden = true;
    const details = this.details(days, t, dateLabel, language, hideTooltip);
    const {dailyRows, select} = details;
    let activeColumn, restoreTooltip;
    function hideTooltip() {
      if (activeColumn) {
        activeColumn.classList.remove("active");
        dailyRows.get(activeColumn.dataset.historyFocus).classList.remove("active");
      }
      activeColumn = null;
      tooltip.hidden = true;
    }
    const peak = Math.max(1, ...days.map(d => d.scheduled + d.manual));
    days.forEach(day => {
      const column = element("button", undefined, "history-column");
      column.type = "button";
      column.dataset.historyFocus = day.date;
      const stack = element("span", undefined, "history-stack");
      if (day.scheduled === null) {
        stack.append(element("small", "—"));
      } else {
        for (const key of ["manual", "scheduled"]) {
          const part = element("span", undefined, "history-" + key);
          part.style.height = (day[key] / peak * 100) + "%";
          stack.append(part);
        }
      }
      const date = dateLabel(day.date);
      const description = [date];
      const rows = ["scheduled", "manual"].map(key => {
        const value = day[key] === null ? t.unrecorded : duration(day[key], language);
        description.push(t[key] + " " + value);
        const row = element("div", undefined, "history-tooltip-row");
        row.append(element("span", t[key], "legend-" + key), element("span", value));
        return row;
      });
      column.setAttribute("aria-label", description.join(", "));
      const show = () => {
        hideTooltip();
        activeColumn = column;
        column.classList.add("active");
        dailyRows.get(day.date).classList.add("active");
        tooltip.replaceChildren(element("strong", date), ...rows);
        tooltip.hidden = false;
        positionTooltip(chart, column, tooltip);
      };
      column.onpointerenter = event => { if (event.pointerType !== "touch") show(); };
      column.onfocus = () => { if (column.matches(":focus-visible")) show(); };
      column.onblur = () => { if (column === activeColumn) hideTooltip(); };
      column.onclick = () => {
        if (this.selected === day.date) select(null);
        else { select(day.date); show(); }
      };
      column.setAttribute("aria-pressed", String(this.selected === day.date));
      if (previousDay === day.date) restoreTooltip = show;
      column.append(stack, element("small", String(Number(day.date.slice(-2)))));
      chart.append(column);
    });
    chart.append(tooltip);
    chart.onpointerleave = event => { if (event.pointerType !== "touch") hideTooltip(); };
    const listeners = new AbortController();
    document.addEventListener("pointerdown", event => {
      if (!chart.contains(event.target)) hideTooltip();
    }, {signal:listeners.signal});
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") hideTooltip();
    }, {signal:listeners.signal});
    const resize = new ResizeObserver(() => {
      if (activeColumn) positionTooltip(chart, activeColumn, tooltip);
    });
    resize.observe(chart);
    this.chartCleanup = () => { listeners.abort(); resize.disconnect(); };
    const scale = element("small", duration(peak, language), "history-scale");
    if (!days.some(day => day.scheduled || day.manual)) scale.hidden = true;
    const footer = element("div", undefined, "history-footer");
    const next = shift(last, 12);
    const prevButton = action(t.previous, shift(first, -1), first <= since.slice(0, 10));
    const nextButton = action(t.next, next >= today ? null : next, last >= today);
    prevButton.dataset.historyFocus = "previous"; nextButton.dataset.historyFocus = "next";
    footer.append(prevButton, nextButton);
    const note = element("small", t.since + " " + since.slice(0, 16).replace("T", " "), "history-since");
    const overview = element("section", undefined, "history-overview");
    overview.append(header, legend, scale, chart);
    this.panel.append(overview, details.section, note, footer);
    if (focused) this.panel.querySelector('[data-history-focus="' + focused + '"]')?.focus({preventScroll:true});
    if (restoreTooltip) restoreTooltip();
    else hideTooltip();
  }
}
