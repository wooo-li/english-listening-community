const labels = {
  en: {title:"Listening history", recent:"Last 12 days", scheduled:"Scheduled listening", manual:"Manual playback",
    date:"Date", total:"Total", previous:"Previous 12 days", next:"Next 12 days", loading:"Loading history…",
    unavailable:"History could not be loaded.", retry:"Retry", since:"Recording started", daily:"Daily totals"},
  "zh-Hans": {title:"熏听历史", recent:"最近 12 天", scheduled:"定时熏听", manual:"手动播放",
    date:"日期", total:"合计", previous:"前 12 天", next:"后 12 天", loading:"正在读取历史记录…",
    unavailable:"暂时无法读取历史记录。", retry:"重试", since:"开始记录于", daily:"每日明细"}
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

export class ListeningHistory {
  constructor(panel, api, expired, language) {
    this.panel = panel;
    this.api = api;
    this.expired = expired;
    this.language = language;
  }

  open() {
    this.close();
    this.panel.hidden = false;
    this.load(null);
  }

  close() {
    clearTimeout(this.timer);
    this.request?.abort();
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
    const expanded = this.panel.querySelector("details")?.open || false;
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
    chart.setAttribute("aria-hidden", "true"); // Equivalent exact values in the daily table.
    const peak = Math.max(1, ...days.map(d => d.scheduled + d.manual));
    days.forEach(day => {
      const column = element("div", undefined, "history-column");
      const stack = element("div", undefined, "history-stack");
      const total = day.scheduled + day.manual;
      if (day.scheduled === null) {
        stack.append(element("small", "—"));
      } else {
        for (const key of ["manual", "scheduled"]) {
          const part = element("div", undefined, "history-" + key);
          part.style.height = (day[key] / peak * 100) + "%";
          stack.append(part);
        }
        if (total) column.title = dateLabel(day.date) + "\n" + t.scheduled + " " + duration(day.scheduled, language) +
          "\n" + t.manual + " " + duration(day.manual, language);
      }
      column.append(stack, element("small", String(Number(day.date.slice(-2)))));
      chart.append(column);
    });
    const scale = element("small", duration(peak, language), "history-scale");
    if (!days.some(day => day.scheduled || day.manual)) scale.hidden = true;
    const details = element("details");
    details.open = expanded;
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
    this.panel.append(header, legend, scale, chart, details, note, footer);
    if (focused) this.panel.querySelector('[data-history-focus="' + focused + '"]')?.focus({preventScroll:true});
  }
}
