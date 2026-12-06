const labels = {
  en: {title:"Listening history", recent:"Last 12 days", scheduled:"Scheduled listening", manual:"Manual playback",
    date:"Date", total:"Total", previous:"Previous 12 days", next:"Next 12 days", loading:"Loading history…",
    unavailable:"History could not be loaded.", retry:"Retry", since:"Recording started", daily:"Daily totals", unrecorded:"Not recorded"},
  "zh-Hans": {title:"熏听历史", recent:"最近 12 天", scheduled:"定时熏听", manual:"手动播放",
    date:"日期", total:"合计", previous:"前 12 天", next:"后 12 天", loading:"正在读取历史记录…",
    unavailable:"暂时无法读取历史记录。", retry:"重试", since:"开始记录于", daily:"每日明细", unrecorded:"未记录"}
};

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
  constructor(panel, api, expired, language) {
    this.panel = panel;
    this.api = api;
    this.expired = expired;
    this.language = language;
  }

  open() {
    this.close();
    this.expanded = true;
    this.panel.hidden = false;
    this.load(null);
  }

  close() {
    clearTimeout(this.timer);
    this.request?.abort();
    this.chartCleanup?.();
    this.panel.hidden = true;
    this.data = null;
    this.panel.replaceChildren();
  }

  async load(end) {
    clearTimeout(this.timer);
    this.request?.abort();
    const request = new AbortController();
    this.request = request;
    if (this.end !== end) this.data = null;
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

  render() {
    if (this.panel.hidden) return;
    const language = this.language(), t = labels[language];
    const element = (tag, text, className) => {
      const node = document.createElement(tag);
      if (text !== undefined) node.textContent = text;
      if (className) node.className = className;
      return node;
    };
    const action = (label, end, disabled = false) => {
      const button = element("button", label);
      button.type = "button";
      button.disabled = disabled;
      button.onclick = () => this.load(end);
      return button;
    };
    // Preserve keyboard focus and the expanded table during live updates.
    const focused = this.panel.contains(document.activeElement) ? document.activeElement.dataset.historyFocus : null;
    this.expanded = this.panel.querySelector("details")?.open ?? this.expanded;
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
    const first = days[0].date, last = days.at(-1).date;
    const dateFormat = new Intl.DateTimeFormat(language, {timeZone:"UTC", month:"short", day:"numeric"});
    const dateLabel = day => dateFormat.format(calendarDate(day));
    const range = dateLabel(first) + " – " + dateLabel(last);
    const header = element("div", undefined, "history-heading");
    header.append(element("h3", last === today ? t.recent : range));
    if (last === today) header.append(element("span", range));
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
    const dailyRows = new Map();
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
      column.onclick = show;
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
    const details = element("details");
    details.open = this.expanded;
    const summary = element("summary", t.daily);
    summary.dataset.historyFocus = "details";
    const table = element("table");
    const head = table.createTHead().insertRow();
    for (const label of [t.date, t.scheduled, t.manual, t.total]) {
      const th = element("th", label); th.scope = "col"; head.append(th);
    }
    const body = table.createTBody();
    for (const day of [...days].reverse()) {
      const row = body.insertRow();
      dailyRows.set(day.date, row);
      const th = element("th", dateLabel(day.date)); th.scope = "row"; row.append(th);
      for (const value of [day.scheduled, day.manual, day.manual === null ? null : day.scheduled + day.manual]) {
        row.insertCell().textContent = duration(value, language);
      }
    }
    details.append(summary, table);
    const footer = element("div", undefined, "history-footer");
    const next = shift(last, 12);
    const prevButton = action(t.previous, shift(first, -1), first <= since.slice(0, 10));
    const nextButton = action(t.next, next >= today ? null : next, last >= today);
    prevButton.dataset.historyFocus = "previous"; nextButton.dataset.historyFocus = "next";
    footer.append(prevButton, nextButton);
    const note = element("small", t.since + " " + since.slice(0, 16).replace("T", " "), "history-since");
    const overview = element("section", undefined, "history-overview");
    overview.append(header, legend, scale, chart);
    this.panel.append(overview, details, note, footer);
    if (focused) this.panel.querySelector('[data-history-focus="' + focused + '"]')?.focus({preventScroll:true});
    if (restoreTooltip) restoreTooltip();
    else hideTooltip();
  }
}
