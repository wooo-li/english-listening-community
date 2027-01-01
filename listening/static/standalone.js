import {bindThemePicker} from "./theme.js";
/* Standalone host for the shared family plan card. All traffic goes to the
 * listening service's same-origin HTTP APIs; no HA or MQTT server is contacted.
 * The small in-memory card adapter preserves the existing UI and confirmations.
 */
import "/static/plan-card.js";
import {homeScreenGuide} from "./home-screen.js";
import {PlanDirectory} from "/static/plan-directory.js";
import {ListeningHistory} from "/static/listening-history.js";
import {ReceiverControls} from "/static/receiver-controls.js";
import {getLocale, setLocalePreference, subscribeLocale} from "/static/locale.js";

let upgradePollSequence=0, upgradeState=null, upgradeTimer=null, upgradePending=false, upgradeDisconnected=false;
let nativeChannel=false, previewChannel=false, onlinePreview=false;
const releaseRepo="https://github.com/wooo-li/english-listening-community";
let releaseProblem=null;
let installedVersion=null, latestVersion=null, releaseStatus="checking", releasePending=false, nextReleaseCheck=0;
let LANGUAGE = getLocale().language;
const COPY = {
  en: {forgotPassword:"Forgot password?",resetTitle:"Reset password",resetCode:"Reset code",newPassword:"New password",
    resetHint:"Ask your server administrator for a reset code. It is valid for 15 minutes.",backSignIn:"Back to sign in",
    resetSuccess:"Password updated. Sign in with your new password.",language:"Language",automatic:"Automatic",selectedUnavailable:"Selected playlist unavailable",choosePlaylist:"Choose a playlist",untitledPlaylist:"Untitled playlist",theme:"Theme",terra:"Terracotta",leaf:"Tea garden",marigold:"Marigold",brand:"English Listening",connecting:"Connecting…",signOut:"Sign out",username:"Username",password:"Password",
    confirmPassword:"Confirm password",passwordHelp:"Use at least 8 characters.",
    library:"Library",history:"Listening history",welcome:"Welcome back",
    releasePrerelease:"You’re using a prerelease",notReleased:"Not released yet",
    prereleaseAdvice:"You can keep listening. Check back when the first stable 5.x release is available.",
    loginHelp:"Sign in to your household listening account.",setupTitle:"Set up CuckooCue",
    setupDescription:"Create the account your household will use to manage listening.",signIn:"Sign in",create:"Create account",
    submitting:"Please wait…",passwordMismatch:"The passwords do not match.",sessionExpired:"Your session expired. Sign in again.",
    requestFailed:"The request could not be completed. Please try again.",offline:"Connection interrupted. Retrying…",
    libraryUnavailable:"Playlists could not be refreshed. Saved choices are retained.",alreadySetup:"Setup is already complete. Sign in to continue.",
    notConnected:"Could not connect to the listening service. Check the connection and try again.",requestRejected:"The listening service could not complete this request.",
    authUnavailable:"Could not connect. Reload the page to try again.",logoutFailed:"Could not sign out. Please try again.",plansLabel:"Listening plans",
    launcherBadge:"One step left",launcherTitle:"One more step for future updates",launcherGuide:"View instructions",
    serverCurrent:"Your server is up to date",
    launcherNative:"Run the {platform} server installer once on the original computer. Future web updates can then update the server and updater together.",
    launcherContainer:"Using web updates on a NAS or Docker? Redeploy the matching YAML once, keeping the original project name and data volumes.",
    downloadElapsed:"Elapsed",downloadRate:"Speed",
    downloadQuiet:"The updater is still connected, but no progress was reported in the last minute. If this continues, check your connection and proxy settings.",
    downloadLost:"The updater hasn’t checked in. Waiting for it to reconnect…",
    updaterVersion:"Updater",downloadWorker:"Downloading the updater",downloadServer:"Downloading the server",upgradeButton:"Upgrade to v{version}",upgradeChecking:"Checking the official release…",upgradeQueued:"Update requested. You can close this page.",upgradeDownloading:"Downloading and verifying the new version…",upgradeBackup:"Checking playback and backing up household data…",upgradeSwitch:"Starting the new version and checking its health…",upgradeReconnect:"The service is restarting. Reconnecting…",upgradeDone:"Updated to v{version}.",upgradeBusy:"Playback is active or about to start. Try again after listening.",upgradeFailed:"Update stopped before switching. Check the connection and upgrade instructions, then try again.",upgradeRollback:"The new version could not start. The previous version is running again.",upgradeHelp:"Recovery needs the installation owner. The backup and previous settings have been kept.",upgradeUnknown:"Could not confirm the request. Checking its status…",
    releaseWithdrawn:"Update withdrawn",withdrawnAdvice:"Keep your current version and check again later.",versionInfo:"Version information",versionClose:"Close",installedVersion:"Installed version",latestStable:"Latest stable release",onlineTitle:"Online preview",onlineAdvice:"Only signed preview builds for this installation are eligible. Wait until playback ends before updating.",onlineCheck:"Checking signed preview…",previewTitle:"Local preview",previewInvalid:"Update verification failed",previewOffline:"Couldn’t reach the update service",previewAhead:"Ahead of the preview",previewMissing:"No verified preview available",previewAdvice:"Only signed local test builds are available here. Wait for playback to finish before updating.",previewCheck:"Checking local build…",latestUnknown:"Unknown",
    releaseNew:"Update available",releaseCurrent:"Up to date",releaseChecking:"Checking GitHub…",releaseMigration:"A different major version is available",releasePending:"Installation files are not ready",channelAdvice:"Keep your current version. Check back for a compatible update.",releaseOffline:"Couldn’t check GitHub",releaseAhead:"Ahead of the stable release",releaseUnknown:"Version information available",
    installerAdvice:"Recent releases mainly improve installation. If listening is working well, you can keep your current version.",
    manualDownload:"Download manually", retryUpgrade:"Retry update", networkStopped:"The update stopped before switching versions. Your current version is still running.",
    updateStages:{release:"GitHub release list",kit:"Update ZIP",notice:"Signed update notice",program:"Update files",image:"Docker image"},
    updateReasons:{timeout:"Connection timed out",dns:"Could not resolve the host name",network:"Could not connect",proxy:"Check the proxy address and sign-in details",certificate:"Certificate check failed. Check the clock and trusted certificates",http:"The download service rejected the request",interrupted:"Download interrupted"},
    attemptCount:"Attempts: {n}", retryCount:"Retrying · attempt {n} of 3",
    checkNetwork:"Check the server’s internet connection and proxy settings.",checkDocker:"Check the Docker engine’s network and proxy settings.",
    newAdvice:"Read the release notes to decide whether to upgrade. Before upgrading, wait for playback to finish and back up your household data.",
    currentAdvice:"You’re running the latest stable release. No action is needed.",offlineAdvice:"Listening can continue as usual. Try checking again later.",
    aheadAdvice:"You’re running a newer build. You can keep using it.",releaseNotes:"View release notes",upgradeGuide:"View upgrade steps",checkUpdates:"Check for updates now",
    exportDiagnostics:"Export diagnostics",exportingDiagnostics:"Preparing diagnostics…",diagnosticsExported:"Diagnostics ready.",diagnosticsFailed:"Could not export diagnostics. Please try again."},
  "zh-Hans": {forgotPassword:"忘记密码？",resetTitle:"重置密码",resetCode:"重置码",newPassword:"新密码",
    resetHint:"请向服务器管理员索取重置码，有效期为 15 分钟。",backSignIn:"返回登录",
    resetSuccess:"密码已更新。请用新密码登录。",language:"语言",automatic:"跟随浏览器",selectedUnavailable:"所选播放列表不可用",choosePlaylist:"请选择播放列表",untitledPlaylist:"未命名播放列表",theme:"主题",terra:"红陶杏",leaf:"茶园绿",marigold:"金盏黄",brand:"英语熏听",connecting:"正在连接…",signOut:"退出登录",username:"用户名",password:"密码",
    confirmPassword:"确认密码",passwordHelp:"请至少使用 8 个字符。",
    library:"音频库",history:"熏听历史",welcome:"欢迎回来",
    releasePrerelease:"当前使用预发布版本",notReleased:"尚未发布",
    prereleaseAdvice:"可以照常熏听，等 5.x 稳定版发布后再检查更新。",
    loginHelp:"登录家庭熏听账号。",setupTitle:"设置布谷铃",setupDescription:"创建用于管理家庭熏听的账号。",signIn:"登录",create:"创建账号",
    submitting:"请稍候…",passwordMismatch:"两次输入的密码不一致。",sessionExpired:"登录已过期，请重新登录。",
    requestFailed:"暂时无法完成请求，请重试。",offline:"连接已中断，正在重连…",libraryUnavailable:"暂时无法刷新播放列表，已保留当前选择。",
    alreadySetup:"设置已完成，请登录后继续。",notConnected:"无法连接熏听服务，请检查连接后重试。",requestRejected:"熏听服务未能完成请求。",
    authUnavailable:"无法连接，请刷新页面后重试。",logoutFailed:"退出失败，请重试。",plansLabel:"熏听计划",
    launcherBadge:"还差一步",launcherTitle:"还有一步即可完成升级",launcherGuide:"查看操作步骤",
    serverCurrent:"熏听服务已是最新版",
    launcherNative:"请在原电脑上重新运行一次 {platform} 服务器安装包。以后在网页里就能同时升级熏听服务和更新程序。",
    launcherContainer:"使用 NAS 或 Docker 网页升级版？请保留原项目名和数据卷，用与当前服务版本一致的 YAML 重新部署一次。",
    downloadElapsed:"已用时",downloadRate:"下载速度",
    downloadQuiet:"更新程序仍在线，但最近 1 分钟没有新进度。若持续没有变化，请检查网络和代理设置。",
    downloadLost:"暂时无法联系更新程序，正在等待重新连接…",
    updaterVersion:"更新程序",downloadWorker:"正在下载更新程序",downloadServer:"正在下载服务器程序",upgradeButton:"升级到 v{version}",upgradeChecking:"正在核对官方稳定版…",upgradeQueued:"升级请求已收到，可以关闭页面。",upgradeDownloading:"正在下载并校验新版…",upgradeBackup:"正在检查播放状态并备份家庭数据…",upgradeSwitch:"正在启动新版并检查服务…",upgradeReconnect:"服务正在重启，正在重新连接…",upgradeDone:"已升级到 v{version}。",upgradeBusy:"正在熏听或即将开始定时播放，请在结束后重试。",upgradeFailed:"升级已在切换前停止。请检查网络和升级说明后重试。",upgradeRollback:"新版未能启动，已恢复运行原版本。",upgradeHelp:"需要安装者协助恢复，已保留备份和原设置。",upgradeUnknown:"暂时无法确认请求，正在核对升级状态…",
    releaseWithdrawn:"更新已撤回",withdrawnAdvice:"请继续使用当前版本，稍后再检查更新。",versionInfo:"版本信息",versionClose:"关闭",installedVersion:"当前版本",latestStable:"最新稳定版",onlineTitle:"在线预览版",onlineAdvice:"只接受适用于此安装的签名预览包。请等播放结束后再升级。",onlineCheck:"正在核对签名预览包…",previewTitle:"本地预览版",previewInvalid:"更新包校验失败",previewOffline:"无法连接更新服务",previewAhead:"当前版本高于预览版",previewMissing:"暂无已验证的预览包",previewAdvice:"这里只提供已签名的本地测试包。请等播放结束后再升级。",previewCheck:"正在核对本地预览包…",latestUnknown:"暂时未知",
    releaseNew:"有新版",releaseCurrent:"已是最新版",releaseChecking:"正在查询 GitHub…",releaseMigration:"跨大版本需单独迁移",releasePending:"安装包尚未就绪",channelAdvice:"请保留当前版本，稍后再检查适用的更新。",releaseOffline:"暂时无法查询 GitHub",releaseAhead:"当前版本高于最新稳定版",releaseUnknown:"已查到稳定版",
    installerAdvice:"这几版主要改进安装流程。如果日常熏听正常，可以继续使用当前版本。",
    manualDownload:"手动下载", retryUpgrade:"重试升级", networkStopped:"升级已停止，仍在运行原版本。",
    updateStages:{release:"GitHub 版本列表",kit:"升级配置包",notice:"更新签名清单",program:"更新程序文件",image:"Docker 镜像"},
    updateReasons:{timeout:"连接超时",dns:"无法解析域名",network:"无法建立连接",proxy:"请检查代理地址和认证信息",certificate:"证书验证失败，请检查系统时间和受信任的证书",http:"下载服务未接受请求",interrupted:"下载中断"},
    attemptCount:"已尝试 {n} 次",retryCount:"正在重试 · 第 {n} 次，共 3 次",
    checkNetwork:"请检查运行布谷铃的设备能否访问互联网，以及代理设置是否正确。",checkDocker:"请检查 Docker 引擎的网络和代理设置。",
    newAdvice:"可以先看发布说明，再决定是否升级。升级前请等播放结束，并备份家庭数据。",
    currentAdvice:"当前已是最新稳定版，可以照常熏听。",offlineAdvice:"你可以照常熏听，稍后再检查。",
    aheadAdvice:"你正在使用较新的构建版本，可以继续使用。",releaseNotes:"查看发布说明",upgradeGuide:"查看升级步骤",checkUpdates:"立即检查更新",
    exportDiagnostics:"导出诊断",exportingDiagnostics:"正在准备诊断文件…",diagnosticsExported:"诊断文件已生成。",diagnosticsFailed:"暂时无法导出诊断，请重试。"},
};
const AUTH_ZH = {
  "The username or password is incorrect.":"用户名或密码不正确。",
  "Too many attempts. Please try again shortly.":"尝试次数过多，请稍后重试。",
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
// Render shared card icons locally without an external font or network request.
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
// Discard obsolete setup links from older Mac installers.
if(location.hash.startsWith("#setup="))history.replaceState(history.state,"",location.pathname+location.search);
let configured=true,authenticated=false,authBusy=false,workspace=null;
let authMessage=null,startupKey="connecting";
let resetMessage=null;
let diagnosticsBusy=false,diagnosticsMessage="";
// The same picker stays mounted from sign-in through the authenticated workspace.
bindThemePicker($("home-theme"), () => {
  const theme = $("home-theme").value;
  document.documentElement.dataset.theme = theme;
  const mark = "/static/icons/cuckoo-" + theme + ".svg";
  $("home-mark").src = mark;
  document.querySelector('link[rel="icon"][sizes="any"]').href = mark;
  if (workspace && !workspace.stopped) workspace.render();
});
function refreshAuthCopy(){
  $("forgot-password").hidden=!configured;
  $("forgot-password").disabled=authBusy;
  $("reset-submit").disabled=authBusy;
  $("back-signin").disabled=authBusy;
  $("reset-error").textContent=typeof resetMessage==="string"?t(resetMessage):resetMessage?errorText(resetMessage):"";
  $("auth-title").textContent=t(configured?"welcome":"setupTitle");
  $("auth-description").textContent=t(configured?"loginHelp":"setupDescription");
  if (!$("auth-view").hidden) document.title=t(!$("reset-card").hidden?"resetTitle":configured?"signIn":"setupTitle")+" · CuckooCue";
  $("auth-submit").textContent=t(authBusy?"submitting":configured?"signIn":"create");
  $("auth-submit").disabled=authBusy;
  $("auth-error").textContent=typeof authMessage === "string" ? t(authMessage) : authMessage ? errorText(authMessage) : "";
}
function applyLocale(locale=getLocale()){
  LANGUAGE=locale.language;document.documentElement.lang=LANGUAGE;document.title="CuckooCue";
  for(const element of document.querySelectorAll("[data-i18n]"))element.textContent=t(element.dataset.i18n);
  $("language-select").value=locale.preference;$("language-select").setAttribute("aria-label",t("language"));
  document.querySelector(".navigation").setAttribute("aria-label",t("plansLabel"));
  $("startup").textContent=t(startupKey);refreshAuthCopy();
  $("diagnostics-status").textContent=diagnosticsMessage?t(diagnosticsMessage):"";
  $("export-diagnostics").disabled=diagnosticsBusy;
  renderVersion();
  if(workspace && !workspace.stopped)workspace.changeLocale();
}
function showAuth(status,message=null){
  $("reset-card").hidden=true;$("signin-card").hidden=false;$("reset-success").hidden=true;
  configured=status.configured !== false;authenticated=false;authMessage=message;
  $("startup").hidden=true;$("workspace").hidden=true;$("account").hidden=true;$("auth-view").hidden=false;
  $("confirm-field").hidden=configured;$("password-help").hidden=configured;
  $("auth-confirm").required=!configured;
  $("auth-password").minLength=8;
  $("auth-password").autocomplete=configured?"current-password":"new-password";
  refreshAuthCopy();workspace?.stop();
}
function expired(){showAuth({configured:true},"sessionExpired");}
$("language-select").addEventListener("change",event=>setLocalePreference(event.target.value));
subscribeLocale(applyLocale);applyLocale();
$("auth-form").addEventListener("submit",async event=>{
  event.preventDefault();if(authBusy)return;
  const password=$("auth-password").value;
  if(!configured && password!==$("auth-confirm").value){authMessage="passwordMismatch";refreshAuthCopy();return;}
  authBusy=true;authMessage=null;refreshAuthCopy();
  try{
    await jsonPost(configured?"/auth/login":"/auth/setup",{username:$("auth-username").value.trim(),password});
    // A full page load clears the shared card's in-memory drafts between accounts.
    window.location.reload();
  }catch(error){
    if(error.status===409){showAuth({configured:true},"alreadySetup");}
    else {authMessage=error;refreshAuthCopy();}
  }finally{
    $("auth-password").value="";$("auth-confirm").value="";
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
    this.playbackRequests=new Map();
    this.online=false;this.epoch=0;this.queued=0;this.tail=Promise.resolve();this.stopped=false;this.pollSequence=0;
    this.receiverControls=context.web_receiver_enabled===true
      ? new ReceiverControls({api,post:jsonPost,changed:()=>this.render(),expired}) : null;
    this.libraryURL=new URL(context.library_url || "/library",location.origin);
    if(this.libraryURL.origin!==location.origin)throw new APIError(COPY.en.requestFailed,0,copyDescriptor("requestFailed"));
    this.libraryURL.searchParams.set("language",LANGUAGE);$("library-link").href=this.libraryURL.href;
    this.card.setConfig(this.cardConfig());
    this.onFocus=()=>{if(!this.stopped){this.refreshCatalog().catch(()=>{});this.refreshReceivers();this.poll();}};
    this.historyView=new ListeningHistory($("history-panel"),api,expired,()=>LANGUAGE,id=>this.plans.get(id));
    if(context.plan_defaults){
      this.homeScreen=homeScreenGuide(()=>LANGUAGE,()=>this.render());
      this.directory=new PlanDirectory(this,()=>LANGUAGE,async(state,action,options)=>{
        this.epoch++;this.readController?.abort();this.playerRead?.abort();this.queued++;
        try{
          if(action==="schedule")return await jsonPost(`/api/plans/${state.id}/schedule`,{...options,expected_revision:state.revision});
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
  cardConfig(){return {planCovers:true,plan_id:this.planId || "plan_new",creating:this.directory?.creating,cancelCreation:()=>{location.hash=this.directory.source || "plans";},cancelPlan:this.directory?()=>this.directory.change(this.plans.get(this.planId),"cancel"):null,sendPlanCommand:(id,message)=>this.enqueue(id,message),
    planTracks:(id,signal)=>api(`/api/plans/${id}/tracks`,{signal}),filter_playlists:true,estimate:(id, settings)=>jsonPost(`/api/plans/${id}/estimate`,settings),content_url:this.libraryURL.href,timezone:this.context.timezone || "UTC",...(this.receiverControls?{local_receiver:this.receiverControls}:{})};}
  message(key,error=false){this.connectionKey=key;$("connection-status").textContent=key?t(key):"";$("connection-strip").classList.toggle("error",error);}
  changeLocale(){
    this.homeScreen?.localize();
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
  stop(){this.homeScreen?.stop();this.directory?.close();this.historyView.close();this.stopped=true;this.receiverControls?.stop();this.pollSequence++;clearTimeout(this.timer);this.readController?.abort();this.playerRead?.abort();window.removeEventListener("focus",this.onFocus);window.removeEventListener("hashchange",this.onHash);}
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
  async refreshPlayer(planId,epoch){
    // A slow speaker must not delay plan rendering or the next progress poll.
    if(this.playerRead && !this.playerRead.signal.aborted && this.readingPlan===planId)return;
    this.playerRead?.abort();
    const controller=new AbortController();
    this.playerRead=controller;this.readingPlan=planId;
    try{
      const player=await api("/api/player?plan_id="+encodeURIComponent(planId),{signal:controller.signal});
      if(this.stopped || controller.signal.aborted || epoch!==this.epoch || planId!==this.planId)return;
      if(player){this.playerStates.set(planId,player);this.render();}
    }catch(error){
      if(!controller.signal.aborted && error.status===401)expired();
    }finally{
      if(this.playerRead===controller)this.playerRead=null;
    }
  }
  async refreshState(){
    if(this.stopped || this.queued)return;
    if(this.readRequest)return this.readRequest;
    const epoch=this.epoch,planId=this.planId;const controller=new AbortController();this.readController=controller;
    this.readRequest=(async()=>{
      const plans=await api(this.directory?"/api/plans?scope=managed":"/api/plans",{signal:controller.signal});
      if(!Array.isArray(plans))throw new APIError(COPY.en.requestFailed,0,copyDescriptor("requestFailed"));
      if(this.stopped || epoch!==this.epoch)return;
      const firstPlans = !this.plans.size && plans.length;
      this.plans=new Map(plans.filter(p=>/^plan_(?:[123]|[0-9a-f]{32})$/.test(p.id)).map(p=>[p.id,p]));
      if(firstPlans && this.historyView.selected)this.historyView.render();
      this.online=true;this.message("");this.render();
      if(planId && planId===this.planId && plans.some(p=>p.id===planId && !p.archived)){
        void this.refreshPlayer(planId,epoch);
      }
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
    // Navigation can replace a card before its command response arrives.
    const pending=this.directory?.pending;
    const action=pending?.id===state.id?pending.action:this.playbackRequests.get(state.id);
    if(action==="pause" || (action==="play" && (state.playback_state==="Paused" || state.playback_transition))){
      state={...state,playback_transition:{action,phase:"pending"},actions:[],seek:{...state.seek,available:false}};
    }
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
    this.card.presentPlan({language:LANGUAGE,payload,online:this.online});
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
    this.epoch++;this.readController?.abort();this.playerRead?.abort();this.queued++;
    const playback=message.action==="pause" || message.action==="play";
    if(playback)this.playbackRequests.set(planId,message.action);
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
        if(playback)this.playbackRequests.delete(planId);
        this.acknowledge(planId,message,true);
      }catch(error){
        if(playback)this.playbackRequests.delete(planId);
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

function renderVersion(){
  if(!installedVersion)return;
  const newer=releaseStatus==="new";
  const checking=releaseStatus==="checking";
  const installed="v"+installedVersion;
  $("build-version").hidden=false;
  $("installed-label").textContent=installed;
  $("installed-value").textContent=installed;
  $("update-badge").hidden=!newer;
  const missingVersion=releaseStatus==="prerelease"?"notReleased":"latestUnknown";
  $("latest-value").textContent=latestVersion?"v"+latestVersion:checking?"…":t(missingVersion);
  const labels={prerelease:"releasePrerelease",migration:"releaseMigration",unpublished:"releasePending",new:"releaseNew",current:"releaseCurrent",offline:"releaseOffline",checking:"releaseChecking",ahead:"releaseAhead",unknown:"releaseUnknown"};
  const latestLabel=document.querySelector('[data-i18n="latestStable"]');
  if(latestLabel)latestLabel.textContent=t(onlinePreview?"onlineTitle":previewChannel?"previewTitle":"latestStable");
  if(previewChannel)Object.assign(labels,{checking:onlinePreview?"onlineCheck":"previewCheck",offline:onlinePreview?"previewOffline":"previewMissing",unavailable:"previewMissing",invalid:"previewInvalid",ahead:"previewAhead"});
  if(nativeChannel && !previewChannel)Object.assign(labels,{withdrawn:"releaseWithdrawn",offline:"previewOffline",invalid:"previewInvalid",unavailable:"latestUnknown"});
  $("release-status").textContent=t(labels[releaseStatus]);
  const installationReleases=/^3\.0\.[0-5]$/;
  const knownUpdate=newer && installationReleases.test(installedVersion) && installationReleases.test(latestVersion);
  const advice={prerelease:"prereleaseAdvice",withdrawn:"withdrawnAdvice",migration:"channelAdvice",unpublished:"channelAdvice",new:knownUpdate?"installerAdvice":"newAdvice",current:"currentAdvice",offline:"offlineAdvice",ahead:"aheadAdvice",unknown:"newAdvice"};
  $("release-advice").hidden=checking;
  $("release-advice").textContent=checking?"":t(onlinePreview?"onlineAdvice":previewChannel?"previewAdvice":advice[releaseStatus]);

  $("release-notes").hidden=previewChannel || !latestVersion;
  $("upgrade-guide").hidden=previewChannel || !newer;
  if(latestVersion){
    $("release-notes").href=releaseRepo+"/releases/tag/v"+latestVersion;
    const guide=latestVersion.startsWith("5.")
      ? (LANGUAGE==="zh-Hans"?"installation-v5.zh-CN.md#更新与恢复":"installation-v5.md#updates-and-recovery")
      : LANGUAGE==="zh-Hans"?"installation.zh-CN.md#数据保存与升级":"installation.md#persistence-and-upgrades";
    $("upgrade-guide").href=releaseRepo+"/blob/v"+latestVersion+"/docs/"+guide;
  }
  $("check-updates").disabled=releasePending;
  renderUpgrade();
}

const upgradeLabels={queued:"upgradeQueued",checking:"upgradeChecking",downloading:"upgradeDownloading",
  backup:"upgradeBackup",switching:"upgradeSwitch",done:"upgradeDone",busy:"upgradeBusy",
  failed:"upgradeFailed",rolled_back:"upgradeRollback",needs_help:"upgradeHelp"};
const upgradeIsActive=job=>job && ["queued","checking","downloading","backup","switching"].includes(job.phase);
function renderLauncherSetup(job){
  const platform=upgradeState?.launcher_setup;
  const installers={windows:"Windows",mac:"Mac",linux:"Linux"};
  const setup=upgradeState?.available===true && !upgradeState.updater && !previewChannel &&
    !upgradeDisconnected && !upgradePending && (!job || job.phase==="done") &&
    (platform==="container" || Object.hasOwn(installers,platform));
  $("launcher-setup").hidden=!setup;
  $("launcher-badge").hidden=!setup || releaseStatus==="new";
  const badge=releaseStatus==="new"?t("releaseNew"):setup?t("launcherBadge"):"";
  $("build-version").setAttribute("aria-label",["v"+installedVersion,badge,t("versionInfo")].filter(Boolean).join(" · "));
  if(setup){
    const instructions=platform==="container"?t("launcherContainer"):
      t("launcherNative").replace("{platform}",installers[platform]);
    if($("launcher-instructions").textContent!==instructions)$("launcher-instructions").textContent=instructions;
    const guide="upgrade-from-5.0"+(LANGUAGE==="zh-Hans"?".zh-CN":"")+".md";
    const section=platform==="container"?"nas":platform;
    $("launcher-guide").href=releaseRepo+"/blob/main/docs/"+guide+"#"+section;
  }
  if(releaseStatus==="current"){
    const status=t(setup?"serverCurrent":"releaseCurrent");
    if($("release-status").textContent!==status)$("release-status").textContent=status;
  }
  return setup;
}
function networkMessage(detail,active=false){
  if(!detail || !Number.isInteger(detail.attempts) || detail.attempts<1 || detail.attempts>3)return "";
  const stages=t("updateStages"), reasons=t("updateReasons");
  if(!Object.hasOwn(stages,detail.stage) || !Object.hasOwn(reasons,detail.reason))return "";
  const next=active && detail.attempts<3 && !["certificate","proxy"].includes(detail.reason);
  const count=t(next?"retryCount":"attemptCount").replace("{n}",detail.attempts+(next?1:0));
  const message=stages[detail.stage]+" · "+reasons[detail.reason]+" · "+count;
  if(active || ["certificate","proxy"].includes(detail.reason))return message;
  return message+"\n"+t(detail.stage==="image"?"checkDocker":"checkNetwork");
}
function downloadSpeed(bytes){
  if(!Number.isFinite(bytes) || bytes<=0)return "—";
  if(bytes>=1e6)return (bytes/1e6).toFixed(1)+" MB/s";
  if(bytes>=1000)return (bytes/1000).toFixed(1)+" kB/s";
  return (bytes<1?"<1":Math.floor(bytes))+" B/s";
}
function renderDownloadMetrics(timing){
  const metrics=$("download-metrics"), note=$("download-notice");
  metrics.hidden=!timing;
  if(timing){
    const seconds=timing.elapsed, pad=n=>String(n).padStart(2,"0");
    const hours=Math.floor(seconds/3600);
    const clock=(hours?hours+":":"")+pad(Math.floor(seconds/60)%60)+":"+pad(seconds%60);
    $("download-elapsed").textContent=t("downloadElapsed")+" "+clock;
    $("download-rate").textContent=t("downloadRate")+" "+downloadSpeed(timing.bytes_per_second);
  }
  const text=!timing?"":!timing.live?t("downloadLost"):timing.quiet?t("downloadQuiet"):"";
  note.hidden=!text;
  if(note.textContent!==text)note.textContent=text;
}
function renderUpgrade(){
  // A migrated database can still hold the previous installation's last success.
  const last=upgradeState?.job;
  const job=last?.phase==="done" && last.version!==installedVersion ? null : last;
  const active=upgradeIsActive(job);
  const setup=renderLauncherSetup(job);
  $("release-advice").hidden=!!active || releaseStatus==="checking" || (setup && releaseStatus==="current");
  const button=$("upgrade-start"), message=$("upgrade-progress");
  button.hidden=!upgradeState?.available || releaseStatus!=="new" || active || job?.phase==="needs_help";
  button.disabled=upgradePending;
  button.textContent=t("upgradeButton").replace("{version}",latestVersion || "");
  const label=upgradeDisconnected && (active || upgradePending) ?
    (job?.phase==="switching"?"upgradeReconnect":"upgradeUnknown") : upgradeLabels[job?.phase];
  message.hidden=!label || (setup && job?.phase==="done");
  let text=label?t(previewChannel && label==="upgradeChecking"?(onlinePreview?"onlineCheck":"previewCheck"):label).replace("{version}",job?.version || ""):"";
  const bar=$("upgrade-bar"), updater=$("updater-version");
  updater.hidden=!upgradeState?.updater || upgradeDisconnected || job?.phase==="switching";
  updater.textContent=updater.hidden?"":t("updaterVersion")+" · v"+upgradeState.updater;
  bar.hidden=job?.phase!=="downloading" || upgradeDisconnected;
  bar.removeAttribute("value");
  if(!bar.hidden){
    if(job.component==="updater")text=t("downloadWorker");
    if(job.component==="server")text=t("downloadServer");
    const mb=n=>(n/1000000).toFixed(1);
    if(Number.isFinite(job.received) && job.total>0){
      bar.max=job.total;
      bar.value=job.received;
      const percent=Math.floor(job.received*100/job.total);
      text+="\n"+mb(job.received)+" / "+mb(job.total)+" MB ("+(percent===0 && job.received>0?"<1":percent)+"%)";
    }else if(job.received>0)text+=" · "+mb(job.received)+" MB";
  }
  const timing=bar.hidden?null:upgradeState.download;
  renderDownloadMetrics(timing);
  // Don't animate an indeterminate bar while the updater is unreachable.
  if(timing && !timing.live && !bar.hasAttribute("value"))bar.hidden=true;
  const problem=!upgradeDisconnected && (active || job?.phase==="failed") && networkMessage(job.network,active);
  const failed=problem && !active;
  if(problem){
    text=active?problem:t("networkStopped")+"\n"+problem;
    if(active)$("upgrade-bar").removeAttribute("value");
  }
  message.classList.toggle("network-issue",!!failed);
  if(failed)button.textContent=t("retryUpgrade");
  const offline=releaseStatus==="offline" && networkMessage(releaseProblem);
  if(offline)$("release-advice").textContent=offline;
  if(failed)$("release-advice").hidden=true;
  const download=$("update-download");
  download.hidden=!!active || previewChannel || !(failed || offline);
  if(!download.hidden)download.href="https://wooo-li.github.io/english-listening-community/"+(LANGUAGE==="zh-Hans"?"zh/":"")+"install/";
  if(message.textContent!==text)message.textContent=text;
}
async function pollUpgrade(initial=false){
  clearTimeout(upgradeTimer);
  if(!authenticated || (!initial && $("version-panel").hidden))return;
  const sequence=++upgradePollSequence;
  try{
    const result=await api("/api/upgrade");
    if(sequence!==upgradePollSequence)return;
    const previousJob=upgradeState?.job;
    upgradeState=result;
    upgradeDisconnected=false;
    if(nativeChannel && !previewChannel && result.job?.phase==="failed" &&
        (previousJob?.id!==result.job.id || previousJob?.phase!=="failed")){
      void checkRelease(true);
    }
    if(!initial && result.job?.phase==="done" && installedVersion!==result.job.version && installedVersion){
      const health=await api("/health");
      if(health.version===result.job.version){location.reload();return;}
    }
  }catch{if(sequence!==upgradePollSequence)return;upgradeDisconnected=true;}
  renderUpgrade();
  if(!$("version-panel").hidden)upgradeTimer=setTimeout(pollUpgrade,upgradeIsActive(upgradeState?.job)?1500:6000);
}
$("upgrade-start").addEventListener("click",async()=>{
  if(upgradePending || !latestVersion)return;
  ++upgradePollSequence;
  clearTimeout(upgradeTimer);
  upgradePending=true;
  renderUpgrade();
  try{
    upgradeState=await jsonPost("/api/upgrade",{version:latestVersion});
    upgradeDisconnected=false;
  }catch{
    upgradeDisconnected=true;
    if(nativeChannel && !previewChannel)void checkRelease(true);
  }
  finally{
    renderUpgrade();
    upgradePending=false;
    void pollUpgrade();
  }
});

async function checkRelease(refresh=false){
  if(!authenticated || releasePending)return;
  releaseProblem=null;
  releasePending=true;
  releaseStatus="checking";
  latestVersion=null;
  renderVersion();
  try{
    const result=await api("/api/releases/latest",{method:refresh?"POST":"GET"});
    releaseProblem=result.network;
    previewChannel=result.preview===true;
    nativeChannel=previewChannel || result.native===true;
    onlinePreview=previewChannel && result.online===true;
    const versionPattern=previewChannel && /rc\d+$/.test(installedVersion)?/^5\.\d+\.\d+rc[1-9]\d{0,3}$/:/^\d+\.\d+\.\d+$/;
    latestVersion=typeof result.latest==="string" && versionPattern.test(result.latest)?result.latest:null;
    const statuses=nativeChannel?["unavailable","invalid"]:["migration","unpublished","prerelease"];
    if(nativeChannel && !previewChannel)statuses.push("withdrawn");
    releaseStatus=statuses.includes(result.status) || (latestVersion && ["new","current","ahead","unknown"].includes(result.status)) ? result.status : "offline";
  }catch{releaseStatus="offline";}
  finally{
    releasePending=false;
    nextReleaseCheck=Date.now()+(releaseStatus==="offline"?300000:21600000);
    renderVersion();
  }
}

function toggleVersion(open){
  $("version-panel").hidden=!open;
  $("build-version").setAttribute("aria-expanded",String(open));
  if(open){
    void pollUpgrade();
    $("version-close").focus({preventScroll:true});
    $("version-panel").scrollIntoView({block:"nearest"});
  }else {clearTimeout(upgradeTimer);$("build-version").focus();}
}
$("build-version").addEventListener("click",()=>toggleVersion($("version-panel").hidden));
$("version-close").addEventListener("click",()=>toggleVersion(false));
$("version-panel").addEventListener("keydown",event=>{
  if(event.key==="Escape"){event.preventDefault();toggleVersion(false);}
});
$("check-updates").addEventListener("click",()=>checkRelease(true));

async function loadBuildVersion(){
  try{
    const {version}=await api("/health");
    if(typeof version!=="string" || !version)return;
    installedVersion=version;
    if(/^5\.[1-9]\d*\.\d+$/.test(version))void pollUpgrade(true);
    void checkRelease();
    const refreshWhenDue=()=>{
      if(authenticated && !document.hidden && Date.now()>=nextReleaseCheck)void checkRelease();
    };
    document.addEventListener("visibilitychange",refreshWhenDue);
    window.setInterval(refreshWhenDue,300000);
  }catch{/* The controls remain usable if the version lookup fails. */}
}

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
    void loadBuildVersion();
    $("startup").hidden=true;$("auth-view").hidden=true;$("workspace").hidden=false;$("account").hidden=false;
    $("username").textContent=status.username || "";
    workspace=new StandaloneWorkspace(context);await workspace.start();
  }catch(error){
    if(error.status===401){showAuth({configured:true});return;}
    startupKey="authUnavailable";$("startup").textContent=t(startupKey);
  }
}
initialize();
