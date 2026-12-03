// Navigation around the shared Plan card. Playback and editing still use the card's service adapter.
const text = {
  en: {home:"My plans", archive:"Past plans", create:"Create plan", empty:"No current plans", emptyArchive:"No past plans",
    details:"Details", clone:"Create from this plan", active:"Schedule enabled", paused:"Schedule paused", manual:"Play on demand",
    now:"Play now", resume:"Resume", stop:"Pause playback",
    completed:"Completed", cancelled:"Cancelled", cancel:"Cancel plan", confirm:"Cancel this plan and move it to Past plans? Its settings and progress will be retained.",
    replay:"Listen again", next:"Next", unscheduled:"No scheduled days", track:"Track", remaining:"Session remaining", missing:"Plan not found", fresh:"Not started"},
  "zh-Hans": {home:"我的计划", archive:"历史计划", create:"创建计划", empty:"当前没有计划", emptyArchive:"暂无历史计划",
    details:"详细信息", clone:"用此计划再建一个", active:"定时已启用", paused:"定时已暂停", manual:"仍可点播",
    now:"立即播放", resume:"继续播放", stop:"暂停播放",
    completed:"已完成", cancelled:"已取消", cancel:"取消计划", confirm:"取消这个计划并移入历史计划？将保留原有设置和学习进度。",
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
    this.click = event => this.act(event);
    this.panel.addEventListener("click", this.click);
  }
  close(){this.panel.removeEventListener("click",this.click);}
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
    this.template = {id:"plan_new",config,draft:config,revision:0,progress:{},actions:[],playback_state:"Ready"};
    return this.template;
  }
  banner(s){
    const t=this.copy, on=s.config.enabled;
    const next=s.next_run && new Intl.DateTimeFormat(this.language(),{weekday:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23",timeZone:this.host.context.timezone}).format(new Date(s.next_run));
    return `<div class="schedule-strip ${on?"scheduled":"paused"}"><strong>${on?t.active:t.paused}</strong><span>${on?(next?t.next+" · "+next:t.unscheduled):t.manual}</span></div>`;
  }
  row(s){
    const t=this.copy,id=s.id,p=s.progress || {},archive=s.archived;
    const name=esc(s.config.name);
    const playlist=archive?.playlist || this.host.payload(s).playlist_label;
    const device=this.host.players.find(x=>x.player_id===s.config.player_id);
    const count=p.track_count || p.finished_round_tracks || 0;
    const track=count?t.track+" "+(p.completed?count:Math.min(count,(p.track_index||0)+1))+" / "+count:t.fresh;
    const remaining=Math.ceil(s.session?.remaining_seconds || 0);
    const label=s.playback_state==="Playing"?t.stop:s.playback_state==="Paused"?t.resume:t.now;
    const fraction=count?Math.min(1,((p.round_index||0)+(p.track_index+(p.repeat_index||0)/s.config.track_repeats)/count)/s.config.group_rounds):0;
    const done=p.completed?100:Math.floor(100*fraction);
    const busy=!!this.pending || !this.host.online;
    const play=s.playback_state==="Playing"?"pause":"play";
    return `<article class="plan-tile"><h3><a href="#${id}">${name}</a></h3>
      ${archive?`<p>${t[archive.reason]} · ${esc(archive.at.slice(0,10))}</p>`:this.banner(s)}
      <p>${esc([playlist,device?.name || s.config.player_id].filter(Boolean).join(" · "))}</p>
      <progress max="100" value="${done}" aria-label="${track}"></progress><p>${track}${!archive && remaining?" · "+t.remaining+" "+Math.floor(remaining/60)+":"+String(remaining%60).padStart(2,"0"):""}</p>
      <div class="plan-actions">${archive?link("clone-"+id,t.clone):button(play,id,label,busy || !s.actions?.includes(play))}
      ${link(id,t.details)}</div></article>`;
  }
  render(){
    const h=this.host,t=this.copy;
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
    let html="";
    if(detail){
      html=link(past?"past":"plans","← "+(past?t.archive:t.home));
      if(state?.archived)html+=`<div class="plan-actions"><strong>${t[state.archived.reason]}</strong>${link("clone-"+state.id,t.clone)}</div>`;
      else if(state && !this.creating)html+=this.banner(state);
      else if(!state && h.online)html+=`<p>${t.missing}</p>`;
    }else if(this.view!=="stats"){
      const entries=[...h.plans.values()].filter(s=>!!s.archived===past);
      entries.sort((a,b)=>past?b.archived.at.localeCompare(a.archived.at):Number(b.config.enabled)-Number(a.config.enabled));
      html=`<div class="directory-heading"><h2>${past?t.archive:t.home}</h2>${!past&&entries.length?link("new",t.create):""}</div>`;
      if(h.online && !entries.length)html+=`<article class="plan-tile"><h3>${past?t.emptyArchive:t.empty}</h3>${past?"":link("new",t.create)}</article>`;
      html+=entries.map(s=>this.row(s)).join("");
    }
    if(this.html!==html){
      const focus=document.activeElement;
      const selector=this.panel.contains(focus) && (focus.dataset.planAction?`[data-plan-action="${focus.dataset.planAction}"][data-id="${focus.dataset.id}"]`:focus.hash?`[href="${focus.hash}"]`:null);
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
