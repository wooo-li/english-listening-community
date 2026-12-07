import {coverMarkup} from "./plan-covers.js";

// Navigation around the shared Plan card. Playback and editing still use the card's service adapter.
const text = {
  en: {home:"My plans", upcoming:"Next scheduled listening", collection:"Current plans", today:"Today", min:"min", archive:"Past plans", history:"Listening history", create:"Create plan", empty:"No current plans", emptyArchive:"No past plans",
    details:"Details", clone:"Create from this plan", active:"Schedule enabled", paused:"Schedule paused", manual:"Play on demand",
    now:"Play now", resume:"Resume", stop:"Pause playback",
    completed:"Completed", cancelled:"Cancelled", completedOn:"Completed on", cancelledOn:"Cancelled on", cancel:"Cancel plan", confirm:"Cancel this plan and move it to Past plans? Its settings and progress will be retained.",
    replay:"Listen again", next:"Next", unscheduled:"No scheduled days", track:"Track", remaining:"Session remaining", missing:"Plan not found", fresh:"Not started"},
  "zh-Hans": {home:"我的计划", upcoming:"下次定时熏听", collection:"当前计划", today:"今天", min:"分钟", archive:"历史计划", history:"熏听历史", create:"创建计划", empty:"当前没有计划", emptyArchive:"暂无历史计划",
    details:"详细信息", clone:"用此计划再建一个", active:"定时已启用", paused:"定时已暂停", manual:"仍可点播",
    now:"立即播放", resume:"继续播放", stop:"暂停播放",
    completed:"已完成", cancelled:"已取消", completedOn:"完成于", cancelledOn:"取消于", cancel:"取消计划", confirm:"取消这个计划并移入历史计划？将保留原有设置和学习进度。",
    replay:"再听一遍", next:"下次", unscheduled:"没有启用的日期", track:"音频", remaining:"本次剩余", missing:"找不到此计划", fresh:"尚未开始"}
};
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const link = (hash, label) => `<a class="button" href="#${hash}">${esc(label)}</a>`;
const button = (action, id, label, disabled) => `<button data-plan-action="${action}" data-id="${id}" ${disabled?"disabled":""}>${label}</button>`;
const planID = /^plan_(?:[123]|[0-9a-f]{32})$/;
export class PlanDirectory {
  constructor(host, language, mutate) {
    this.host = host;
    this.language = language;
    this.mutate = mutate;
    this.panel = document.querySelector("#directory");
    this.error = document.querySelector("#directory-error");
    this.picker = document.querySelector("#home-theme");
    this.click = event => this.act(event);
    this.panel.addEventListener("click", this.click);
  }
  close(){
    this.panel.removeEventListener("click", this.click);
    this.view = null;
    this.appearance();
  }
  get mark(){ return "/static/icons/cuckoo-" + this.picker.value + ".svg"; }
  appearance(){
    const detail = this.view === "detail";
    this.host.card.toggleAttribute("cuckoo-detail", detail || this.creating);
    if (!this.view) return;
    const page = detail ? this.host.plans.get(this.host.planId)?.config.name || this.copy.details
      : this.view === "past" ? this.copy.archive : this.view === "stats" ? this.copy.history
      : this.creating ? this.copy.create : this.copy.home;
    const title = page + " · CuckooCue";
    if (document.title !== title) document.title = title;
  }
  deviceName(s){
    const device = this.host.payload(s).player_options.find(d => d.player_id === s.config.player_id);
    return device?.name || s.config.player_id || "";
  }
  upcoming(entries){
    // The scheduler already accounts for pauses, completion and skipped dates.
    const next = entries.filter(s => s.config.enabled && Date.parse(s.next_run) > Date.now())
      .sort((a,b) => Date.parse(a.next_run) - Date.parse(b.next_run))[0];
    if (!next) return "";
    const date = new Date(next.next_run), zone = {timeZone:this.host.context.timezone};
    const language = this.language(), copy = this.copy;
    const day = new Intl.DateTimeFormat("en-US",{...zone,weekday:"short"}).format(date).toLowerCase();
    const calendar = new Intl.DateTimeFormat(language,{...zone,month:"short",day:"numeric"});
    const dayLabel = calendar.format(date) === calendar.format(new Date()) ? copy.today : calendar.format(date);
    const time = new Intl.DateTimeFormat(language,{...zone,hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).format(date);
    const minutes = next.config.days?.[day]?.minutes;
    const info = [this.deviceName(next), minutes ? minutes + " " + copy.min : ""].filter(Boolean).join(" · ");
    return `<a class="next-session" href="#${next.id}"><span class="next-copy"><small>${copy.upcoming}</small>
      <time datetime="${esc(next.next_run)}">${esc(dayLabel)} ${time}</time><strong>${esc(next.config.name)}</strong>
      <span>${esc(info)}</span></span><span class="clock-art" aria-hidden="true"><img src="${this.mark}" alt=""></span></a>`;
  }
  get copy(){return text[this.language()] || text.en;}
  route(){
    // A new or cloned plan has no durable draft until its first save.
    if(this.creating && this.host.card._editing){
      this.host.card._config.cancelCreation = () => {};
      this.host.card._cancelEdit();
    }
    const hash = location.hash.slice(1);
    const clone = hash.startsWith("clone-") && planID.test(hash.slice(6)) ? hash.slice(6) : "";
    this.creating = hash === "new" || !!clone;
    this.source = clone;
    this.view = this.creating ? "create" : planID.test(hash) ? "detail" : hash === "history" ? "stats" : hash === "past" ? "past" : "home";
    this.host.planId = this.creating ? "plan_new" : this.view === "detail" ? hash : "";
    this.template = null;
    this.editOpened = false;
    this.error.textContent = "";
    this.host.card.setConfig(this.host.cardConfig());
  }
  draft(){
    if(this.template)return this.template;
    const src = this.host.plans.get(this.source);
    if(this.source && !src?.archived)return null;
    const config = JSON.parse(JSON.stringify(src?.config || this.host.context.plan_defaults));
    config.name = src ? (src.config.name.slice(0,45)+" · "+this.copy.replay) : "";
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    this.newId = "plan_"+Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");
    this.template = {id:"plan_new",fallback_cover: bytes.at(-1) % 32 + 1,config,draft:config,revision:0,progress:{},actions:[],playback_state:"Ready"};
    return this.template;
  }
  banner(s){
    const t=this.copy, on=s.config.enabled;
    const next=s.next_run && new Intl.DateTimeFormat(this.language(),{weekday:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23",timeZone:this.host.context.timezone}).format(new Date(s.next_run));
    return `<div class="schedule-strip ${on?"scheduled":"paused"}"><strong>${on?t.active:t.paused}</strong><span>${on?(next?t.next+" · "+next:t.unscheduled):t.manual}</span></div>`;
  }
  archiveDay(at){
    if (!at) return "";
    // Migrated plans may have only a household calendar date.
    if (/^\d{4}-\d{2}-\d{2}$/.test(at)) return at;
    const instant = Date.parse(at);
    if (!Number.isFinite(instant)) return "";
    return new Intl.DateTimeFormat("sv-SE", {
      timeZone:this.host.context.timezone || "UTC", year:"numeric", month:"2-digit", day:"2-digit"
    }).format(instant);
  }
  archiveBadge(archive, day){
    const cancelled = archive.reason === "cancelled";
    const label = this.copy[day ? (cancelled ? "cancelledOn" : "completedOn") : archive.reason];
    const date = day && new Intl.DateTimeFormat(this.language(), {
      timeZone:"UTC", year:"numeric", month:"long", day:"numeric"
    }).format(new Date(day+"T00:00:00Z"));
    return `<span class="archive-badge ${cancelled?"cancelled":""}">${esc(label)}${date?` <time datetime="${day}">${esc(date)}</time>`:""}</span>`;
  }
  archiveList(entries){
    return entries.map(plan => ({plan, day:this.archiveDay(plan.archived.at)}))
      .sort((a,b) => b.day.localeCompare(a.day) || Date.parse(b.plan.archived.at)-Date.parse(a.plan.archived.at))
      .map(({plan,day}) => {
        const info = [plan.archived.playlist || this.host.payload(plan).playlist_label, this.deviceName(plan)].filter(Boolean).join(" · ");
        return `<article class="past-plan"><div><h3><a href="#${plan.id}">${esc(plan.config.name)}</a></h3>
          <p>${esc(info)}</p></div>${this.archiveBadge(plan.archived,day)}${link(plan.id,this.copy.details)}</article>`;
      }).join("");
  }
  row(s){
    const t=this.copy,id=s.id,p=s.progress || {};
    const name=esc(s.config.name);
    const playlist=this.host.payload(s).playlist_label;
    const device=this.deviceName(s);
    const count=p.track_count || p.finished_round_tracks || 0;
    const track=count?t.track+" "+(p.completed?count:Math.min(count,(p.track_index||0)+1))+" / "+count:t.fresh;
    const remaining=Math.ceil(s.session?.remaining_seconds || 0);
    const label=s.playback_state==="Playing"?t.stop:s.playback_state==="Paused"?t.resume:t.now;
    const fraction=count?Math.min(1,((p.round_index||0)+((p.track_index || 0)+(p.repeat_index||0)/s.config.track_repeats)/count)/s.config.group_rounds):0;
    const done=p.completed?100:Math.floor(100*fraction);
    const busy=!!this.pending || !this.host.online;
    const play=s.playback_state==="Playing"?"pause":"play";
    const title = `<h3><a href="#${id}">${name}</a></h3>`;
    const heading = `<header>${coverMarkup(s.config, s.fallback_cover)}<div>${title}${this.banner(s)}</div></header>`;
    return `<article class="plan-tile">${heading}
      <p>${esc([playlist,device].filter(Boolean).join(" · "))}</p>
      <progress max="100" value="${done}" aria-label="${track}"></progress><p>${track}${remaining?" · "+t.remaining+" "+Math.floor(remaining/60)+":"+String(remaining%60).padStart(2,"0"):""}</p>
      <div class="plan-actions">${button(play,id,label,busy || !s.actions?.includes(play))}
      ${link(id,t.details)}</div></article>`;
  }
  render(){
    const h=this.host,t=this.copy;
    this.appearance();
    document.querySelector("#plans-link span").textContent=t.home;
    document.querySelector("#past-link span").textContent=t.archive;
    const state=this.creating?this.draft():h.plans.get(h.planId);
    const detail=this.view==="detail" || this.creating;
    document.querySelector("#plan-panel").hidden=!detail || !state;
    this.panel.hidden=this.view==="stats";
    const past=this.view==="past" || !!state?.archived || !!this.source;
    for(const [id,active] of [["plans-link",!past && this.view!=="stats"],["past-link",past]]){
      const a=document.getElementById(id); if(active)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");
    }
    const schedule = this.view === "detail" && state && !state.archived ? this.banner(state) : "";
    if (schedule !== this.scheduleHTML) {
      document.querySelector("#detail-schedule").innerHTML = schedule;
      this.scheduleHTML = schedule;
    }
    let html="";
    if(detail){
      html=this.source ? link(this.source,"← "+t.details) : link(past?"past":"plans","← "+(past?t.archive:t.home));
      if(state?.archived)html+=`<div class="archive-summary">${this.archiveBadge(state.archived,this.archiveDay(state.archived.at))}${link("clone-"+state.id,t.clone)}</div>`;
      else if(!state && h.online)html+=`<p>${t.missing}</p>`;
    }else if(this.view!=="stats"){
      const entries=[...h.plans.values()].filter(s=>!!s.archived===past);
      if (!past) entries.sort((a,b)=>Number(b.config.enabled)-Number(a.config.enabled));
      html=`<div class="directory-heading"><h2>${past?t.archive:t.home}</h2>${!past&&entries.length?link("new",t.create):""}</div>`;
      if(h.online && !entries.length)html+=`<article class="plan-tile"><h3>${past?t.emptyArchive:t.empty}</h3>${past?"":link("new",t.create)}</article>`;
      html += past ? this.archiveList(entries) : this.upcoming(entries) + (entries.length ? `<h3 class="collection-title">${t.collection}</h3>` : "") + `<div class="home-grid">${entries.map(s=>this.row(s)).join("")}</div>`;
    }
    if(this.html!==html){
      const focus=document.activeElement;
      const linkScope = focus.closest(".next-session") ? ".next-session" : focus.closest("h3") ? "h3 a" : ".button";
      const selector=this.panel.contains(focus) && (focus.dataset.planAction?`[data-plan-action="${focus.dataset.planAction}"][data-id="${focus.dataset.id}"]`:focus.hash?`${linkScope}[href="${focus.hash}"]`:null);
      this.panel.innerHTML=html;this.html=html;
      if(selector)this.panel.querySelector(selector)?.focus({preventScroll:true});
    }
    return state;
  }
  async act(event){
    const b=event.target.closest("[data-plan-action]");
    if(!b || this.pending)return;
    const state=this.host.plans.get(b.dataset.id);
    if(!state || state.archived)return;
    const action=b.dataset.planAction;
    await this.change(state,action);
  }
  async change(state,action){
    if(this.pending || !state || state.archived)return;
    if(action==="cancel" && !window.confirm(this.copy.confirm))return;
    this.pending=true;this.error.textContent="";this.host.render();
    try{
      const result=await this.mutate(state,action);
      this.host.plans.set(state.id,result);
      if(action==="cancel")location.hash="past";
    }catch(error){this.error.textContent=error.message;}
    finally{this.pending=false;this.host.render();this.host.poll();}
  }
}
