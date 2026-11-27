/* Weekly editor for the existing English Listening schedule entities. */
const EL_SCHEDULE_DAYS = [
  ["mon", "Mon", "Monday"], ["tue", "Tue", "Tuesday"],
  ["wed", "Wed", "Wednesday"], ["thu", "Thu", "Thursday"],
  ["fri", "Fri", "Friday"], ["sat", "Sat", "Saturday"],
  ["sun", "Sun", "Sunday"],
];

class EnglishListeningScheduleCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._confirmed = new Map();
    this._pending = new Map();
    this._sequence = 0;
    this._error = null;
    this._compact = false;
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; min-width: 0; }
        ha-card { overflow: hidden; color: var(--primary-text-color); }
        h2 { margin: 0; padding: 16px 16px 10px; font-size: 18px;
          font-weight: 500; line-height: 24px; }
        .body { padding: 0 16px 12px; }
        .schedule { display: grid; width: 100%; border-collapse: collapse;
          grid-template-columns: 92px repeat(7, minmax(0, 1fr));
          grid-template-rows: 28px repeat(3, 40px); }
        thead, tbody, tr { display: contents; }
        th, td { min-width: 0; margin: 0; padding: 0; display: flex;
          align-items: center; justify-content: center; font-size: 14px;
          font-weight: 400; box-sizing: border-box; }
        th { color: var(--secondary-text-color); }
        .day { font-weight: 500; }
        .row-label { justify-content: flex-start; font-size: 12px; }
        .short { display: none; }
        .cell { border-top: 1px solid var(--divider-color, rgba(127,127,127,.16)); }
        .row-label { border-top: 1px solid var(--divider-color, rgba(127,127,127,.16)); }
        .off { color: var(--disabled-text-color, var(--secondary-text-color)); }
        .off .value { opacity: .48; }
        .value { box-sizing: border-box; width: 62px; max-width: calc(100% - 4px);
          height: 32px; padding: 3px 2px; border: 1px solid transparent;
          border-radius: 6px; outline: none; text-align: center;
          background: var(--secondary-background-color, rgba(127,127,127,.08));
          color: var(--primary-text-color); font: inherit;
          font-variant-numeric: tabular-nums; }
        .minutes { width: 54px; appearance: textfield; -moz-appearance: textfield; }
        .minutes::-webkit-inner-spin-button, .minutes::-webkit-outer-spin-button {
          -webkit-appearance: none; margin: 0; }
        .value:focus-visible { border-color: var(--primary-color);
          box-shadow: 0 0 0 1px var(--primary-color); }
        .value:disabled { color: var(--primary-text-color); -webkit-text-fill-color: currentColor; }
        .value.pending { border-color: var(--primary-color); }
        .toggle { position: relative; display: inline-flex; align-items: center;
          justify-content: center; width: 44px; height: 40px; cursor: pointer; }
        .toggle input { position: absolute; z-index: 1; inset: 0; margin: 0;
          width: 100%; height: 100%; opacity: 0; cursor: inherit; }
        .track { box-sizing: border-box; width: 34px; height: 20px; border-radius: 10px;
          background: var(--switch-unchecked-track-color, var(--disabled-text-color, #999));
          opacity: .65; transition: background .12s; }
        .track::after { content: ""; display: block; width: 16px; height: 16px;
          border-radius: 50%; margin: 2px; background: var(--switch-unchecked-button-color, #fff);
          transition: transform .12s; }
        .toggle input:checked + .track { background: var(--switch-checked-track-color, var(--primary-color)); opacity: 1; }
        .toggle input:checked + .track::after { transform: translateX(14px);
          background: var(--switch-checked-button-color, #fff); }
        .toggle input:focus-visible + .track { outline: 2px solid var(--primary-color); outline-offset: 3px; }
        .toggle input:disabled { cursor: default; }
        .toggle input:disabled + .track { opacity: .35; }
        .toggle.pending .track { outline: 1px dashed var(--primary-color); outline-offset: 3px; }
        .status { margin: 8px 0 0; font-size: 12px; line-height: 18px;
          color: var(--secondary-text-color); overflow-wrap: anywhere; }
        .status.error { color: var(--error-color, #db4437); }
        .status[hidden] { display: none; }
        ha-card.compact h2 { padding-bottom: 8px; }
        ha-card.compact .body { padding: 0 12px 10px; }
        ha-card.compact .schedule { grid-template-columns: 48px 1fr 1.4fr 1fr;
          grid-template-rows: 28px repeat(7, 44px); }
        ha-card.compact .full { display: none; }
        ha-card.compact .short { display: inline; }
        ha-card.compact .row-label { border-top: none; justify-content: center; }
        ha-card.compact .day { justify-content: flex-start;
          border-top: 1px solid var(--divider-color, rgba(127,127,127,.16)); }
        ha-card.compact .value { height: 36px; font-size: 16px; width: 76px; }
        ha-card.compact .minutes { width: 60px; }
        ha-card.compact .toggle { height: 44px; }
        @media (pointer: coarse) {
          .schedule { grid-template-rows: 28px repeat(3, 44px); }
          .toggle, .value { height: 44px; }
          .value { font-size: 16px; }
        }
      </style>
      <ha-card>
        <h2></h2>
        <div class="body">
          <table class="schedule" aria-label="Weekly listening schedule">
            <thead><tr><th class="corner"><span class="short">Day</span></th></tr></thead>
            <tbody>
              <tr class="enabled-row"><th class="row-label" scope="row"><span class="full">Enabled</span><span class="short">On</span></th></tr>
              <tr class="start-row"><th class="row-label" scope="row">Start</th></tr>
              <tr class="minutes-row"><th class="row-label" scope="row"><span class="full">Duration · min</span><span class="short">min</span></th></tr>
            </tbody>
          </table>
          <p id="schedule-status" class="status" role="status" aria-live="polite" hidden></p>
        </div>
      </ha-card>`;
    this._card = this.shadowRoot.querySelector("ha-card");
    this._status = this.shadowRoot.querySelector(".status");
    this._fields = new Map();
    this._dayHeaders = new Map();
    const header = this.shadowRoot.querySelector("thead tr");
    for (const [day, short, full] of EL_SCHEDULE_DAYS) {
      const th = document.createElement("th");
      th.className = "day";
      th.scope = "col";
      th.textContent = short;
      th.setAttribute("aria-label", full);
      header.append(th);
      this._dayHeaders.set(day, th);
      for (const kind of ["enabled", "start", "minutes"]) {
        const td = document.createElement("td");
        td.className = "cell";
        let input;
        if (kind === "enabled") {
          const label = document.createElement("label");
          label.className = "toggle";
          input = document.createElement("input");
          input.type = "checkbox";
          input.setAttribute("role", "switch");
          const track = document.createElement("span");
          track.className = "track";
          track.setAttribute("aria-hidden", "true");
          label.append(input, track);
          td.append(label);
          input.addEventListener("change", () => this._send(`${day}.${kind}`, input.checked));
        } else {
          input = document.createElement("input");
          input.className = `value ${kind}`;
          input.type = "text";
          input.autocomplete = "off";
          input.spellcheck = false;
          if (kind === "start") {
            input.maxLength = 5;
            input.placeholder = "HH:mm";
            input.setAttribute("inputmode", "text");
          } else {
            input.setAttribute("inputmode", "numeric");
          }
          input.addEventListener("focus", () => { this._fields.get(`${day}.${kind}`).dirty = false; });
          input.addEventListener("input", () => { this._fields.get(`${day}.${kind}`).dirty = true; });
          input.addEventListener("blur", () => this._commit(`${day}.${kind}`));
          input.addEventListener("keydown", event => {
            if (event.key === "Enter") {
              event.preventDefault();
              input.blur();
            } else if (event.key === "Escape") {
              event.preventDefault();
              this._writeValue(`${day}.${kind}`, true);
              input.blur();
            }
          });
          td.append(input);
        }
        input.dataset.day = day;
        input.dataset.kind = kind;
        input.setAttribute("aria-label", `${full} ${kind === "enabled" ? "enabled" : kind === "start" ? "start time (24-hour HH:mm)" : "duration in minutes"}`);
        input.setAttribute("aria-describedby", "schedule-status");
        this.shadowRoot.querySelector(`.${kind}-row`).append(td);
        this._fields.set(`${day}.${kind}`, { day, full, kind, input, cell: td, dirty: false });
      }
    }
    this._placeCells();
  }

  setConfig(config) {
    if (!config || !/^plan_[123]$/.test(config.plan_id || "")) {
      throw new Error("Weekly schedule requires plan_id: plan_1, plan_2, or plan_3.");
    }
    if (this._config?.plan_id !== config.plan_id) {
      this._clearPending();
      this._confirmed.clear();
      this._error = null;
    }
    this._config = { ...config };
    this.shadowRoot.querySelector("h2").textContent = config.title ?? "Weekly schedule";
    this._sync();
  }

  set hass(hass) { this._hass = hass; this._sync(); }
  get hass() { return this._hass; }
  getCardSize() { return this._compact ? 7 : 4; }
  getGridOptions() { return { columns: "full", rows: "auto" }; }

  connectedCallback() {
    if (!this._resizeObserver && typeof ResizeObserver !== "undefined") {
      this._resizeObserver = new ResizeObserver(entries => {
        const width = entries[0]?.contentRect.width;
        if (width > 0) this._setCompact(width < 600);
      });
      this._resizeObserver.observe(this);
    }
    if (this.clientWidth > 0) this._setCompact(this.clientWidth < 600);
    this._sync();
  }

  disconnectedCallback() {
    this._resizeObserver?.disconnect();
    this._resizeObserver = null;
    this._clearPending();
  }

  _setCompact(compact) {
    if (this._compact === compact) return;
    this._compact = compact;
    this._card.classList.toggle("compact", compact);
    this._placeCells();
  }

  _placeCells() {
    const place = (node, column, row) => {
      node.style.gridColumn = String(column);
      node.style.gridRow = String(row);
    };
    place(this.shadowRoot.querySelector(".corner"), 1, 1);
    ["enabled", "start", "minutes"].forEach((kind, index) => {
      place(this.shadowRoot.querySelector(`.${kind}-row .row-label`), this._compact ? index + 2 : 1, this._compact ? 1 : index + 2);
    });
    EL_SCHEDULE_DAYS.forEach(([day], index) => {
      place(this._dayHeaders.get(day), this._compact ? 1 : index + 2, this._compact ? index + 2 : 1);
      ["enabled", "start", "minutes"].forEach((kind, kindIndex) => {
        place(this._fields.get(`${day}.${kind}`).cell, this._compact ? kindIndex + 2 : index + 2, this._compact ? index + 2 : kindIndex + 2);
      });
    });
  }

  _entityId(key) {
    const [day, kind] = key.split(".");
    const domain = kind === "enabled" ? "switch" : kind === "start" ? "time" : "number";
    return `${domain}.el_${this._config.plan_id}_${day}_${kind}`;
  }

  _read(key) {
    const entity = this._hass?.states?.[this._entityId(key)];
    if (!entity) return { status: "missing", value: null, min: 1, max: 120 };
    if (["unavailable", "unknown"].includes(entity.state)) {
      return { status: "unavailable", value: null, min: 1, max: 120 };
    }
    const kind = this._fields.get(key).kind;
    let value;
    let min = 1;
    let max = 120;
    if (kind === "enabled") {
      if (!["on", "off"].includes(entity.state)) return { status: "unavailable", value: null, min, max };
      value = entity.state === "on";
    } else if (kind === "start") {
      const match = /^(\d{2}):(\d{2})(?::\d{2})?$/.exec(entity.state);
      if (!match || Number(match[1]) > 23 || Number(match[2]) > 59) return { status: "unavailable", value: null, min, max };
      value = `${match[1]}:${match[2]}`;
    } else {
      value = Number(entity.state);
      const entityMin = Number(entity.attributes?.min);
      const entityMax = Number(entity.attributes?.max);
      if (entity.attributes?.min != null && Number.isFinite(entityMin)) min = Math.ceil(entityMin);
      if (entity.attributes?.max != null && Number.isFinite(entityMax)) max = Math.floor(entityMax);
      if (min > max) { min = 1; max = 120; }
      if (entity.state.trim() === "" || !Number.isInteger(value)) return { status: "unavailable", value: null, min, max };
    }
    return { status: "ready", value, min, max };
  }

  _sync() {
    if (!this._config) return;
    for (const key of this._fields.keys()) {
      const confirmed = this._read(key);
      this._confirmed.set(key, confirmed);
      const pending = this._pending.get(key);
      if (pending && confirmed.status === "ready" && confirmed.value === pending.value) {
        clearTimeout(pending.timer);
        this._pending.delete(key);
      }
    }
    this._render();
  }

  _value(key) { return this._pending.get(key)?.value ?? this._confirmed.get(key)?.value; }

  _isEditable(key) {
    const field = this._fields.get(key);
    return this._confirmed.get(key)?.status === "ready" && !this._pending.has(key)
      && (field.kind === "enabled" || (this._confirmed.get(`${field.day}.enabled`)?.status === "ready" && this._value(`${field.day}.enabled`) === true));
  }

  _writeValue(key, force = false) {
    const { input, kind } = this._fields.get(key);
    if (!force && kind !== "enabled" && this.shadowRoot.activeElement === input) return;
    const value = this._value(key);
    if (kind === "enabled") input.checked = value === true;
    else input.value = value == null ? "" : String(value);
  }

  _render() {
    let unavailable = false;
    for (const [key, field] of this._fields) {
      const confirmed = this._confirmed.get(key);
      const status = confirmed?.status || "missing";
      if (status !== "ready") unavailable = true;
      const off = this._value(`${field.day}.enabled`) !== true;
      field.cell.classList.toggle("off", off && field.kind !== "enabled");
      field.input.disabled = !this._isEditable(key);
      field.input.classList.toggle("pending", this._pending.has(key));
      if (field.kind === "enabled") field.input.parentElement.classList.toggle("pending", this._pending.has(key));
      field.input.setAttribute("aria-busy", String(this._pending.has(key)));
      let title = status === "ready" ? "" : `${field.full} ${field.kind === "start" ? "start time" : field.kind === "minutes" ? "duration" : "switch"} ${status === "missing" ? "not found" : "unavailable"}`;
      if (field.kind === "minutes" && confirmed) {
        field.input.setAttribute("aria-valuemin", String(confirmed.min));
        field.input.setAttribute("aria-valuemax", String(confirmed.max));
        if (status === "ready") title = `${confirmed.min}–${confirmed.max} minutes`;
      }
      field.input.title = title;
      this._writeValue(key);
    }
    for (const [day, header] of this._dayHeaders) header.classList.toggle("off", this._value(`${day}.enabled`) !== true);
    const availability = unavailable ? "Some schedule controls are unavailable. Refresh the page or check the listening service." : "";
    this._status.textContent = this._error?.text || availability;
    this._status.classList.toggle("error", Boolean(this._error));
    this._status.hidden = !this._status.textContent;
  }

  _commit(key) {
    const field = this._fields.get(key);
    if (!this._isEditable(key)) { this._writeValue(key, true); return; }
    if (!field.dirty) { this._writeValue(key, true); return; }
    field.dirty = false;
    const text = field.input.value.trim();
    const confirmed = this._confirmed.get(key);
    let value;
    if (field.kind === "start") {
      const match = /^(\d{2}):(\d{2})$/.exec(text);
      if (!match || Number(match[1]) > 23 || Number(match[2]) > 59) {
        this._showError(key, `${field.full}: enter a 24-hour time as HH:mm (00:00–23:59).`);
        this._writeValue(key, true);
        return;
      }
      value = text;
    } else {
      value = /^\d+$/.test(text) ? Number(text) : NaN;
      if (!Number.isSafeInteger(value) || value < confirmed.min || value > confirmed.max) {
        this._showError(key, `${field.full}: duration must be a whole number from ${confirmed.min} to ${confirmed.max} minutes.`);
        this._writeValue(key, true);
        return;
      }
    }
    if (value === this._value(key)) {
      if (this._error?.key === key) this._error = null;
      this._writeValue(key, true);
      this._render();
      return;
    }
    this._send(key, value);
  }

  _send(key, value) {
    if (!this._isEditable(key) || !this._hass?.callService) { this._render(); return; }
    const field = this._fields.get(key);
    const sequence = ++this._sequence;
    const pending = { value, sequence };
    pending.timer = setTimeout(() => {
      if (this._pending.get(key)?.sequence !== sequence) return;
      this._pending.delete(key);
      this._showError(key, `${field.full}: Home Assistant did not confirm the change. The last confirmed value is shown.`);
      this._writeValue(key, true);
    }, 10000);
    this._pending.set(key, pending);
    if (this._error?.key === key) this._error = null;
    this._render();
    const entity_id = this._entityId(key);
    const domain = field.kind === "enabled" ? "switch" : field.kind === "start" ? "time" : "number";
    const service = field.kind === "enabled" ? (value ? "turn_on" : "turn_off") : "set_value";
    const data = field.kind === "enabled" ? { entity_id } : field.kind === "start" ? { entity_id, time: `${value}:00` } : { entity_id, value };
    Promise.resolve().then(() => this._hass.callService(domain, service, data)).catch(() => {
      if (this._pending.get(key)?.sequence !== sequence) return;
      clearTimeout(pending.timer);
      this._pending.delete(key);
      this._showError(key, `${field.full}: could not update ${field.kind === "start" ? "start time" : field.kind === "minutes" ? "duration" : "enabled switch"}. The last confirmed value is shown.`);
      this._writeValue(key, true);
    });
  }

  _showError(key, text) { this._error = { key, text }; this._render(); }
  _clearPending() {
    for (const pending of this._pending.values()) clearTimeout(pending.timer);
    this._pending.clear();
  }
}

if (!customElements.get("english-listening-schedule-card")) {
  customElements.define("english-listening-schedule-card", EnglishListeningScheduleCard);
}
window.customCards = window.customCards || [];
if (!window.customCards.some(card => card.type === "english-listening-schedule-card")) {
  window.customCards.push({ type: "english-listening-schedule-card", name: "English Listening Weekly Schedule", description: "Compact weekly schedule for an English Listening plan." });
}
