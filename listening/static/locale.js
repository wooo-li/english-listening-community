/* Device-local interface preference. It never changes plans or backend state. */
const KEY = "english-listening.locale";
const VALUES = new Set(["auto", "en", "zh-Hans"]);
const normalize = value => VALUES.has(value) ? value : "auto";
let memory;

function storedPreference() {
  if (memory !== undefined) return memory;
  try { return normalize(localStorage.getItem(KEY)); }
  catch (_) { return "auto"; }
}

export function getLocale() {
  const preference = storedPreference();
  const browser = /^zh(?:[-_]|$)/i.test(navigator.language || "") ? "zh-Hans" : "en";
  return {preference, language: preference === "auto" ? browser : preference};
}

const listeners = new Set();
function notify() {
  const state = getLocale();
  for (const listener of [...listeners]) listener(state);
}

export function setLocalePreference(value) {
  if (!VALUES.has(value)) throw new RangeError("Unsupported interface language preference.");
  memory = value;
  try {
    if (value === "auto") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, value);
  } catch (_) { /* Keep this page usable when device storage is unavailable. */ }
  notify();
}

export function subscribeLocale(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

window.addEventListener("storage", event => {
  if (event.key !== KEY && event.key !== null) return;
  // A storage event is sent to other same-origin tabs, not its originating tab.
  memory = undefined;
  notify();
});
window.addEventListener("languagechange", notify);
