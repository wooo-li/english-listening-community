/* Control-side launch adapter. Opening, verified selection and Save are separate.
 * Window messages only request a fresh authenticated status read; they never
 * authorize binding or playback. Device catalog refresh remains manual. */
import {getBrowserRef} from "/static/receiver-identity.js";
import {getLocale, subscribeLocale} from "./locale.js";

const pause = (milliseconds, signal) => new Promise((resolve, reject) => {
  if (signal?.aborted) { reject(new DOMException("Cancelled", "AbortError")); return; }
  const abort = () => { clearTimeout(timer); reject(new DOMException("Cancelled", "AbortError")); };
  const timer = setTimeout(() => { signal?.removeEventListener("abort", abort); resolve(); }, milliseconds);
  signal?.addEventListener("abort", abort, {once:true});
});

export class ReceiverControls {
  constructor({api, post, changed, expired}) {
    this.api = api; this.post = post; this.changed = changed; this.expired = expired;
    this.managed = new Map(); this.stopped = false; this.window = null; this.operations = new Set();
    this.statusRevision = 0;
    this.onMessage = event => {
      if (event.origin !== location.origin || !this.window || event.source !== this.window) return;
      if (event.data?.type === "english-listening:receiver-return") this.hideReceiver();
      else if (event.data?.type === "english-listening:receiver-changed") this.refresh().catch(() => {});
    };
    window.addEventListener("message", this.onMessage);
    // Another same-origin tab may have no opener after a direct launch/reload.
    // Broadcasts are untrusted hints only and cannot supply an output identity.
    if (typeof BroadcastChannel !== "undefined") {
      this.channel = new BroadcastChannel("english-listening.receiver.lifecycle");
      this.channel.onmessage = event => {
        if (event.data?.type !== "english-listening:receiver-changed" || this.stopped) return;
        clearTimeout(this.hintTimer);
        this.hintTimer = setTimeout(() => this.refresh().catch(() => {}), 100);
      };
    }
  }

  device(playerId) { return this.managed.get(playerId) || null; }
  thisBrowserDevice() { return [...this.managed.values()].find(item => item.this_browser === true) || null; }

  async refresh() {
    if (this.stopped) return;
    let browserRef;
    try { browserRef = getBrowserRef(); } catch (_) { return; }
    const revision = ++this.statusRevision;
    const result = await this.api("/api/receivers/current?browser_ref=" + encodeURIComponent(browserRef));
    if (this.stopped || revision !== this.statusRevision || result.browser_ref !== browserRef || !Array.isArray(result.managed_players)) return;
    this.managed = new Map(result.managed_players.filter(item => item && typeof item.player_id === "string")
      .map(item => [item.player_id, {...item, this_browser:item.this_browser === true}]));
    if (result.receiver?.player_id) this.managed.set(result.receiver.player_id, {...result.receiver, this_browser:true});
    this.changed?.();
  }

  openWindow() {
    if (this.stopped) return false;
    let focused = document.activeElement;
    while (focused?.shadowRoot?.activeElement) focused = focused.shadowRoot.activeElement;
    if (!this.dialog?.contains(focused)) this.returnFocus = focused;
    if (!this.dialog) this.createPanel();
    if (!this.dialog.open) this.dialog.showModal();
    this.closeButton.focus();
    return true;
  }

  createPanel() {
    // Browser-owned popups can be disposable previews (Arc Peek). Keep one
    // audio document inside Controls instead. Closing/returning hides the panel
    // only; the iframe and its AudioContext/socket remain alive until logout or
    // navigation destroys Controls, or the user explicitly disconnects audio.
    const style = document.createElement("style");
    style.textContent = `
      .el-receiver-panel{padding:0;border:1px solid #dfe3e7;border-radius:14px;width:min(900px,calc(100vw - 32px));height:min(820px,calc(100dvh - 32px));max-width:none;max-height:none;background:#f7f8fa;color:#202124;box-shadow:0 16px 60px #0004}
      .el-receiver-panel::backdrop{background:#0007}
      .el-receiver-panel[open]{display:flex;flex-direction:column}
      .el-receiver-panel-header{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 16px;border-bottom:1px solid #dfe3e7;background:#fff;flex:none}
      .el-receiver-panel-title{margin:0;font:600 14px Arial,Helvetica,sans-serif}
      .el-receiver-panel-close{font:14px Arial,Helvetica,sans-serif;min-height:38px;padding:6px 12px;border:1px solid #dfe3e7;border-radius:7px;background:transparent;color:inherit;cursor:pointer}
      .el-receiver-panel-close:focus-visible{outline:2px solid #009ac7;outline-offset:3px}
      .el-receiver-panel iframe{display:block;width:100%;height:100%;border:0;flex:1;min-height:0;background:inherit}
      @media(prefers-color-scheme:dark){.el-receiver-panel{background:#111416;color:#e2e5e9;border-color:#343b42}.el-receiver-panel-header{background:#1b1f23;border-color:#343b42}.el-receiver-panel-close{border-color:#343b42}}
      @media(max-width:500px){.el-receiver-panel{width:100vw;height:100dvh;border-radius:0;border:0;margin:0}.el-receiver-panel-close{min-height:44px}}
    `;
    const dialog = document.createElement("dialog");
    dialog.className = "el-receiver-panel";
    dialog.dataset.localReceiverPanel = "";
    const header = document.createElement("div"); header.className = "el-receiver-panel-header";
    const title = document.createElement("h2"); title.className = "el-receiver-panel-title";
    const close = document.createElement("button"); close.type = "button";
    close.className = "el-receiver-panel-close"; close.dataset.closeReceiverPanel = "";
    const frame = document.createElement("iframe");
    frame.dataset.localReceiverFrame = "";
    frame.allow = "autoplay";
    frame.src = new URL("/receiver?embedded=1", location.origin).href;
    header.append(title, close); dialog.append(header, frame);
    const draw = () => {
      const zh = getLocale().language === "zh-Hans";
      title.textContent = zh ? "本机接收端" : "Local receiver";
      close.textContent = zh ? "返回控制页" : "Back to controls";
      dialog.setAttribute("aria-label", title.textContent);
      frame.title = title.textContent;
    };
    close.addEventListener("click", () => this.hideReceiver());
    dialog.addEventListener("cancel", event => { event.preventDefault(); this.hideReceiver(); });
    this.dialog = dialog; this.frame = frame; this.panelStyle = style; this.closeButton = close;
    document.head.append(style); document.body.append(dialog);
    this.window = frame.contentWindow;
    this.unsubscribeLocale = subscribeLocale(draw); draw();
  }

  hideReceiver() {
    if (!this.dialog?.open) return;
    this.dialog.close();
    if (this.returnFocus?.isConnected) this.returnFocus.focus();
  }

  async open(context) {
    const opened = this.openWindow();
    if (!opened) context.onStatus?.("Could not open the local receiver. Try again.");
    else context.onStatus?.("Select Enable audio in the receiver panel, then return here to save. Keep this control page open.");
    return this.verify(context);
  }

  async verify(context) {
    // Re-check a still-current draft after an expired launch without reopening
    // or redirecting its audio page. All identity/edit/selection fences below
    // are identical to an ordinary launch; lifecycle hints cannot bind output.
    const {signal, onStatus, ...association} = context;
    const browserRef = getBrowserRef();
    const localAbort = new AbortController(); this.operations.add(localAbort);
    const abort = () => localAbort.abort();
    signal?.addEventListener("abort", abort, {once:true});
    if (signal?.aborted) abort();
    try {
      if (localAbort.signal.aborted || this.stopped) throw new DOMException("Cancelled", "AbortError");
      const launch = await this.post("/api/receivers/launch", {browser_ref:browserRef, ...association});
      if (typeof launch.flow !== "string" || launch.flow.length > 160) throw new Error("Could not verify this receiver. Try again.");
      const deadline = Date.now() + Math.min(120, Math.max(1, Number(launch.expires_in) || 120)) * 1000;
      while (Date.now() < deadline && !this.stopped) {
        if (localAbort.signal.aborted) throw new DOMException("Cancelled", "AbortError");
        const result = await this.api("/api/receivers/launch/" + encodeURIComponent(launch.flow), {signal:localAbort.signal});
        if (result.flow !== launch.flow || result.plan_id !== association.plan_id
            || result.edit_nonce !== association.edit_nonce || result.selection_epoch !== association.selection_epoch) {
          throw new Error("Could not verify this receiver. Try again.");
        }
        if (result.status === "ready" && result.receiver?.ready === true && typeof result.receiver.player_id === "string") {
          // The authenticated server's result is the authority, not a popup
          // message, player name, arbitrary browser ID or the newest MA device.
          // A focus/catalog refresh may still be returning its earlier offline
          // snapshot. Do not let it overwrite this newer verified launch.
          ++this.statusRevision;
          this.managed.set(result.receiver.player_id, {...result.receiver, this_browser:true});
          this.changed?.();
          return result.receiver;
        }
        if (result.status === "expired") break;
        await pause(1000, localAbort.signal);
      }
      throw new Error("Connection timed out. Open the receiver and try again.");
    } catch (error) {
      if (error.status === 401) this.expired?.();
      throw error;
    } finally {
      signal?.removeEventListener("abort", abort); this.operations.delete(localAbort);
    }
  }

  stop() {
    this.stopped = true;
    ++this.statusRevision;
    for (const controller of this.operations) controller.abort();
    this.operations.clear(); window.removeEventListener("message", this.onMessage);
    clearTimeout(this.hintTimer); this.channel?.close();
    this.unsubscribeLocale?.();
    if (this.dialog?.open) this.dialog.close();
    this.dialog?.remove(); this.panelStyle?.remove();
    this.window = null; this.frame = null; this.dialog = null;
  }
}
