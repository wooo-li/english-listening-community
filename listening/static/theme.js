// Shared browser preference for the control pages and the audio library.
const key = "cuckoocue.theme";
const themes = new Set(["terra", "leaf", "marigold"]);

export function bindThemePicker(picker, apply) {
  function restore() {
    let saved;
    try { saved = localStorage.getItem(key); } catch { apply(); return; }
    picker.value = themes.has(saved) ? saved : "terra";
    apply();
  }
  function change() {
    try { localStorage.setItem(key, picker.value); } catch {}
    apply();
  }
  function storage(event) {
    if (event.key === key || event.key === null) restore();
  }
  picker.addEventListener("change", change);
  window.addEventListener("storage", storage);
  window.addEventListener("pageshow", restore);
  restore();
  return () => {
    picker.removeEventListener("change", change);
    window.removeEventListener("storage", storage);
    window.removeEventListener("pageshow", restore);
  };
}
