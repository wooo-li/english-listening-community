/* A nonsecret per-origin browser reference. It is never authentication or a
 * saved output ID. Both Controls and Receiver must use the same stored value. */
const KEY = "english-listening.receiver.browser-ref";
// Named windows are shared across origins in a browsing context group. Include
// the application origin so another server/port cannot replace this receiver.
export const RECEIVER_WINDOW_NAME = "english-listening-local-receiver:" + encodeURIComponent(location.origin);

export function getBrowserRef() {
  try {
    const existing = localStorage.getItem(KEY);
    if (/^[a-f0-9]{32}$/.test(existing || "")) return existing;
    const bytes = new Uint8Array(16);
    globalThis.crypto.getRandomValues(bytes);
    const reference = Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
    localStorage.setItem(KEY, reference);
    if (localStorage.getItem(KEY) !== reference) throw new Error("storage");
    return reference;
  } catch (_) {
    throw new Error("Allow browser storage to connect a local receiver.");
  }
}
