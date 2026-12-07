const illustrations = [
  ["minimal", "山林", "Forest"],
  ["minimal", "日出", "Sunrise"],
  ["minimal", "月夜", "Moonlight"],
  ["minimal", "树屋", "Treehouse"],
  ["story", "红狐狸", "Red fox"],
  ["story", "蒲公英兔", "Dandelion rabbit"],
  ["story", "报春布谷", "Singing cuckoo"],
  ["story", "小熊与蜜罐", "Honey bear"],
  ["story", "蒸汽火车", "Steam train"],
  ["story", "海湾帆船", "Sailboat"],
  ["story", "热气球", "Hot-air balloon"],
  ["story", "花篮单车", "Flower bicycle"],
  ["story", "留声机", "Gramophone"],
  ["story", "小提琴", "Violin"],
  ["story", "行进小鼓", "Marching drum"],
  ["story", "窗边钢琴", "Window piano"],
  ["story", "星际火箭", "Space rocket"],
  ["story", "山丘城堡", "Hilltop castle"],
  ["story", "深海鲸歌", "Ocean whale"],
  ["story", "蕨林恐龙", "Fernland dinosaur"],
  ["minimal", "海岬灯塔", "Cape lighthouse"],
  ["minimal", "雪岭", "Snow peaks"],
  ["minimal", "蜿蜒河谷", "River bend"],
  ["minimal", "麦田风车", "Meadow windmill"],
  ["apple", "月牙星环", "Lunar orbit"],
  ["apple", "缎带心", "Ribbon heart"],
  ["apple", "碧海潮汐", "Sea-glass tide"],
  ["apple", "琥珀双环", "Amber rings"],
  ["apple", "云蓝耳机", "Blue headphones"],
  ["apple", "翻页", "Turning pages"],
  ["apple", "纸飞机", "Paper plane"],
  ["apple", "莓果音符", "Berry notes"],
];

const styles = {minimal:["山野极简","Minimal landscapes"], story:["儿童绘本","Picture book"], apple:["苹果风","Apple-inspired"]};
const asset = id => `/static/plan-covers/${id}.jpg`;
const playlistImages = new Map();

function playlistArtwork(uri) {
  const cached = playlistImages.get(uri);
  if (cached && cached.until > Date.now()) return cached.result;
  const result = new Promise(resolve => {
    const probe = new Image();
    probe.onload = () => resolve(probe.src);
    probe.onerror = () => resolve("");
    probe.src = "/api/library/cover?uri=" + encodeURIComponent(uri);
  });
  playlistImages.set(uri, {result, until: Date.now() + 60000});
  return result;
}

export function coverMarkup(config, fallback) {
  return `<cq-plan-cover data-manual="${Number(config.cover_illustration) || 0}" data-fallback="${Number(fallback) || 1}" data-playlist="${encodeURIComponent(config.playlist_uri || "")}"></cq-plan-cover>`;
}

class PlanCover extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"}).innerHTML = `<style>
      :host{display:inline-block;width:54px;height:54px;flex:none;vertical-align:middle}
      :host([hidden]){display:none}img{width:100%;height:100%;object-fit:cover;border-radius:9px;display:block}
      </style><img alt="">`;
  }
  connectedCallback() {
    if (this.hasAttribute("data-fallback")) {
      this.configure({cover_illustration:Number(this.dataset.manual), playlist_uri:decodeURIComponent(this.dataset.playlist)}, Number(this.dataset.fallback));
    }
  }
  configure(config, fallback) {
    const illustration = config.cover_illustration || fallback || 1;
    const uri = !config.cover_illustration && config.playlist_uri;
    const key = JSON.stringify([illustration, uri]);
    if (this.coverKey === key && (!uri || this.expires > Date.now())) return;
    const img = this.shadowRoot.querySelector("img");
    if (this.coverKey !== key) { img.src = asset(illustration); this.dataset.source = "illustration"; }
    this.coverKey = key;
    this.expires = Date.now() + 60000;
    if (uri) playlistArtwork(uri).then(src => {
      if (this.coverKey === key) {
        if (src) img.src = src;
        else img.src = asset(illustration);
        this.dataset.source = src ? "playlist" : "illustration";
      }
    });
  }
}
customElements.define("cq-plan-cover", PlanCover);

class CoverPicker extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"}).innerHTML = `<style>
      :host{display:block;margin:18px 0}:host([hidden]),[hidden]{display:none!important}
      fieldset{border:0;border-block-start:1px solid var(--el-line);margin:0;padding:12px 0;min-width:0}
      legend{padding:0 .55em 0 0;font-weight:650} select,button{font:inherit;color:inherit}
      select,button{background:var(--card-background-color,#fff);border:1px solid var(--el-line);border-radius:8px}
      .row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}select{padding:8px;max-width:100%}
      .modes{display:grid;gap:6px}.modes label{cursor:pointer}.modes input{accent-color:var(--primary-color)}.help{color:var(--el-muted);font-size:.9em;margin:.6em 0}.choices{margin-top:14px} .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(80px,1fr));gap:8px;margin-top:10px}
      button{padding:5px;cursor:pointer;min-width:0;font-size:.86em;position:relative}button img{display:block;width:100%;aspect-ratio:1;object-fit:cover;border-radius:5px;margin-bottom:4px}
      [aria-pressed=true]{outline:2px solid var(--primary-color);outline-offset:-2px}
      [aria-pressed=true]::after{content:"✓";position:absolute;right:7px;top:7px;border-radius:50%;width:19px;background:var(--primary-color);color:white}
      :focus-visible{outline:3px solid var(--primary-color);outline-offset:2px}
      </style><fieldset><legend></legend><div class="row"><cq-plan-cover></cq-plan-cover><div class="modes"><label><input type="radio" name="cover-mode" value="auto"> <span></span></label><label><input type="radio" name="cover-mode" value="manual"> <span></span></label></div></div><p class="help"></p>
      <div class="choices"><select class="style"></select><div class="grid"></div></div></fieldset>`;
    this.el = selector => this.shadowRoot.querySelector(selector);
    this.filter = "minimal";
    this.el(".modes").onchange = e => this.choose(e.target.value === "auto" ? 0 : this.lastManual || this.fallback);
    this.el(".style").onchange = e => { this.filter = e.target.value; this.drawGrid(); };
    this.el(".grid").onclick = e => {
      const button = e.target.closest("button");
      if (button) this.choose(Number(button.value));
    };
  }
  choose(id) {
    this.dispatchEvent(new CustomEvent("cover-change", {detail:id}));
  }
  configure(config, fallback, language, disabled) {
    const lang = language === "zh-Hans" ? 0 : 1;
    const id = config.cover_illustration || 0;
    this.fallback = fallback || 1;
    if (id && id !== this.current) this.filter = illustrations[id-1][0];
    if (id) this.lastManual = id;
    if (this.lang !== lang) {
      this.lang = lang;
      const label = ["计划封面","Plan cover"][lang];
      this.el("legend").textContent = label;
      this.el(".modes label:first-child span").textContent = ["跟随播放列表封面","Use playlist cover"][lang];
      this.el(".modes label:last-child span").textContent = ["手动选择插画","Choose an illustration"][lang];
      this.el(".help").textContent = ["播放列表暂无封面时，使用为这个计划随机选定的插画。","If the playlist has no cover, this plan keeps its randomly assigned illustration."][lang];
      this.el(".style").setAttribute("aria-label",["插画风格","Illustration style"][lang]);
      this.el(".style").replaceChildren(...Object.entries(styles).map(([key,names])=>new Option(names[lang],key)));
    }
    this.current = id;
    this.el("fieldset").disabled = disabled;
    this.el(id ? 'input[value="manual"]' : 'input[value="auto"]').checked = true;
    this.el(".help").hidden = Boolean(id);
    this.el(".choices").hidden = !id;
    this.el("cq-plan-cover").configure(config, this.fallback);
    if (id) this.drawGrid();
  }
  drawGrid() {
    this.el(".style").value = this.filter;
    const grid = this.el(".grid");
    const key = this.filter + this.lang;
    if (this.gridKey !== key) {
      this.gridKey = key;
      grid.innerHTML = illustrations.map(([style,zh,en],index) => style === this.filter
        ? `<button type="button" value="${index+1}"><img alt="" src="${asset(index+1)}">${this.lang ? en : zh}</button>` : "").join("");
    }
    for (const button of grid.children) button.setAttribute("aria-pressed",String(Number(button.value)===this.current));
  }
}
customElements.define("cq-cover-picker", CoverPicker);
