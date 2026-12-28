// Browser-local onboarding. No account, plan or server address is stored.
const REMINDER = "cuckoocue.homeScreen.until";
const THREE_DAYS = 72 * 60 * 60 * 1000;
const ICON = '<img src="/static/icons/apple-touch-icon.png" width="44" height="44" alt="">';
const paths = {
  down:'M6 9l6 6 6-6', next:'M9 6l6 6-6 6', back:'M15 6l-6 6 6 6', close:'M6 6l12 12M18 6 6 18',
  share:'M8 8H5a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V9a1 1 0 0 0-1-1h-3M12 15V2m-4 4 4-4',
  dots:'M12 5h.01M12 12h.01M12 19h.01',
  plus:'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM12 7v10M7 12h10',
  app:'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7M9 18h4M9 9h13M18 5l4 4-4 4',
  pages:'M7 7V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-2M3 7h14v14H3Z',
  copy:'M8 8h12v13H8ZM15 5V3H3v12h2',
};
const icon = key => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[key]}" stroke-width="${key==="dots"?4:1.8}"/></svg>`;
const action = (name, text) => `<button type="button" data-home-screen="${name}">${text}</button>`;

// Illustrations are non-interactive. Only the browser can add a shortcut.
function steps(ios, t) {
  const address = '<span class="address">CuckooCue</span>';
  const target = `<span class="target">${icon(ios?"share":"dots")}</span>`;
  const toolbar = ios ? icon("back")+address+target+icon("pages") : address+icon("pages")+target;
  const option = ios ? t("添加到主屏幕","Add to Home Screen")+icon("plus")
    : icon("app")+t("安装并创建快捷方式","Install and create shortcut")+icon("next");
  const toggle = ios ? `<div class="switch-line">${t("作为网页 App 打开","Open as Web App")}<i></i></div>` : "";
  const step = (title, body, art) => `<li><h3>${title}</h3><p>${body}</p>
    <div class="art" aria-hidden="true">${art}</div></li>`;
  return `<ol>${step(
    ios ? t("在 Safari 中轻点「共享」","Tap Share in Safari") : t("在 Chrome 中轻点「更多」","Open the Chrome menu"),
    ios ? t("如果没看到共享图标，先打开页面菜单。","If the icon is hidden, open the Page Menu first.")
        : t("轻点地址栏旁边的三个点。","Tap the three dots by the address bar."),
    `<div class="browser">${toolbar}</div>`
  )}${step(
    ios ? t("选择「添加到主屏幕」","Choose Add to Home Screen")
        : t("选择「安装并创建快捷方式」","Tap Install and create shortcut"),
    ios ? t("向下滑动共享菜单，找到带加号的选项。","Scroll down the share sheet to the plus icon.")
        : t("再选「创建快捷方式」。部分版本可直接选择「添加到主屏幕」。","Choose Create shortcut. Some versions show Add to Home screen instead."),
    `<div class="system-row">${option}</div>`
  )}${step(
    t("确认名称，轻点「添加」","Confirm the name and tap Add"),
    ios ? t("建议开启「作为网页 App 打开」。没有这个选项也可以直接添加。","Turn on Open as Web App if available. Otherwise, tap Add directly.")
        : t("若显示「安装」，按手机提示完成安装即可。","If Chrome offers Install instead, follow the prompts to finish."),
    `<div class="finish"><div>${ICON}<b>${t("布谷铃","CuckooCue")}</b><span>${t("添加","Add")}</span></div>${toggle}</div>`
  )}</ol>
  <details><summary>${t("找不到这个选项？","Can’t find the option?")}${icon("down")}</summary>
    <p>${ios ? t("滑到共享菜单底部，轻点「编辑操作」，把「添加到主屏幕」加入列表。",
                  "At the bottom of the share sheet, tap Edit Actions and enable “Add to Home Screen”.")
              : t("请确认已用 Chrome 打开此页。若弹出「创建快捷方式」或「安装」选项，任选一种并按提示完成。",
                  "Check that you’re in Chrome. Either Create shortcut or Install can put an icon on your Home screen.")}</p>
    ${action("other",t("我在其他浏览器中打开了此页","I’m using another browser")+icon("next"))}
  </details>`;
}

function otherBrowser(browser, t) {
  return `<h3>${t("请用 "+browser+" 打开","Open in "+browser)}</h3>
    <p>${t("当前浏览器可能无法添加图标。复制链接，粘贴到 "+browser+" 的地址栏，再打开此页。",
           "This browser may not support shortcuts. Copy the link and paste it into the address bar in "+browser+".")}</p>
    <div class="copy-link"><input aria-label="${t("控制页链接","Control page link")}" readonly>
      ${action("copy",icon("copy")+t("复制链接","Copy link"))}</div>
    <p role="status"></p>
    ${action("steps",t("查看 "+browser+" 添加步骤","Show "+browser+" steps")+icon("next"))}`;
}

async function copyLink(field, t) {
  field.focus();
  field.select();
  field.setSelectionRange(0, field.value.length);
  let copied = false;
  try {
    await navigator.clipboard.writeText(field.value);
    copied = true;
  } catch {
    // Plain HTTP on a home LAN may only support the legacy copy command.
    try { copied = document.execCommand("copy"); } catch { /* Keep the text selected. */ }
  }
  field.parentElement.nextElementSibling.textContent = copied
    ? t("已复制","Link copied") : t("请长按链接并复制。","Touch and hold the link to copy it.");
}

export function homeScreenGuide(language, render) {
  const ua = navigator.userAgent;
  const ios = /iPhone|iPod/.test(ua);
  if (!ios && !/Android.*Mobile/i.test(ua)) return null;
  const browser = ios ? "Safari" : "Chrome";
  const supported = ios ? /Safari\//.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS/.test(ua)
    : /Chrome\//.test(ua) && !/; wv\)|EdgA|OPR\/|SamsungBrowser/.test(ua);
  const embedded = /MicroMessenger|FBAN|FBAV|Instagram/i.test(ua);
  const standalone = matchMedia("(display-mode: standalone)");
  const footer = document.getElementById("home-screen-link");
  const dialog = document.getElementById("home-screen-guide");
  const t = (zh,en) => language()==="zh-Hans" ? zh : en;
  const title = () => t("添加到主屏幕","Add to Home Screen");
  let timer, visible=false, other=false;
  const events = new AbortController();
  const options = {signal:events.signal};

  function refresh() {
    clearTimeout(timer);
    footer.hidden = standalone.matches || navigator.standalone===true;
    let remaining = 0;
    if (footer.hidden) {
      dialog.close();
    } else {
      try {
        const now = Date.now();
        let until = localStorage.getItem(REMINDER);
        if (until===null) {
          until = String(now+THREE_DAYS);
          localStorage.setItem(REMINDER,until);
        }
        remaining = Number(until)-now;
      } catch { /* Without storage, offer the footer only instead of prompting on every visit. */ }
    }
    visible = remaining>0 && remaining<=THREE_DAYS;
    if (visible) timer = setTimeout(sync,remaining);
  }
  function sync() {
    const before = visible;
    refresh();
    if (visible!==before) render();
  }
  function show() {
    dialog.innerHTML = `<header>${ICON}<div><h2 id="home-screen-title">${title()}</h2>
      <small>${ios?"iOS":"Android"} · ${browser}</small></div>
      <button type="button" data-home-screen="close" aria-label="${t("关闭","Close")}" autofocus>${icon("close")}</button></header>
      <div class="steps">${other?otherBrowser(browser,t):steps(ios,t)}</div>
      <footer>${action("close",t("知道了","Got it"))}</footer>`;
    // Never copy a plan hash, setup token or return URL into another browser.
    if (other) dialog.querySelector("input").value = location.origin + "/";
    else dialog.querySelector("details").addEventListener("toggle",event=>{
      if (event.target.open) event.target.scrollIntoView({block:"nearest"});
    });
    if (!dialog.open) dialog.showModal();
    else dialog.querySelector("[autofocus]").focus();
  }
  function localize() {
    footer.innerHTML = icon("plus")+title();
    if (dialog.open) show();
  }
  document.getElementById("workspace").addEventListener("click",event=>{
    const button = event.target.closest("[data-home-screen]");
    if (!button) return;
    switch (button.dataset.homeScreen) {
      case "dismiss":
        try { localStorage.setItem(REMINDER,"0"); } catch { /* Hide for this page. */ }
        clearTimeout(timer);
        visible=false;
        render();
        break;
      case "open": other=!supported || embedded; show(); break;
      case "other": other=true; show(); break;
      case "steps": other=false; show(); break;
      case "copy": void copyLink(dialog.querySelector("input"),t); break;
      case "close": dialog.close(); break;
    }
  },options);
  window.addEventListener("storage",event=>{
    if (event.key===REMINDER || event.key===null) sync();
  },options);
  window.addEventListener("pageshow",sync,options);
  document.addEventListener("visibilitychange",sync,options);
  standalone.addEventListener("change",sync,options);
  refresh();
  localize();
  return {
    hint() {
      if (!visible) return "";
      return `<aside id="home-screen-tip">${ICON}<div>
        <strong>${t("把布谷铃添加到主屏幕","Add CuckooCue to your Home Screen")}</strong>
        <p>${t("下次轻点小屋图标，直接打开控制页。","Tap the little house to open your plans next time.")}</p>
        <div>${action("open",t("查看添加方法","Show me how")+icon("next"))}
          ${action("dismiss",t("暂时不用","Not now"))}</div></div></aside>`;
    },
    localize,
    stop() {
      clearTimeout(timer);
      events.abort();
      footer.hidden=true;
      dialog.close();
    }
  };
}
