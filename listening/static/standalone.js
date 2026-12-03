/* Standalone host for the shared family plan card. All traffic goes to the
 * listening service's same-origin HTTP APIs; no HA or MQTT server is contacted.
 * The small in-memory card adapter preserves the existing UI and confirmations.
 */
import "/static/plan-card.js";
import {PlanDirectory} from "/static/plan-directory.js";
import {ListeningHistory} from "/static/listening-history.js";
import {ReceiverControls} from "/static/receiver-controls.js";
import {getLocale, setLocalePreference, subscribeLocale} from "/static/locale.js";

let LANGUAGE = getLocale().language;
const COPY = {
  en: {forgotPassword:"Forgot password?",resetTitle:"Reset password",resetCode:"Reset code",newPassword:"New password",
    resetHint:"Ask your server administrator for a reset code. It is valid for 15 minutes.",backSignIn:"Back to sign in",
    resetSuccess:"Password updated. Sign in with your new password.",language:"Language",automatic:"Automatic",selectedUnavailable:"Selected playlist unavailable",choosePlaylist:"Choose a playlist",untitledPlaylist:"Untitled playlist",brand:"English Listening",connecting:"Connecting…",signOut:"Sign out",username:"Username",password:"Password",
    confirmPassword:"Confirm password",passwordHelp:"Use at least 8 characters.",setupCode:"Setup code",
    findCode:"Where do I find the setup code?",setupMac:"On a Mac installed with the wizard, reopen the installer and use the account page it opens. It supplies the code for you.",
    setupCompose:"Installing on a NAS or Linux with Docker Compose? Run this command privately on the server in the project directory, then enter its output in Setup code.",
    setupFamily:"Joining as a family member? Ask the installer to create the household account first. Then reopen this page and sign in with the household username and password.",
    copyCommand:"Copy command",copied:"Command copied.",selectCommand:"Command selected. Use your device’s Copy action.",library:"Library",history:"History",welcome:"Welcome back",
    loginHelp:"Sign in to your household listening account.",setupTitle:"Set up English Listening",
    setupDescription:"Create the account your household will use to manage listening.",signIn:"Sign in",create:"Create account",
    submitting:"Please wait…",passwordMismatch:"The passwords do not match.",sessionExpired:"Your session expired. Sign in again.",
    requestFailed:"The request could not be completed. Please try again.",offline:"Connection interrupted. Retrying…",
    libraryUnavailable:"Playlists could not be refreshed. Saved choices are retained.",alreadySetup:"Setup is already complete. Sign in to continue.",
    notConnected:"Could not connect to the listening service. Check the connection and try again.",requestRejected:"The listening service could not complete this request.",
    authUnavailable:"Could not connect. Reload the page to try again.",logoutFailed:"Could not sign out. Please try again.",plansLabel:"Listening plans",
    setupUnavailable:"Initial setup is unavailable. Open the server installer to obtain a setup code, then reload this page.",
    exportDiagnostics:"Export diagnostics",exportingDiagnostics:"Preparing diagnostics…",diagnosticsExported:"Diagnostics ready.",diagnosticsFailed:"Could not export diagnostics. Please try again."},
  "zh-Hans": {forgotPassword:"忘记密码？",resetTitle:"重置密码",resetCode:"重置码",newPassword:"新密码",
    resetHint:"请向服务器管理员索取重置码，有效期为 15 分钟。",backSignIn:"返回登录",
    resetSuccess:"密码已更新。请用新密码登录。",language:"语言",automatic:"跟随浏览器",selectedUnavailable:"所选播放列表不可用",choosePlaylist:"请选择播放列表",untitledPlaylist:"未命名播放列表",brand:"英语熏听",connecting:"正在连接…",signOut:"退出登录",username:"用户名",password:"密码",
    confirmPassword:"确认密码",passwordHelp:"请至少使用 8 个字符。",setupCode:"设置码",
    findCode:"在哪里找到设置码？",setupMac:"用 Mac 向导安装？重新打开安装器，在它打开的账号设置页创建账号。向导会自动传入设置码。",
    setupCompose:"在 NAS 或 Linux 上用 Docker Compose 安装？请在服务器的 Compose 项目目录中私下运行下面的命令，把输出填入「设置码」。",
    setupFamily:"只是来听的家人？请安装者先创建家庭账号，再重新打开本页，用家庭用户名和密码登录。",
    copyCommand:"复制命令",copied:"命令已复制。",selectCommand:"命令已选中，请使用设备的复制功能。",library:"音频库",history:"历史记录",welcome:"欢迎回来",
    loginHelp:"登录家庭熏听账号。",setupTitle:"设置英语熏听",setupDescription:"创建用于管理家庭熏听的账号。",signIn:"登录",create:"创建账号",
    submitting:"请稍候…",passwordMismatch:"两次输入的密码不一致。",sessionExpired:"登录已过期，请重新登录。",
    requestFailed:"暂时无法完成请求，请重试。",offline:"连接已中断，正在重连…",libraryUnavailable:"暂时无法刷新播放列表，已保留当前选择。",
    alreadySetup:"设置已完成，请登录后继续。",notConnected:"无法连接熏听服务，请检查连接后重试。",requestRejected:"熏听服务未能完成请求。",
    authUnavailable:"无法连接，请刷新页面后重试。",logoutFailed:"退出失败，请重试。",plansLabel:"熏听计划",
    setupUnavailable:"暂时无法进行首次设置，请通过服务器安装程序获取设置码后刷新本页。",
    exportDiagnostics:"导出诊断",exportingDiagnostics:"正在准备诊断文件…",diagnosticsExported:"诊断文件已生成。",diagnosticsFailed:"暂时无法导出诊断，请重试。"},
};
const AUTH_ZH = {
  "The username or password is incorrect.":"用户名或密码不正确。",
  "The setup code could not be verified.":"无法验证设置码，请检查后重试。",
  "Too many attempts. Please try again shortly.":"尝试次数过多，请稍后重试。",
  "Initial setup is unavailable. Open the server installer to obtain a setup code.":"暂时无法进行首次设置，请通过服务器安装程序获取设置码。",
  "Complete initial setup before signing in.":"请先完成首次设置后再登录。",
  "This server is already configured. Sign in instead.":"服务器已完成设置，请直接登录。",
  "Use a username of 1–64 characters and a password of 8–128 characters.":"用户名需要 1–64 个字符，密码需要 8–128 个字符。",
  "Send a JSON username and password.":"请提供用户名和密码。",
  "Send a username and password.":"请提供用户名和密码。",
  "Enter valid text for the username and password.":"请使用有效的文本输入用户名和密码。",
  "The request could not be verified. Reload the page and try again.":"无法验证请求，请刷新页面后重试。",
  "The request took too long. Please try again.":"请求超时，请重试。",
};
const t = key => COPY[LANGUAGE][key] || COPY.en[key] || key;
const $ = id => document.getElementById(id);
const requestId = () => globalThis.crypto?.randomUUID?.() || `web-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
// The shared card uses these two presentation elements. Their standalone forms
// are local and deliberately contain no external icon/font/network dependency.
if (!customElements.get("ha-card")) customElements.define("ha-card",class extends HTMLElement {
  connectedCallback(){this.style.display="block";}
});
if (!customElements.get("ha-icon")) customElements.define("ha-icon",class extends HTMLElement {
  static get observedAttributes(){return ["icon"];}
  constructor(){super();this.attachShadow({mode:"open"});}
  connectedCallback(){this.draw();}
  attributeChangedCallback(){this.draw();}
  draw(){
    const paths={
      "mdi:clock-outline":'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
      "mdi:calendar-check-outline":'<rect x="4" y="5" width="16" height="16" rx="1.5"/><path d="M8 2v6m8-6v6M4 10h16m-12 5 3 3 5-6"/>',
      "mdi:calendar-remove-outline":'<rect x="4" y="5" width="16" height="16" rx="1.5"/><path d="M8 2v6m8-6v6M4 10h16M9 14l6 6m0-6-6 6"/>',
      "mdi:pencil-outline":'<path d="m4 16-1 5 5-1L20 8l-4-4L4 16Zm10-10 4 4"/>',
      "mdi:refresh":'<path d="M20 7v5h-5M4 17v-5h5m-4-4a8 8 0 0 1 13-3l2 3M4 16l2 3a8 8 0 0 0 13-3"/>',
      "mdi:folder-open-outline":'<path d="M3 7V4h6l2 3h10v3M3 7h18l-3 13H2L3 7Z"/>',
      "mdi:speaker":'<rect x="5" y="2" width="14" height="20" rx="2"/><circle cx="12" cy="15" r="4"/><circle cx="12" cy="6" r="1"/>',
    };
    this.shadowRoot.innerHTML='<style>:host{display:inline-flex;align-items:center;justify-content:center;vertical-align:middle;width:var(--mdc-icon-size,20px);height:var(--mdc-icon-size,20px)}svg{width:100%;height:100%}</style><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(paths[this.getAttribute("icon")] || "")+'</svg>';
  }
});

const copyDescriptor = key => ({fallback:COPY.en[key] || key,translations:{"zh-Hans":COPY["zh-Hans"][key] || COPY.en[key] || key}});
const descriptorText = value => value?.translations?.[LANGUAGE] || value?.fallback || "";
const errorText = error => descriptorText(error?.descriptor) || (LANGUAGE === "zh-Hans" ? AUTH_ZH[error?.message] : "") || error?.message || t("requestFailed");
class APIError extends Error {
  constructor(message,status=0,descriptor=null){super(message);this.status=status;this.descriptor=descriptor;}
}
async function api(path,options={}){
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),65000);
  const abort=()=>controller.abort();
  options.signal?.addEventListener("abort",abort,{once:true});
  if(options.signal?.aborted)controller.abort();
  try{
    const headers={Accept:"application/json",...(options.headers || {})};
    if(options.method && !["GET","HEAD"].includes(options.method.toUpperCase())){
      headers["X-Requested-With"]="EnglishListening";
      headers["X-Request-ID"] ||= requestId();
    }
    const response=await fetch(path,{...options,headers,credentials:"same-origin",redirect:"error",signal:controller.signal});
    let body;try{body=await response.json();}catch(_){throw new APIError(COPY.en.requestFailed,response.status,copyDescriptor("requestFailed"));}
    if(!response.ok){
      throw new APIError(body.error || COPY.en.requestFailed,response.status,body.error_message || null);
    }
    return body;
  }catch(error){
    if(error instanceof APIError)throw error;
    if(options.signal?.aborted)throw error;
    throw new APIError(COPY.en.notConnected,0,copyDescriptor("notConnected"));
  }finally{clearTimeout(timer);options.signal?.removeEventListener("abort",abort);}
}
const jsonPost=(path,body,headers={})=>api(path,{method:"POST",headers:{"Content-Type":"application/json",...headers},body:JSON.stringify(body)});
// The installer sends a short-lived grant in the fragment (never in an HTTP request URL).
// Keep it in this tab only; refreshing the account form must not require a setup code.
const grantKey="el.installerGrant";
let installerGrant="";
if(location.hash.startsWith("#setup=")){
  installerGrant=location.hash.slice(7);
  history.replaceState(history.state,"",location.pathname+location.search);
  try{sessionStorage.setItem(grantKey,installerGrant);}catch{}
}else{
  try{installerGrant=sessionStorage.getItem(grantKey)||"";}catch{}
}
function clearGrant(){
  installerGrant="";
  try{sessionStorage.removeItem(grantKey);}catch{}
}
if(installerGrant && !/^el1\.[0-9]{1,12}\.[a-zA-Z0-9_-]{22}\.[0-9a-f]{64}$/.test(installerGrant))clearGrant();
let configured=true,setupAvailable=true,authenticated=false,authBusy=false,workspace=null;
let authMessage=null,startupKey="connecting";
let resetMessage=null;
let diagnosticsBusy=false,diagnosticsMessage="";
function refreshAuthCopy(){
  $("forgot-password").hidden=!configured;
  $("forgot-password").disabled=authBusy;
  $("reset-submit").disabled=authBusy;
  $("back-signin").disabled=authBusy;
  $("reset-error").textContent=typeof resetMessage==="string"?t(resetMessage):resetMessage?errorText(resetMessage):"";
  $("auth-title").textContent=t(configured?"welcome":"setupTitle");
  $("auth-description").textContent=t(configured?"loginHelp":"setupDescription");
  $("auth-submit").textContent=t(authBusy?"submitting":configured?"signIn":"create");
  $("auth-submit").disabled=authBusy || (!configured && !setupAvailable);
  $("auth-error").textContent=typeof authMessage === "string" ? t(authMessage) : authMessage ? errorText(authMessage) : (!configured && !setupAvailable?t("setupUnavailable"):"");
}
function applyLocale(locale=getLocale()){
  LANGUAGE=locale.language;document.documentElement.lang=LANGUAGE;document.title=t("brand");
  for(const element of document.querySelectorAll("[data-i18n]"))element.textContent=t(element.dataset.i18n);
  $("language-select").value=locale.preference;$("language-select").setAttribute("aria-label",t("language"));
  document.querySelector(".navigation").setAttribute("aria-label",t("plansLabel"));
  $("startup").textContent=t(startupKey);refreshAuthCopy();
  $("diagnostics-status").textContent=diagnosticsMessage?t(diagnosticsMessage):"";
  $("export-diagnostics").disabled=diagnosticsBusy;
  if(workspace && !workspace.stopped)workspace.changeLocale();
}
function showAuth(status,message=null){
  $("reset-card").hidden=true;$("signin-card").hidden=false;$("reset-success").hidden=true;
  configured=status.configured !== false;setupAvailable=status.setup_available !== false;authenticated=false;authMessage=message;
  $("startup").hidden=true;$("workspace").hidden=true;$("account").hidden=true;$("auth-view").hidden=false;
  if(configured || (installerGrant && Number(installerGrant.split(".")[1])*1000<=Date.now()))clearGrant();
  $("confirm-field").hidden=configured;$("setup-field").hidden=configured || !!installerGrant;$("password-help").hidden=configured;
  $("auth-confirm").required=!configured;$("auth-setup-code").required=!configured && !installerGrant;
  $("auth-password").minLength=8;
  $("auth-password").autocomplete=configured?"current-password":"new-password";
  refreshAuthCopy();workspace?.stop();
}
$("copy-command").addEventListener("click", async () => {
  const command = $("setup-command");
  let copied = false;
  try {
    await navigator.clipboard.writeText(command.value);
    copied = true;
  } catch {
    command.focus();
    command.select();
    try { copied = document.execCommand("copy"); } catch {}
  }
  const key = copied ? "copied" : "selectCommand";
  $("copy-status").dataset.i18n = key;
  $("copy-status").textContent = t(key);
});
function expired(){showAuth({configured:true},"sessionExpired");}
$("language-select").addEventListener("change",event=>setLocalePreference(event.target.value));
subscribeLocale(applyLocale);applyLocale();
$("auth-form").addEventListener("submit",async event=>{
  event.preventDefault();if(authBusy)return;
  const password=$("auth-password").value;
  if(!configured && password!==$("auth-confirm").value){authMessage="passwordMismatch";refreshAuthCopy();return;}
  authBusy=true;authMessage=null;refreshAuthCopy();
  try{
    await jsonPost(configured?"/auth/login":"/auth/setup",{username:$("auth-username").value.trim(),password},configured?{}:{"X-Bootstrap-Token":installerGrant || $("auth-setup-code").value.trim()});
    clearGrant();
    // A full page load clears the shared card's in-memory drafts between accounts.
    window.location.reload();
  }catch(error){
    if(error.status===403 && installerGrant){clearGrant();showAuth({configured:false,setup_available:true},error);}
    else if(error.status===409){showAuth({configured:true},"alreadySetup");}
    else {authMessage=error;refreshAuthCopy();}
  }finally{
    $("auth-password").value="";$("auth-confirm").value="";$("auth-setup-code").value="";
    authBusy=false;refreshAuthCopy();
  }
});
function resetView(open) {
  $("reset-form").reset();
  $("reset-success").hidden=true;
  $("reset-card").hidden=!open;
  $("signin-card").hidden=open;
  $("auth-password").value="";
  authMessage=null;resetMessage=null;refreshAuthCopy();
  $(open?"reset-code":"auth-username").focus();
}
$("forgot-password").addEventListener("click",()=>resetView(true));
$("back-signin").addEventListener("click",()=>resetView(false));
$("reset-form").addEventListener("submit",async event=>{
  event.preventDefault();
  if(authBusy)return;
  const password=$("reset-password").value;
  if(password!==$("reset-confirm").value){resetMessage="passwordMismatch";refreshAuthCopy();return;}
  authBusy=true;resetMessage=null;refreshAuthCopy();
  try{
    await jsonPost("/auth/reset-password",{code:$("reset-code").value.trim(),password});
    resetView(false);$("reset-success").hidden=false;
  }catch(error){resetMessage=error;}
  finally{authBusy=false;refreshAuthCopy();}
});
$("logout").addEventListener("click",async()=>{
  $("logout").disabled=true;
  try{await jsonPost("/auth/logout",{});window.location.reload();}
  catch(error){workspace?.message("logoutFailed",true);$("logout").disabled=false;}
});

class StandaloneWorkspace {
  constructor(context){
    this.context=context;this.card=document.querySelector("english-listening-plan-card");
    this.planId=/^#plan_[123]$/.test(location.hash)?location.hash.slice(1):"plan_1";
    this.plans=new Map();this.playlists=[];this.players=[];this.playerStates=new Map();this.results=new Map();
    this.online=false;this.epoch=0;this.queued=0;this.tail=Promise.resolve();this.stopped=false;this.pollSequence=0;
    this.receiverControls=context.web_receiver_enabled===true
      ? new ReceiverControls({api,post:jsonPost,changed:()=>this.render(),expired}) : null;
    this.libraryURL=new URL(context.library_url || "/library",location.origin);
    if(this.libraryURL.origin!==location.origin)throw new APIError(COPY.en.requestFailed,0,copyDescriptor("requestFailed"));
    this.libraryURL.searchParams.set("language",LANGUAGE);$("library-link").href=this.libraryURL.href;
    this.card.setConfig(this.cardConfig());
    this.onFocus=()=>{if(!this.stopped){this.refreshCatalog().catch(()=>{});this.refreshReceivers();this.poll();}};
    this.historyView=new ListeningHistory($("history-panel"),api,expired,()=>LANGUAGE);
    if(context.plan_defaults){
      this.directory=new PlanDirectory(this,()=>LANGUAGE,async(state,action)=>{
        this.epoch++;this.readController?.abort();this.queued++;
        try{
          if(action==="cancel")return await jsonPost(`/api/plans/${state.id}/cancel`,{expected_revision:state.revision});
          return await jsonPost(`/api/plans/${state.id}/command`,{action});
        }catch(error){
          if(error.status===401)expired();
          if(action==="play" && this.recordOffline(state.id,error))location.hash=state.id;
          throw new Error(errorText(error));
        }finally{this.queued--;}
      });
      $("plan-tabs").hidden=true;
      $("plans-link").hidden=false;$("past-link").hidden=false;
    }
    this.onHash=()=>{
      if(this.directory)this.directory.route();
      const showing=location.hash==="#history";
      $("plan-panel").hidden=showing;
      if(showing){
        $("history-link").setAttribute("aria-current","page");
        this.historyView.open();this.render();
      }else{
        $("history-link").removeAttribute("aria-current");
        this.historyView.close();
        if(!this.directory)this.select(/^#plan_[123]$/.test(location.hash)?location.hash.slice(1):this.planId,false);
        this.render();
      }
    };
    this.onHash();
    window.addEventListener("focus",this.onFocus);window.addEventListener("hashchange",this.onHash);
  }
  cardConfig(){return {plan_id:this.planId || "plan_new",creating:this.directory?.creating,cancelCreation:()=>{location.hash=this.directory.source?"past":"plans";},cancelPlan:this.directory?()=>this.directory.change(this.plans.get(this.planId),"cancel"):null,state_entity:"sensor.standalone_"+this.planId,topic_prefix:"standalone",filter_playlists:true,estimate:(id, settings)=>jsonPost(`/api/plans/${id}/estimate`,settings),content_url:this.libraryURL.href,timezone:this.context.timezone || "UTC",...(this.receiverControls?{local_receiver:this.receiverControls}:{})};}
  message(key,error=false){this.connectionKey=key;$("connection-status").textContent=key?t(key):"";$("connection-strip").classList.toggle("error",error);}
  changeLocale(){
    this.historyView.render();
    this.libraryURL.searchParams.set("language",LANGUAGE);$("library-link").href=this.libraryURL.href;
    if(this.connectionKey)$("connection-status").textContent=t(this.connectionKey);
    this.card.setConfig(this.cardConfig());this.render();
  }
  async start(){
    await this.refreshReceivers();
    await this.refreshCatalog();
    await this.refreshState();
    if(this.directory && !this.players.length){
      try{
        const catalog=await api("/api/players");
        this.players=catalog.players;this.render();
      }catch(error){if(error.status===401){expired();return;}}
    }
    if (new URLSearchParams(location.search).get("edit") === "1") {
      this.card._beginEdit();
      const url = new URL(location.href); url.searchParams.delete("edit");
      history.replaceState(null, "", url);
    }
    if(!this.stopped)this.poll();
  }
  stop(){this.directory?.close();this.historyView.close();this.stopped=true;this.receiverControls?.stop();this.pollSequence++;clearTimeout(this.timer);this.readController?.abort();window.removeEventListener("focus",this.onFocus);window.removeEventListener("hashchange",this.onHash);}
  select(id,updateURL=true){
    if(updateURL && location.hash==="#history"){location.hash=id;return;}
    if(id===this.planId)return;
    this.planId=id;this.card.setConfig(this.cardConfig());
    if(updateURL)history.replaceState(null,"","#"+id);
    this.render();this.poll();
  }
  async refreshReceivers(){
    if(!this.receiverControls || this.stopped)return;
    try{await this.receiverControls.refresh();}catch(error){if(error.status===401)expired();}
  }
  async refreshCatalog(){
    if(this.catalogRequest)return this.catalogRequest;
    this.catalogRequest=api("/api/playlists").then(items=>{if(!Array.isArray(items))throw new APIError(COPY.en.requestFailed,0,copyDescriptor("requestFailed"));this.playlists=items;this.render();}).catch(error=>{
      if(error.status===401){expired();return;}
      this.message("libraryUnavailable",true);
    }).finally(()=>{this.catalogRequest=null;});
    return this.catalogRequest;
  }
  async refreshState(){
    if(this.stopped || this.queued)return;
    if(this.readRequest)return this.readRequest;
    const epoch=this.epoch,planId=this.planId;const controller=new AbortController();this.readController=controller;
    this.readRequest=(async()=>{
      const plans=await api(this.directory?"/api/plans?scope=managed":"/api/plans",{signal:controller.signal});
      if(!Array.isArray(plans))throw new APIError(COPY.en.requestFailed,0,copyDescriptor("requestFailed"));
      let player=null;
      try{if(planId && plans.some(p=>p.id===planId && !p.archived))player=await api("/api/player?plan_id="+encodeURIComponent(planId),{signal:controller.signal});}
      catch(error){if(error.status===401)throw error;if(controller.signal.aborted)throw error;}
      if(this.stopped || epoch!==this.epoch)return;
      this.plans=new Map(plans.filter(p=>/^plan_(?:[123]|[0-9a-f]{32})$/.test(p.id)).map(p=>[p.id,p]));
      if(player)this.playerStates.set(planId,player);
      this.online=true;this.message("");this.render();
    })().catch(error=>{
      if(this.stopped || epoch!==this.epoch || controller.signal.aborted)return;
      if(error.status===401){expired();return;}
      this.online=false;this.message("offline",true);this.render();
    }).finally(()=>{this.readRequest=null;if(this.readController===controller)this.readController=null;});
    return this.readRequest;
  }
  poll(){
    clearTimeout(this.timer);
    if(this.stopped || !authenticated)return;
    const sequence=++this.pollSequence;
    this.refreshState().finally(()=>{if(!this.stopped && sequence===this.pollSequence)this.timer=setTimeout(()=>this.poll(),document.hidden?5000:1000);});
  }
  payload(state){
    const known=this.playerStates.get(state.id);
    const target=state.player?.player_id || state.session_config?.player_id || state.config?.player_id;
    const player=known?.player_id===target?known:state.player;
    const results=this.results.get(state.id) || [];
    const selected=this.playlists.find(item=>item.uri===state.config?.playlist_uri);
    return {...state,player:player || {player_id:target,available:false,volume_level:null,muted:false},
      playlist_label:state.archived?.playlist || selected?.name || t(state.config?.playlist_uri?"selectedUnavailable":"choosePlaylist"),
      playlist_options:this.playlists.filter(item=>item.uri).map(item=>({uri:item.uri,label:item.name || t("untitledPlaylist"),created_by_listening:item.created_by_listening===true})),
      player_options:this.players.map(device=>({...device,name:device.name_message?descriptorText(device.name_message):device.name,
        protocol:device.protocol_message?descriptorText(device.protocol_message):device.protocol})),last_result:results.at(-1) || {request_id:"",ok:true,error:""},recent_results:results,
      save_label:state.dirty?"Unsaved changes":"Saved"};
  }
  render(){
    if(this.stopped)return;
    let state;
    if(this.directory){
      state=this.directory.render();
    }else{
    const tabs=$("plan-tabs");
    for(const state of this.plans.values()){
      let button=tabs.querySelector(`[data-plan="${state.id}"]`);
      if(!button){
        button=document.createElement("button");button.type="button";button.className="tab";button.dataset.plan=state.id;button.id="tab-"+state.id;
        button.setAttribute("role","tab");button.setAttribute("aria-controls","plan-panel");button.addEventListener("click",()=>this.select(state.id));
        button.addEventListener("keydown",event=>{
          if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
          const buttons=[...tabs.querySelectorAll("[data-plan]")],index=buttons.indexOf(button);
          const target=event.key==="Home"?0:event.key==="End"?buttons.length-1:(index+(event.key==="ArrowRight"?1:-1)+buttons.length)%buttons.length;
          event.preventDefault();buttons[target].focus();this.select(buttons[target].dataset.plan);
        });tabs.append(button);
      }
      button.textContent=state.config?.name || state.id;button.setAttribute("aria-selected",String(state.id===this.planId && location.hash!=="#history"));button.tabIndex=state.id===this.planId?0:-1;
    }
    $("plan-panel").setAttribute("aria-labelledby","tab-"+this.planId);
    state=this.plans.get(this.planId);
    }
    if(!state)return;
    const payload=this.payload(state);
    this.card.hass={language:LANGUAGE,config:{time_zone:this.context.timezone || "UTC"},states:{["sensor.standalone_"+this.planId]:{state:this.online?state.playback_state:"unavailable",attributes:payload}},
      callService:(_domain,_service,data)=>{
        const match=/^standalone\/(plan_(?:[123]|new|[0-9a-f]{32}))\/action$/.exec(data.topic || "");
        if(!match) return Promise.resolve();
        let message;try{message=JSON.parse(data.payload);}catch(_){return Promise.resolve();}
        return this.enqueue(match[1],message);
      }};
    if(this.directory?.creating && !this.directory.editOpened && this.online){
      this.directory.editOpened=true;this.card._beginEdit(true);
    }
  }
  acknowledge(planId,message,ok,error=null){
    const history=this.results.get(planId) || [];
    const descriptor=error?.descriptor || (error?{fallback:error.message,translations:{[LANGUAGE]:error.message}}:null);
    history.push({request_id:message.request_id,ok,error:error?errorText(error):"",error_message:descriptor});
    this.results.set(planId,history.slice(-16));this.render();
  }
  recordOffline(planId,error){
    if(!["player.selected_unavailable","receiver.enable_audio","receiver.enable_before_listening",
      "receiver.start_disconnected","receiver.start_not_ready"].includes(error.descriptor?.code))return false;
    const state=this.plans.get(planId);
    const target=state?.player?.player_id || state?.config?.player_id;
    if(!target)return false;
    this.playerStates.set(planId,{...this.playerStates.get(planId),player_id:target,available:false});
    this.card.noteOfflineAttempt(planId,target);
    return true;
  }
  enqueue(planId,message){
    if(this.stopped || !authenticated)return Promise.resolve();
    this.epoch++;this.readController?.abort();this.queued++;
    const run=async()=>{
      try{
        if(this.stopped || !authenticated)return;
        if(message.action==="refresh_players"){
          const result=await api("/api/players",{headers:{"X-Request-ID":message.request_id || requestId()}});
          if(!Array.isArray(result.players))throw new APIError(COPY.en.requestFailed,0,copyDescriptor("requestFailed"));
          this.players=result.players;await this.refreshReceivers();
        }else if(planId==="plan_new" && message.action==="save" && this.directory?.creating){
          const id=this.directory.newId;
          const result=await jsonPost("/api/plans",{id,config:message.config,source_id:this.directory.source || null});
          this.plans.set(result.id,result);
          this.acknowledge(planId,message,true);
          if(this.directory.newId===id && this.directory.creating)location.replace("#"+result.id);
          return;
        }else{
          const {action,request_id,...body}=message;
          const result=await jsonPost(`/api/plans/${planId}/${action==="save"?"save":"command"}`,action==="save"?body:{action,...body},{"X-Request-ID":request_id || requestId()});
          if(result?.id===planId && result.config)this.plans.set(planId,result);
          else if(action==="volume" && result?.player_id)this.playerStates.set(planId,result);
        }
        this.acknowledge(planId,message,true);
      }catch(error){
        if(message.action==="play")this.recordOffline(planId,error);
        this.acknowledge(planId,message,false,error instanceof APIError?error:new APIError(COPY.en.requestRejected,0,copyDescriptor("requestRejected")));
        if(error.status===401)expired();
      }finally{
        this.queued--;if(!this.queued)this.poll();
      }
    };
    this.tail=this.tail.then(run,run);return this.tail;
  }
}

async function exportDiagnostics(){
  if(diagnosticsBusy || !authenticated)return;
  diagnosticsBusy=true;diagnosticsMessage="exportingDiagnostics";applyLocale();
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),65000);
  try{
    const response=await fetch("/api/diagnostics/export",{method:"POST",credentials:"same-origin",redirect:"error",
      headers:{"Content-Type":"application/json","X-Requested-With":"EnglishListening","X-Request-ID":requestId()},body:"{}",signal:controller.signal});
    if(response.status===401){expired();return;}
    if(!response.ok || !response.headers.get("Content-Type")?.startsWith("application/zip"))throw new Error("diagnostics");
    const url=URL.createObjectURL(await response.blob());
    const link=document.createElement("a");link.href=url;link.download="english-listening-diagnostics.zip";link.hidden=true;
    document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
    diagnosticsMessage="diagnosticsExported";
  }catch(_){diagnosticsMessage="diagnosticsFailed";}
  finally{clearTimeout(timer);diagnosticsBusy=false;applyLocale();}
}
$("export-diagnostics").addEventListener("click",exportDiagnostics);

async function initialize(){
  try{
    const status=await api("/auth/status");
    if(!status.authenticated){showAuth(status);return;}
    authenticated=true;
    // Receiver is the only supported post-login destination. Never interpret a
    // query parameter as an arbitrary redirect URL.
    if(new URLSearchParams(location.search).get("return_to")==="receiver"){
      window.location.replace("/receiver");return;
    }
    const context=await api("/api/context");
    $("startup").hidden=true;$("auth-view").hidden=true;$("workspace").hidden=false;$("account").hidden=false;
    $("username").textContent=status.username || "";
    workspace=new StandaloneWorkspace(context);await workspace.start();
  }catch(error){
    if(error.status===401){showAuth({configured:true});return;}
    startupKey="authUnavailable";$("startup").textContent=t(startupKey);
  }
}
initialize();
