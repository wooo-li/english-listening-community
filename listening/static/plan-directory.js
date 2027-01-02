import {coverMarkup} from "./plan-covers.js";

// Navigation around the shared Plan card. Playback and editing still use the card's service adapter.
const text = {
  en: {home:"My plans", upcoming:"Next scheduled listening", collection:"Current plans", today:"Today", min:"min", archive:"Past plans", history:"Listening history", create:"Create plan", empty:"No current plans", emptyArchive:"No past plans",
    details:"Details", clone:"Create from this plan", active:"Schedule enabled", paused:"Plan paused", manual:"On demand only",
    pausePlan:"Pause plan", resumePlan:"Resume plan", change:"Change resume date", save:"Save changes", dismiss:"Cancel",
    dated:"Resume on a date", indefinite:"Until I resume it", waiting:"Until manually resumed", resumes:"Resumes ",
    help:"Scheduled listening will pause. Your weekly schedule and progress are saved. You can still play on demand.",
    current:"Audio already playing will continue.", pausedHelp:"You can listen now without resuming the plan.",
    resumeHelp:"Your weekly schedule will resume. Missed sessions won’t play now.",
    noDays:"No listening days selected. You can still listen on demand.",
    dateLabel:"Resume date", starts:"Your schedule resumes at midnight on ", zone:"Plan time zone", badDate:"Choose tomorrow or a later date.",
    confirmPause:"Pause plan", confirmResume:"Resume plan",
    now:"Play now", resume:"Resume", stop:"Pause playback", playing:"Now playing", starting:"Starting playback…",
    completed:"Completed", cancelled:"Cancelled", completedOn:"Completed on", cancelledOn:"Cancelled on", cancel:"Cancel plan", confirm:"Cancel this plan and move it to Past plans? Its settings and progress will be retained.",
    replay:"Listen again", next:"Next", unscheduled:"No scheduled days", track:"Track", remaining:"Session remaining", missing:"Plan not found", fresh:"Not started"},
  "zh-Hans": {home:"我的计划", upcoming:"下次定时熏听", collection:"当前计划", today:"今天", min:"分钟", archive:"历史计划", history:"熏听历史", create:"创建计划", empty:"当前没有计划", emptyArchive:"暂无历史计划",
    details:"详细信息", clone:"用此计划再建一个", active:"定时已启用", paused:"计划已暂停", manual:"仅手动播放",
    pausePlan:"暂停计划", resumePlan:"恢复计划", change:"更改恢复时间", save:"保存更改", dismiss:"取消",
    dated:"指定日期自动恢复", indefinite:"直到我手动恢复", waiting:"等待手动恢复", resumes:"自动恢复",
    help:"暂停期间不再定时播放，保留每周安排和学习进度，仍可手动播放。",
    current:"当前播放会继续。", pausedHelp:"暂停期间仍可手动播放，不会恢复定时熏听。",
    resumeHelp:"恢复后按原来的每周安排定时播放，错过的时段不会补播。",
    noDays:"尚未选择熏听日，恢复后仅可手动播放。",
    dateLabel:"恢复日期", starts:"零点起按原安排定时播放。", zone:"计划时区", badDate:"请选择明天或之后的日期。",
    confirmPause:"确认暂停", confirmResume:"确认恢复",
    now:"立即播放", resume:"继续播放", stop:"暂停播放", playing:"正在播放", starting:"正在启动播放…",
    completed:"已完成", cancelled:"已取消", completedOn:"完成于", cancelledOn:"取消于", cancel:"取消计划", confirm:"取消这个计划并移入历史计划？将保留原有设置和学习进度。",
    replay:"再听一遍", next:"下次", unscheduled:"没有启用的日期", track:"音频", remaining:"本次剩余", missing:"找不到此计划", fresh:"尚未开始"}
};
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const link = (hash, label) => `<a class="button" href="#${hash}">${esc(label)}</a>`;
const button = (action, id, label, disabled, waiting) => `<button data-plan-action="${action}" data-id="${id}" ${disabled?"disabled":""} ${waiting?'aria-busy="true"':""}>${label}</button>`;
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
    this.controls = document.querySelector("#plan-controls");
    this.dialog = document.querySelector("#plan-pause-dialog");
    this.openPause = event => {
      const button = event.target.closest("[data-plan-control]");
      if (button) this.pauseDialog(button.dataset.planControl === "resume");
    };
    this.controls.addEventListener("click",this.openPause);
    this.strip = document.querySelector("#detail-schedule");
    this.strip.addEventListener("click",this.openPause);
  }
  close(){
    this.panel.removeEventListener("click", this.click);
    this.controls.removeEventListener("click",this.openPause);
    this.strip.removeEventListener("click",this.openPause);
    this.dialog.close();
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
  deviceName(s, payload=this.host.payload(s), id=s.config.player_id){
    const device = payload.player_options.find(d => d.player_id === id);
    return device?.name || id || "";
  }
  upcoming(entries, compact=false){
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
    if(compact)return `<a class="next-compact" href="#${next.id}"><span>${copy.upcoming}</span>
      <strong><time datetime="${esc(next.next_run)}">${esc(dayLabel)} ${time}</time> · ${esc(next.config.name)}</strong></a>`;
    const minutes = next.config.days?.[day]?.minutes;
    const info = [this.deviceName(next), minutes ? minutes + " " + copy.min : ""].filter(Boolean).join(" · ");
    return `<a class="next-session" href="#${next.id}"><span class="next-copy"><small>${copy.upcoming}</small>
      <time datetime="${esc(next.next_run)}">${esc(dayLabel)} ${time}</time><strong>${esc(next.config.name)}</strong>
      <span>${esc(info)}</span></span><span class="clock-art" aria-hidden="true"><img src="${this.mark}" alt=""></span></a>`;
  }
  get copy(){return text[this.language()] || text.en;}
  route(){
    this.dialog.close();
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
    if (!src) {
      // A fresh plan is active but on demand until a day is explicitly selected.
      config.enabled = true;
      for (const day of Object.values(config.days)) day.enabled = false;
    }
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    this.newId = "plan_"+Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");
    this.template = {id:"plan_new",fallback_cover: bytes.at(-1) % 32 + 1,config,draft:config,revision:0,progress:{},actions:[],playback_state:"Ready"};
    return this.template;
  }
  pauseDate(value){
    return new Intl.DateTimeFormat(this.language(),{timeZone:"UTC",month:"short",day:"numeric",year:"numeric"})
      .format(new Date(value+"T00:00:00Z"));
  }
  pauseDialog(resume){
    const s = this.host.plans.get(this.host.planId);
    if (!s || s.archived || this.pending || !this.host.online || this.host.card._editing) return;
    const t=this.copy, dialog=this.dialog, change=!s.config.enabled;
    const dayPlus = n => {
      const day = new Date(this.archiveDay(new Date().toISOString())+"T00:00:00Z");
      day.setUTCDate(day.getUTCDate()+n);
      return day.toISOString().slice(0,10);
    };
    const manual=change && !s.resume_on;
    const title=resume?t.resumePlan:change?t.change:t.pausePlan;
    const info=resume?(Object.values(s.config.days).some(d=>d.enabled)?t.resumeHelp:t.noDays)
      :t.help+(s.playback_state==="Playing"?" "+t.current:"");
    dialog.innerHTML=`<h2 id="plan-pause-title">${title}</h2><strong>${esc(s.config.name)}</strong>
      <p>${info}</p>
      ${resume?"":`<div class="pause-choice"><label><input type="radio" name="until" value="date" ${manual?"":"checked"}>${t.dated}</label>
        <div data-date-row><input type="date" aria-label="${t.dateLabel}" min="${dayPlus(1)}" max="9999-12-31" value="${esc(s.resume_on||dayPlus(7))}">
        <small aria-live="polite"></small><small>${t.zone} · ${esc(this.host.context.timezone)}</small></div></div>
        <div class="pause-choice"><label><input type="radio" name="until" value="manual" ${manual?"checked":""}>${t.indefinite}</label></div>`}
      <div role="alert"></div><footer><button data-dismiss>${t.dismiss}</button>
      <button class="primary" data-confirm>${resume?t.confirmResume:change?t.save:t.confirmPause}</button></footer>`;
    const field=dialog.querySelector("[type=date]"), error=dialog.querySelector("[role=alert]");
    const dated=()=>!resume && dialog.querySelector("[value=date]").checked;
    const refresh=()=>{
      if(resume)return;
      const needed=dated();
      dialog.querySelector("[data-date-row]").hidden=!needed;
      const valid=!needed || (field.validity.valid && field.value>=dayPlus(1));
      field.setAttribute("aria-invalid",String(!valid));
      error.textContent=valid?"":t.badDate;
      const date=valid && needed?this.pauseDate(field.value):"";
      dialog.querySelector("small").textContent=date?(t===text.en?t.starts+date:date+t.starts):"";
    };
    dialog.oninput=refresh;
    refresh();
    dialog.querySelector("[data-dismiss]").onclick=()=>dialog.close();
    dialog.querySelector("[data-confirm]").onclick=async()=>{
      refresh();
      if(dated() && field.getAttribute("aria-invalid")==="true"){field.focus();return;}
      const options={enabled:resume,resume_on:dated()?field.value:null};
      dialog.close();
      await this.change(s,"schedule",options);
    };
    dialog.showModal();
  }
  banner(s,badge=""){
    const t=this.copy, on=s.config.enabled;
    const next=s.next_run && new Intl.DateTimeFormat(this.language(),{weekday:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23",timeZone:this.host.context.timezone}).format(new Date(s.next_run));
    const scheduled=Object.values(s.config.days).some(d=>d.enabled);
    const date=s.resume_on?this.pauseDate(s.resume_on):"";
    const note=on?(next?t.next+" · "+next:""):date?(t===text.en?t.resumes+date:date+" "+t.resumes):t.waiting;
    const schedule=badge && on ? "" : `<strong>${!on?t.paused:scheduled?t.active:t.manual}</strong>`;
    return `<div class="schedule-strip ${!on?"paused":scheduled?"scheduled":"manual"}">${badge}${schedule}<span>${esc(note)}</span></div>`;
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
  playback(s){
    const payload=this.host.payload(s), t=this.copy;
    const feedback=this.host.card.playbackFeedback(payload,this.language());
    const phase=this.host.card.audioPhase(s,this.language());
    const playing=s.playback_state==="Playing";
    const action=feedback?.action || (playing?"pause":"play");
    const label=feedback?.label || (playing?t.stop:s.playback_state==="Paused"?t.resume:t.now);
    const busy=!!this.pending || !this.host.online;
    const controls=button(action,s.id,label,busy || feedback?.waiting || !s.actions?.includes(action),feedback?.waiting)
      + (feedback?.warning && action==="play"?button("pause",s.id,t.stop,busy || !s.actions?.includes("pause")):"");
    return {payload,feedback,phase,controls};
  }
  remaining(s){
    return s.session?.remaining_seconds>0 ? `${this.copy.remaining} <span data-remaining="${s.id}"></span>` : "";
  }
  spotlight(s){
    const playback=this.playback(s), {payload,feedback,phase}=playback;
    const starting=s.playback_confirmed===false || s.audio_phase==="preparing";
    const status=feedback?.status || (s.audio_phase==="preparing"?phase:starting?this.copy.starting:this.copy.playing);
    const wave=feedback || starting?"":'<i class="sound-wave" aria-hidden="true"><i></i><i></i><i></i><i></i></i>';
    const badge=`<span class="playing-badge">${wave}${esc(status)}</span>`;
    const device=this.deviceName(s,payload,payload.player.player_id);
    const meta=[esc(device),this.remaining(s),phase!==status && esc(phase)].filter(Boolean).join(" · ");
    const track=s.progress?.track_name || payload.playlist_label;
    const title=esc(s.config.name);
    const panel=`<div class="playing-main">
      <a class="playing-link" href="#${s.id}" aria-label="${title} · ${this.copy.details}" aria-describedby="playing-description">
        ${coverMarkup(s.config,s.fallback_cover)}
        <div>${badge}<h3>${title}<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 4l6 6-6 6"/></svg></h3>
        <div id="playing-description">${esc(track)}<div class="playing-meta">${meta}</div></div></div>
      </a>
      <div class="plan-actions">${playback.controls}</div>
      ${feedback?.warning?`<div class="playing-warning">${esc(feedback.warning)}</div>`:""}
    </div>`;
    return {playback,badge,device,panel};
  }
  row(s,live){
    const t=this.copy,id=s.id,p=s.progress || {};
    const name=esc(s.config.name);
    const {payload,feedback,phase,controls}=live?.playback || this.playback(s);
    const playlist=payload.playlist_label, device=live?.device ?? this.deviceName(s,payload);
    const count=p.track_count || p.finished_round_tracks || 0;
    const track=count?t.track+" "+(p.completed?count:Math.min(count,(p.track_index||0)+1))+" / "+count:t.fresh;
    const remaining=this.remaining(s);
    const fraction=count?Math.min(1,((p.round_index||0)+((p.track_index || 0)+(p.repeat_index||0)/s.config.track_repeats)/count)/s.config.group_rounds):0;
    const done=p.completed?100:Math.floor(100*fraction);
    const title = `<h3><a href="#${id}">${name}</a></h3>`;
    const heading = `<header>${coverMarkup(s.config, s.fallback_cover)}<div>${title}${this.banner(s,live?.badge)}</div></header>`;
    return `<article class="plan-tile${live?" current-playback":s.config.enabled?"":" plan-paused"}">${heading}
      <p>${esc([playlist,device].filter(Boolean).join(" · "))}</p>
      <progress max="100" value="${done}" aria-label="${track}"></progress><p>${track}${remaining?" · "+remaining:""}</p>
      ${phase?`<p role="status">${esc(phase)}</p>`:""}
      ${feedback?.warning?`<p role="status">${esc(feedback.warning)}</p>`:""}
      <div class="plan-actions">${controls}${link(id,t.details)}</div></article>`;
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
    const current = this.view === "detail" && state && !state.archived;
    const disabled = this.pending || !h.online ? "disabled" : "";
    const actions = !current ? "" : state.config.enabled
      ? `<button data-plan-control="pause" ${disabled}>${t.pausePlan}</button>`
      : `<button class="primary" data-plan-control="resume" ${disabled}>${t.resumePlan}</button>`;
    if (this.actionsHTML!==actions) {
      this.controls.innerHTML=actions;
      this.actionsHTML=actions;
    }
    const schedule = current ? this.banner(state)+(state.config.enabled?"":`<button class="adjust-pause" data-plan-control="pause" ${disabled}>${t.change}</button><small>${t.pausedHelp}</small>`) : "";
    if (schedule !== this.scheduleHTML) {
      this.strip.innerHTML = schedule;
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
      if(past)html+=this.archiveList(entries);
      else{
        // Keep the pause control in place until the speaker confirms the change.
        const active=h.online && (entries.find(s=>s.playback_state==="Playing") ||
          entries.find(s=>s.playback_transition?.action==="pause"));
        const live=active && this.spotlight(active);
        html+=live ? `<section class="now-playing">${live.panel}${this.upcoming(entries,true)}</section>` : this.upcoming(entries);
        html+=(h.homeScreen?.hint() || "") + (entries.length ? `<h3 class="collection-title">${t.collection}</h3>` : "")
          + `<div class="home-grid">${entries.map(s=>this.row(s,s===active?live:null)).join("")}</div>`;
      }
    }
    if(this.html!==html){
      const focus=document.activeElement;
      const linkScope = focus.matches(".playing-link") ? ".playing-link"
        : focus.matches(".next-session,.next-compact") ? ":is(.next-session,.next-compact)"
        : focus.closest("h3") ? "h3 a" : ".button";
      const scope=focus.closest(".now-playing")?".now-playing":".home-grid";
      const selector=this.panel.contains(focus) && (focus.dataset.planAction?`${scope} [data-plan-action="${focus.dataset.planAction}"][data-id="${focus.dataset.id}"]`:focus.hash?`${linkScope}[href="${focus.hash}"]`:null);
      this.panel.innerHTML=html;this.html=html;
      if(selector)this.panel.querySelector(selector)?.focus({preventScroll:true});
    }
    // Countdown ticks must not replace a link or button under a finger or restart the waveform.
    for(const clock of this.panel.querySelectorAll("[data-remaining]")){
      const seconds=Math.ceil(h.plans.get(clock.dataset.remaining).session.remaining_seconds);
      const value=Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0");
      if(clock.textContent!==value)clock.textContent=value;
    }
    return state;
  }
  async act(event){
    const b=event.target.closest("[data-plan-action]");
    if(!b || b.disabled || this.pending)return;
    const state=this.host.plans.get(b.dataset.id);
    if(!state || state.archived)return;
    const action=b.dataset.planAction;
    await this.change(state,action);
  }
  async change(state,action,options){
    if(this.pending || !state || state.archived)return;
    if(action==="cancel" && !window.confirm(this.copy.confirm))return;
    this.pending={id:state.id,action};this.error.textContent="";this.host.render();
    try{
      const result=await this.mutate(state,action,options);
      this.host.plans.set(state.id,result);
      if(action==="cancel")location.hash="past";
    }catch(error){this.error.textContent=error.message;}
    finally{this.pending=false;this.host.render();this.host.poll();}
  }
}
