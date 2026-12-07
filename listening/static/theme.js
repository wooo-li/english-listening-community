// The theme preference is shared by same-origin pages, including the receiver iframe.
const key = "cuckoocue.theme";
const themes = new Set(["terra", "leaf", "marigold"]);

export function observeTheme(apply) {
  function restore() {
    let saved;
    try { saved = localStorage.getItem(key); } catch {}
    apply(themes.has(saved) ? saved : "terra");
  }
  function storage(event) {
    if (event.key === key || event.key === null) restore();
  }
  window.addEventListener("storage", storage);
  window.addEventListener("pageshow", restore);
  restore();
  return () => {
    window.removeEventListener("storage", storage);
    window.removeEventListener("pageshow", restore);
  };
}

export function bindThemePicker(picker, apply) {
  const unsubscribe = observeTheme(theme => {
    picker.value = theme;
    apply();
  });
  function change() {
    try { localStorage.setItem(key, picker.value); } catch {}
    apply();
  }
  picker.addEventListener("change", change);
  return () => {
    picker.removeEventListener("change", change);
    unsubscribe();
  };
}
