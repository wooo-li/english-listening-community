/* Family-facing Home Assistant control for the English Listening service.
 * Runtime state comes only from the service's MQTT state sensor. Editing is local
 * until one revision-checked JSON save is acknowledged by that service.
 */
const EL_PLAN_DAYS = [
  ["mon", "Mon", "Monday"], ["tue", "Tue", "Tuesday"],
  ["wed", "Wed", "Wednesday"], ["thu", "Thu", "Thursday"],
  ["fri", "Fri", "Friday"], ["sat", "Sat", "Saturday"], ["sun", "Sun", "Sunday"],
];
// Keep the draft ready for saving without moving the caret as the user types.
function weeklyStartValue(input) {
  return input.value.length === 4 && input.validity.valid ? "0" + input.value : input.value;
}

const EL_PLAN_ACTIONS = {
  Playing: ["pause", "skip_track", "skip_today"], Paused: ["play", "skip_track", "skip_today"],
  "Skipped today": ["undo_skip"], "Session ended": ["play"], Ready: ["play"],
  Completed: [], Unavailable: [],
};
// Keep unsaved edits on this browser's current HA page when switching plan views.
// No config is sent and no edit mode is opened automatically on return.
const EL_PLAN_LOCAL_DRAFTS = new Map();
// UI intent only. This value must never enter a persisted plan or MA command.
const EL_LOCAL_RECEIVER = "__local_receiver__";

// Display language belongs to the current HA user, never to a saved plan. English
// message IDs keep the fallback readable when a new string lacks a translation.
const EL_PLAN_ZH = {
  "Preparing audio…":"正在准备音频…", "Opening message":"开场提示", "Fading out…":"正在淡出…",
  "Closing message":"结束提示", "Standard playback":"常规播放",
  "Pausing…":"正在暂停…", "Resuming…":"正在恢复…",
  "Check pause again":"重新确认暂停", "Check playback again":"重新确认播放",
  "Pause unconfirmed":"暂停未确认", "Playback unconfirmed":"播放未确认",
  "Could not confirm that the speaker paused.":"暂时无法确认音箱是否已暂停。",
  "Could not confirm that the speaker resumed.":"暂时无法确认音箱是否已恢复播放。",
  "Playback controls":"播放控制", "Listening progress":"熏听进度",
  "Show offline devices":"显示离线设备",
  "Change device":"更换设备", "Changing device":"正在更换设备", "Save":"保存",
  "Starting playback…":"正在开始播放…", "Checking device…":"正在检查设备…", "Retry playback":"重试播放", "Dismiss":"关闭提示",
  "{device} is offline. Playback did not start.":"{device}离线，未开始播放",
  "{device} is online. Ready to retry.":"{device}已上线，等待重试",
  "Check that the speaker is on and connected to your home network.":"请确认音箱已开机，并已连接家庭网络。",
  "Open the receiver on its device and enable audio.":"请在接收设备上打开本机接收端并启用声音。",
  "Select Retry playback to start.":"点击“重试播放”开始。",
  "Listening plan":"熏听计划", "Connecting to the listening service…":"正在连接熏听服务…",
  "Plan paused":"计划已暂停", "On demand only":"仅手动播放",
  "Your weekly schedule will apply when the plan resumes.":"计划恢复后，按以下安排定时播放。",
  "Select days for scheduled listening.":"选择需要定时熏听的日期。",
  "Saved schedule status":"已保存的熏听状态", "Schedule":"熏听", "Enabled":"已启用", "Disabled":"已停用",
  "Edit plan":"编辑计划", "Editing plan":"正在编辑计划", "Playback and progress":"播放与熏听进度",
  "Connecting":"正在连接", "No track started":"尚未开始播放", "Track position":"当前音频进度", "Playback actions":"播放操作",
  "Choose track":"选集", "Tracks":"选集", "Current":"当前", "Close track list":"关闭选集",
  "Search tracks":"搜索集名或集数", "Loading tracks…":"正在加载播放列表…", "No matching tracks.":"没有找到匹配的音频。",
  "Could not load the track list. Reopen it to try again.":"无法加载播放列表，请重新打开选集重试。",
  "Playback or playlist changed. Reopen the track list.":"播放状态或列表已变化，请重新选集。",
  "Play the selected track from the beginning.":"选中后立即从该集开头播放。",
  "Choose a track, then press Resume to play.":"选集后保持暂停，点「继续播放」再听。",
  "Your next session will start here.":"下次播放将从所选集开始。",
  "{playlist} · {count} tracks":"{playlist} · 共 {count} 集", "{playlist} · 1 track":"{playlist} · 共 1 集",
  "Switching track…":"正在切换…",
  "Listen now":"立即播放", "Pause":"暂停", "Resume":"继续播放", "Skip track":"跳过本集", "Skip today":"跳过今天", "Undo skip":"取消跳过",
  "Volume":"音量", "Player volume":"播放设备音量", "Today's listening goal":"今日熏听目标", "Current session":"本次熏听",
  "Learning progress":"学习进度", "Track":"音频", "Play":"本篇播放次数", "Playlist round":"整组轮数", "Not started":"尚未开始",
  "Next session":"下次熏听", "Last operation":"最近操作", "Weekly schedule":"每周安排", "24-hour time":"24 小时制",
  "Scheduled playback only. Listen now remains available.":"仅控制熏听，仍可使用“立即播放”。",
  "Scheduled playback is disabled":"熏听已停用", "Scheduled playback is enabled":"熏听已启用",
  "Scheduled playback will be enabled":"熏听待启用", "Scheduled playback will be disabled":"熏听待停用",
  "Scheduled playback is off. Listen now remains available.":"当前不会自动播放。仍可使用“立即播放”。",
  "Playback follows your saved schedule. Listen now is also available.":"会按已保存的安排自动播放，也可以使用“立即播放”。",
  "Save the plan to enable scheduled playback. Listen now remains available.":"保存计划后启用熏听。仍可使用“立即播放”。",
  "Your saved schedule remains enabled until you save the plan.":"已保存的安排仍在生效，保存计划后才会停用。",
  "No days are enabled in the saved schedule. Listen now remains available.":"已保存的安排没有启用任何一天。仍可使用“立即播放”。",
  "Enable schedule":"启用熏听", "Disable schedule":"停用熏听", "Undo enable":"撤销启用", "Undo disable":"撤销停用",
  "Plan estimate":"计划预估", "Editing preview":"编辑预览", "Total listening time":"计划总时长",
  "Content progress":"内容进度", "Remaining listening":"剩余时长", "Estimated finish":"预计完成",
  "Today":"今天", "Tomorrow":"明天", "In {days} days":"{days} 天后", "{hours}h {minutes}m":"{hours} 小时 {minutes} 分",
  "{minutes}m {seconds}s":"{minutes} 分 {seconds} 秒", "{seconds}s":"{seconds} 秒",
  "Estimating…":"计算中…", "Choose a playlist to estimate.":"选择播放列表后可查看预估。",
  "This playlist is empty.":"播放列表为空。", "Some track durations are unknown.":"部分音频时长未知。",
  "Check the repeat counts and weekly times.":"请检查播放次数和每周安排。",
  "Estimate unavailable":"暂时无法估算", "No scheduled days":"未安排熏听日期", "Beyond 10 years":"超过 10 年",
  "Weekly times":"七天安排", "Saved · Not active":"已保存 · 当前未生效", "Saved · Scheduling active":"已保存 · 熏听生效中",
  "Saved · No playback days":"已保存 · 未启用播放日期", "Changes not saved · Scheduling off":"修改未保存 · 熏听关闭",
  "Changes not saved · Saved schedule active":"修改未保存 · 原安排仍生效", "Schedule changes not saved":"安排修改尚未保存",
  "Plan settings":"计划设置", "Saved":"已保存", "Output device":"播放设备", "Unknown":"未知", "Online":"在线", "Offline":"离线",
  "Saved settings changed elsewhere. Reload to edit the latest plan.":"计划已在其他地方修改，请重新加载后编辑最新设置。",
  "Reload saved plan":"重新加载计划", "Refresh":"刷新",
  "Save switches output now. Playing continues from the same position; paused playback stays paused.":"保存后立即切换设备并保留进度；正在播放时继续播放，已暂停时保持暂停。",
  "Plan name":"计划名称", "Playlist":"播放列表", "Plays per track":"每篇播放次数", "Playlist rounds":"整组播放轮数",
  "Total plays of each track per round.":"每一轮中，每篇音频的总播放次数。", "Full passes through the playlist, across days.":"完整播放整组音频的轮数，可跨天继续。",
  "Resume behavior":"继续播放方式", "Continue from saved position":"从保存的位置继续", "Restart current track":"从本篇开头重新播放",
  "Cancelled":"已取消", "Cancel plan":"取消计划", "Voice announcements":"语音提示", "Announcement language":"播报语言", "Follow page language":"跟随页面语言",
  "Chinese":"中文", "English voice":"英文", "Use the page language when this plan is saved.":"使用保存此计划时的页面语言。",
  "Manual listening":"手动熏听", "Separate from daily target":"独立计时", "Count toward daily target":"计入今日目标",
  "Learning progress is always shared.":"学习进度始终共用。", "Advanced":"高级设置",
  "Start this plan from the first track, play, and playlist round.":"将本计划重置到第一篇、第一次播放和第一轮。",
  "Reset learning progress…":"重置学习进度…", "Progress will reset only after you save and confirm.":"保存并确认后才会重置进度。",
  "No changes yet":"尚无修改", "Includes settings and weekly schedule":"包括计划设置与每周安排", "Cancel":"取消", "Save plan":"保存计划",
  "Keep editing":"继续编辑", "Confirm":"确认", "Day":"星期", "On":"启用", "Start":"开始时间", "min":"分钟", "Duration · min":"时长 · 分钟",
  "Mon":"周一", "Tue":"周二", "Wed":"周三", "Thu":"周四", "Fri":"周五", "Sat":"周六", "Sun":"周日",
  "Reload saved settings?":"重新加载已保存的设置？", "Discard your unsaved edits and review the latest saved plan?":"放弃未保存的修改，查看最新保存的计划？",
  "The current output device is unknown. Refresh this page before changing volume.":"当前播放设备未知，请刷新页面后再调整音量。",
  "Choose an output device, then save the plan.":"请选择播放设备，然后保存计划。",
  "Enter a plan name.":"请输入计划名称。",
  "Choose a playlist.":"请选择播放列表。",
  "Enter a start time in 24-hour format, such as 18:00.":"请输入 24 小时制的开始时间，例如 18:00。",
  "Use {min} to {max} whole minutes.":"时长应为 {min} 到 {max} 分钟，请填整数。",
  "Enter a whole number from {min} to {max}.":"请输入 {min} 到 {max} 之间的整数。",
  "Plan saved. Output updated; playback remains stopped after the progress reset.":"计划已保存，播放设备已更新；重置进度后保持停止播放。",
  "Plan saved. Output switched. Other playback settings apply to the next new session.":"计划已保存，播放设备已切换；其他播放规则从下次新熏听开始生效。",
  "Plan saved. Playback settings apply to the next new session.":"计划已保存，播放规则从下次新熏听开始生效。",
  "Save and reset progress?":"保存并重置进度？",
  "This clears this plan's saved track position, play count, and playlist round, and stops its current playback. You will start from the first track. This cannot be undone.":"这会清除本计划保存的音频位置、播放次数和整组轮数，并停止当前播放。之后将从第一篇开始。此操作无法撤销。",
  "Save and reset":"保存并重置", "Home Assistant could not send the request. Check the listening connection and try again.":"Home Assistant 未能发送请求，请检查熏听服务连接后重试。",
  "The listening service could not complete this request.":"熏听服务未能完成请求。",
  "The listening service has not confirmed this request. Check its status before trying again.":"熏听服务尚未确认此请求，请检查状态后再重试。",
  "Device list updated. Your selection is unchanged.":"设备列表已更新，当前选择已保留。",
  "Could not refresh devices. Your selection is unchanged. Try Refresh again.":"设备列表刷新失败，当前选择已保留，请重试刷新。",
  "Checking available devices…":"正在检查可用设备…", "No output device":"未选择播放设备", "Unavailable":"不可用",
  "Loading devices…":"正在加载设备…", "Choose an output device":"选择播放设备",
  "Current session: {device}. Save this plan to switch its output.":"本次熏听使用：{device}。保存计划后切换设备。",
  "Device list loads when this page opens. Refresh to check for changes.":"打开页面时加载设备列表，如有变化可手动刷新。",
  "Show all playlists":"显示全部播放列表", "Created by English Listening":"熏听创建", "Other playlists":"其他播放列表", "Current selection":"当前选择",
  "Untitled playlist":"未命名的播放列表", "Choose a playlist":"选择播放列表", "Selected playlist unavailable":"所选播放列表不可用",
  "Schedule disabled":"熏听已停用", "Plan completed":"计划已完成", "Scheduled session pending":"定时熏听待开始", "Not scheduled":"暂无安排",
  "Editing · 24-hour time":"编辑中 · 24 小时制", "Saved schedule: enabled":"已保存的熏听：已启用", "Saved schedule: disabled":"已保存的熏听：已停用",
  "Off":"关闭", "{count} min":"{count} 分钟", "Ready":"就绪", "Playing":"正在播放", "Paused":"已暂停", "Skipped today":"今天已跳过",
  "Session ended":"本次熏听已结束", "Completed":"已完成", "{current} of {total}":"{current} / {total}",
  "The track changed before the position was confirmed. Check the current track and try again.":"调整进度确认前音频已切换，请检查当前音频后重试。",
  "Track position unavailable":"音频进度不可用", "Volume unavailable":"音量不可用",
  "{played} of {target} · {remaining} remaining":"已听 {played} / 目标 {target} · 剩余 {remaining}",
  "Manual session · independent":"手动熏听 · 独立计时", "Manual session · shared target":"手动熏听 · 共用今日目标", "Current scheduled session":"本次定时熏听",
  "{remaining} remaining":"剩余 {remaining}", "No scheduled playback":"无熏听", "Next: {next}":"下次：{next}",
  "Saving…":"正在保存…", "Editing":"编辑中", "Waiting for confirmation…":"等待确认…", "Progress reset pending":"进度重置待保存",
  "Playlist change resets progress":"更换播放列表将重置进度", "Unsaved changes":"有未保存的修改", "Output switch pending":"设备切换待保存",
  "Keep current progress":"保留当前进度", "Manual playback counts toward today's remaining target. Learning progress is always shared.":"手动播放计入今日剩余目标，学习进度始终共用。",
  "Each new manual session uses today's configured duration. Resume keeps its remaining time. Learning progress is always shared.":"每次新手动熏听使用当天设定的时长，继续播放会保留剩余时间，学习进度始终共用。",
  "The listening service is unavailable. Reconnect before changing the plan or playback.":"熏听服务不可用，请恢复连接后再修改计划或控制播放。",
  "Unsaved edits are stored on this browser. Select Edit plan to review them.":"未保存的修改已保留在此浏览器中，可点击“编辑计划”查看。",
  "A pending selection is waiting for review. Select Edit plan to review and save it.":"有待确认的播放列表选择，请点击“编辑计划”查看并保存。",
  "Changes pending":"有待保存的修改", "Playlist change — reset required":"更换播放列表需要重置进度",
  "Saved for the next session":"已保存，将从下次新熏听开始生效",
  "Local receiver (this device)":"本机接收端（当前设备）", "Open local receiver":"打开本机接收端",
  "Connect and enable audio before saving this output.":"请先连接接收端并启用声音，再保存此播放设备。",
  "Enable audio on the receiver page, then return here.":"请在接收页启用声音，然后返回这里。",
  "Connected · not saved":"已连接 · 尚未保存", "Receiver connected.":"接收端已连接。",
  "Open the receiver to reconnect this device.":"打开接收端，重新连接当前设备。",
  "Open the receiver on {device}.":"请在 {device} 上打开接收端。",
  "New tab blocked. Select Open local receiver to try again.":"新标签页被拦截，请点击“打开本机接收端”重试。",
  "Could not verify this receiver. Try again.":"无法验证当前接收端，请重试。",
  "Connection timed out. Open the receiver and try again.":"连接超时，请打开接收端后重试。",
  "Allow browser storage to connect a local receiver.":"请允许浏览器存储，以连接本机接收端。",
  "Local receiver unavailable. Open it again before saving.":"本机接收端不可用，请重新打开后再保存。",
  "On the receiver page, select Enable audio. Keep that page open, then return here to save.":"请在接收页点击“启用声音”，保持该页打开，再返回这里保存计划。",
  "Receiver disconnected. Open it, enable audio and keep its page open before saving.":"接收端已断开。请打开接收页、启用声音，并保持该页打开，再保存计划。",
  "Checking the receiver before saving…":"正在验证接收端，完成后即可保存…",
  "Output selection pending":"播放设备待确认",
  "Select Enable audio in the receiver panel, then return here to save. Keep this control page open.":"请在接收面板点击“启用声音”，再返回这里保存。请保持熏听控制页打开。",
  "Library":"音频库", "Browse existing playlists, or upload audio files and ZIP collections.":"浏览现有播放列表，或上传音频文件和 ZIP 音频集。",
  "After adding audio, select its playlist in a plan and save.":"添加音频后，在计划中选择对应的播放列表并保存。",
  "Browse playlists / Add audio":"浏览播放列表 / 添加音频", "Could not open the library. Allow this page to open a new tab and try again.":"无法打开音频库，请允许本页打开新标签页后重试。",
};
const EL_LANGUAGE = value => /^zh(?:[-_]|$)/i.test(String(value || "")) ? "zh-Hans" : "en";
function elText(language, message, params = {}) {
  const template = language === "zh-Hans" ? EL_PLAN_ZH[message] || message : message;
  return String(template).replace(/\{(\w+)\}/g, (match, key) => params[key] ?? match);
}
function elMessage(language, descriptor, fallback = "") {
  if (descriptor && typeof descriptor === "object") {
    return descriptor.translations?.[language] || descriptor.fallback || fallback;
  }
  return elText(language, descriptor || fallback);
}

// The Library has its own origin. Exchange only display language, with both the
// registered window and exact origins checked; no HA tokens or user data cross.
const EL_LIBRARY_WINDOWS = new Map();
let EL_LIBRARY_LANGUAGE = "en";
function elPostLibrary(win, origin) {
  if (!win.closed) win.postMessage({type:"english-listening:locale",language:EL_LIBRARY_LANGUAGE}, origin);
}
function elLibraryLanguage(language) {
  if (language === EL_LIBRARY_LANGUAGE) return;
  EL_LIBRARY_LANGUAGE = language;
  for (const [win, origin] of EL_LIBRARY_WINDOWS) {
    if (win.closed) EL_LIBRARY_WINDOWS.delete(win); else elPostLibrary(win, origin);
  }
}
function elOpenLibrary(contentUrl, language) {
  const url = new URL(contentUrl, window.location.href);
  if (!["http:","https:"].includes(url.protocol)) return false;
  url.searchParams.set("language",language);
  const win = window.open(url.href,"english-listening-library");
  if (!win) return false;
  EL_LIBRARY_WINDOWS.set(win,url.origin); EL_LIBRARY_LANGUAGE=language; return true;
}
window.addEventListener("message",event=>{
  if (event.data?.type !== "english-listening:locale-request") return;
  const origin = EL_LIBRARY_WINDOWS.get(event.source);
  if (origin && event.origin === origin) elPostLibrary(event.source,origin);
});

class EnglishListeningPlanCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this._payload = null;
    this._outputOnly = false; this._editing = false;
    this._draft = null;
    this._baseRevision = null;
    this._pendingReset = false;
    this._pending = new Map();
    this._sliderChanges = new Map();
    this._offlineAttempts = new Map();
    this._saving = false;
    this._runtimePending = null;
    this._volumePending = null;
    this._volumeOptimistic = null;
    this._players = [];
    this._playersRequested = false;
    this._playersPending = null;
    this._playersMessage = "";
    this._playersError = false;
    this._receiverSelection = null; this._receiverEpoch = 0; this._editNonce = "";
    this._seekPreview = null;
    this._seekContext = null;
    this._seekTarget = null;
    this._seekPending = null;
    this._error = "";
    this._notice = "";
    this._sequence = 0;
    this._language = "en";
    this.shadowRoot.innerHTML = `
      <style>
        :host { display:block; min-width:0; color:var(--primary-text-color);
          --el-text:var(--primary-text-color); --el-muted:var(--secondary-text-color);
          --el-line:var(--divider-color,rgba(127,127,127,.2));
          --el-page:var(--primary-background-color); --el-surface:var(--card-background-color);
          --el-field:var(--secondary-background-color,var(--card-background-color));
          --el-accent:var(--primary-color); --el-on-accent:var(--text-primary-color,#fff);
          --el-soft:var(--secondary-background-color); --el-error:var(--error-color,#c62828);
          font:400 14px/1.45 var(--paper-font-body1_-_font-family,Roboto,Arial,sans-serif); }
        * { box-sizing:border-box; }
        [hidden] { display:none !important; }
        .layout { display:grid; gap:16px; min-width:0; }
        ha-card { display:block; min-width:0; padding:17px 18px; border-radius:12px;
          color:var(--el-text); background:var(--el-surface); box-shadow:none;
          border:1px solid var(--ha-card-border-color,var(--el-line)); }
        h1,h2,h3,p { margin:0; }
        h1 { font-size:22px; font-weight:500; letter-spacing:-.3px; overflow-wrap:anywhere; }
        h2 { font-size:16px; font-weight:500; }
        h3 { font-size:14px; font-weight:500; }
        .heading,.panel-head { display:flex; align-items:center; justify-content:space-between; gap:12px; }
        .heading { padding:2px 0; flex-wrap:wrap; }
        .heading-copy { min-width:0; flex:1 1 200px; }
        .heading-actions { display:flex; align-items:center; justify-content:flex-end; flex:0 0 auto; }
        .header-edit ha-icon { --mdc-icon-size:16px; width:16px; height:16px; flex:0 0 16px; }
        .panel-head { margin-bottom:14px; }
        .subtitle,.note,.field-label,dt { color:var(--el-muted); font-size:12px; }
        .subtitle { margin-top:3px; overflow-wrap:anywhere; }
        button,input,select,a { font:inherit; }
        button,a { -webkit-tap-highlight-color:transparent; }
        button:focus-visible,input:focus-visible,select:focus-visible,a:focus-visible,summary:focus-visible {
          outline:2px solid var(--el-accent); outline-offset:3px; }
        .button { display:inline-flex; align-items:center; justify-content:center; gap:6px;
          min-height:34px; padding:6px 12px; font-size:13px; white-space:nowrap;
          background:var(--el-surface); color:var(--el-text); border:1px solid var(--el-line);
          border-radius:6px; cursor:pointer; text-decoration:none; }
        .button.primary { background:var(--el-accent); color:var(--el-on-accent); border-color:transparent; }
        .button[data-play] { background:var(--el-play-fill,#087785); color:white; }
        .button[data-pause] { background:var(--el-pause-fill,#925318); color:white; }
        .button.quiet { background:transparent; border-color:transparent; color:var(--el-muted); }
        .button.danger { color:var(--el-error); }
        .button.primary.danger { background:var(--el-error); color:var(--el-on-accent); }
        .button.undo { background:var(--el-soft); color:var(--el-accent); }
        .button:disabled { opacity:.45; cursor:default; }
        .header-edit { width:104px; height:38px;
          min-height:38px; border-radius:7px; }
        .header-edit-state { width:104px; height:38px;
          justify-content:center; border-radius:7px; }
        /* Keep the label's intrinsic size while a delayed overlay shows progress. */
        .button.is-pending { position:relative; opacity:.75;
          animation:el-pending-label 0s linear .25s forwards; }
        .button.is-pending::after { content:""; position:absolute; left:50%; top:50%;
          width:14px; height:14px; margin:-7px; box-sizing:border-box;
          border:2px solid var(--el-accent); border-right-color:transparent;
          border-radius:50%; opacity:0;
          animation:el-pending-show 0s linear .25s forwards,el-pending-spin .8s linear .25s infinite; }
        .button.primary.is-pending::after { border-color:var(--el-on-accent); border-right-color:transparent; }
        .button.waiting-output:disabled { opacity:1; cursor:progress; }
        .button.waiting-output::before { content:""; display:inline-block; width:.8em; height:.8em;
          margin-right:.5em; vertical-align:middle; border:2px solid currentColor;
          border-right-color:transparent; border-radius:50%; }
        @media (prefers-reduced-motion:no-preference) {
          .button.waiting-output::before { animation:el-pending-spin .8s linear infinite; }
        }
        @keyframes el-pending-label { to { color:transparent; } }
        @keyframes el-pending-show { to { opacity:1; } }
        @keyframes el-pending-spin { to { transform:rotate(360deg); } }
        @media(prefers-reduced-motion:reduce) {
          .button.is-pending::after { animation:el-pending-show 0s linear .25s forwards; }
        }
        a[aria-disabled="true"] { color:var(--el-muted); pointer-events:none; }
        .badge { display:inline-flex; align-items:center; padding:3px 8px; border-radius:5px;
          font-size:12px; color:var(--el-muted); background:var(--el-page); white-space:nowrap; }
        .badge.active { color:var(--el-accent); background:var(--el-soft); }
        .playback-main { display:grid; grid-template-columns:minmax(0,1fr) 300px;
          gap:20px; align-items:center; }
        .track { grid-column:1; grid-row:1; min-width:0; }
        .track-title { font-size:18px; font-weight:500; overflow-wrap:anywhere; }
        .actions { display:flex; align-items:center; gap:9px; flex-wrap:wrap; }
        .playback-main>.actions { grid-column:2; grid-row:1; min-height:38px; }
        .output-warning { flex-basis:100%; font-weight:600; color:var(--el-text); overflow-wrap:anywhere; }
        .playback-main>.actions.has-warning { padding:12px; border-radius:8px; border-inline-start:4px solid #c58321;
          background:color-mix(in srgb,#dc9c32 15%,var(--el-surface)); }
        .playback-main>.actions.has-warning p { flex-basis:100%; }
        .compact .has-warning .button.primary { width:100%; min-height:44px; justify-content:center; }
        .position-control { grid-column:1; grid-row:2; min-width:0; }
        .volume-control { grid-column:2; grid-row:2; min-width:0; }
        .position,.volume { display:flex; justify-content:space-between; align-items:baseline; gap:12px;
          color:var(--el-muted); font-size:12px; font-variant-numeric:tabular-nums; }
        .position-value { white-space:nowrap; min-width:91px; text-align:right; }
        .position-value.preview { color:var(--el-accent); }
        input.range { --range-ratio:0; --range-thumb-size:15px;
          --range-fill:calc(var(--range-thumb-size) / 2 + (100% - var(--range-thumb-size)) * var(--range-ratio));
          appearance:none; -webkit-appearance:none;
          display:block; width:100%; min-width:0; height:32px; margin:3px 0 0; padding:0; border:0;
          background:transparent; accent-color:var(--el-accent); }
        input.range::-webkit-slider-runnable-track { height:5px; border-radius:5px;
          background:linear-gradient(to right,var(--el-accent) 0 var(--range-fill),var(--el-line) var(--range-fill) 100%); }
        input.range::-webkit-slider-thumb { appearance:none; -webkit-appearance:none;
          height:var(--range-thumb-size); width:var(--range-thumb-size);
          margin-top:calc((5px - var(--range-thumb-size)) / 2); border:0; border-radius:50%; background:var(--el-accent); }
        input.range::-moz-range-track { height:5px; border:0; border-radius:5px; background:var(--el-line); }
        input.range::-moz-range-progress { height:5px; border-radius:5px; background:var(--el-accent); }
        input.range::-moz-range-thumb { width:var(--range-thumb-size); height:var(--range-thumb-size);
          border:0; border-radius:50%; background:var(--el-accent); }
        output { min-width:35px; text-align:right; font-size:12px; color:var(--el-muted); font-variant-numeric:tabular-nums; }
        .time-status { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px 20px;
          margin-top:17px; padding-top:13px; border-top:1px solid var(--el-line); }
        .time-value { margin-top:4px; font-size:13px; font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
        .learning { margin-top:17px; padding-top:14px; border-top:1px solid var(--el-line); }
        .learning h3 { margin-bottom:11px; }
        .learning-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:16px; margin:0; }
        dt { margin:0 0 5px; }
        dd { margin:0; overflow-wrap:anywhere; }
        .learning-grid dd { font-size:16px; font-variant-numeric:tabular-nums; }
        .runtime-meta { display:grid; grid-template-columns:100px minmax(0,1fr); gap:7px 12px;
          margin:15px 0 0; padding-top:12px; border-top:1px solid var(--el-line); font-size:12px; }
        .runtime-meta dt { margin:0; }
        .week-info { display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); gap:12px; }
        .day-info { display:grid; gap:4px; text-align:center; padding:3px 0; font-variant-numeric:tabular-nums; }
        .day-name,.day-duration { color:var(--el-muted); font-size:12px; }
        .day-time { font-size:17px; }
        .day-duration { min-height:18px; }
        .day-info.off .day-time { color:var(--el-muted); font-size:14px; }
        .summary { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:18px 24px; margin:0; }
        .estimate { margin-top:16px; padding-top:14px; border-top:1px solid var(--el-line); }
        .estimate .summary { grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; }
        .compact .estimate .summary { grid-template-columns:repeat(2,minmax(0,1fr)); }
        .estimate progress { display:block; width:100%; height:6px; margin-top:6px; accent-color:var(--el-accent); }
        .summary>div { min-width:0; }
        [data-output-only]>.form,[data-output-only]>.advanced,[data-output-only]>.edit-footer>div:first-child { display:none; }
        [data-output-only] .edit-footer { justify-content:flex-end; margin:0 0 18px; padding:0 0 14px; border:0; border-bottom:1px solid var(--el-line); }
        [data-output-only] .output-feedback { min-height:0; }
        .compact [data-output-only] .output-control { grid-template-columns:minmax(0,1fr) auto; }
        .compact [data-output-only] .edit-footer button { flex:1; justify-content:center; }
        .compact .output-read { flex-wrap:wrap; }
        .compact .output-name { flex-basis:calc(100% - 30px); }
        .compact .output-read .output-status { margin-left:0; margin-right:auto; align-self:center; }
        .output-setting { margin-bottom:17px; }
        .output-label { display:block; color:var(--el-muted); font-size:12px; margin-bottom:5px; }
        .output-read { display:flex; align-items:center; gap:8px; min-height:36px; }
        .output-read ha-icon { --mdc-icon-size:16px; width:16px; height:16px; flex:0 0 16px; }
        .output-name { min-width:0; overflow-wrap:anywhere; font-size:13px; }
        .output-status { display:inline-flex; align-items:center; gap:5px; margin-left:auto;
          color:var(--el-muted); font-size:12px; white-space:nowrap; }
        .output-dot { width:6px; height:6px; border-radius:50%; background:var(--el-muted); }
        .output-status.online .output-dot { background:var(--success-color,#18764e); }
        .output-control { display:flex; align-items:center; gap:8px; min-width:0; }
        .offline-filter { display:inline-flex; align-items:center; gap:6px; min-height:32px; color:var(--el-muted); cursor:pointer; }
        .offline-filter input { accent-color:var(--el-accent); }
        .output-control select { flex:1; }
        .output-control .button { flex:0 0 auto; min-height:36px; }
        .output-control ha-icon { --mdc-icon-size:16px; width:16px; height:16px; }
        .output-help { margin-top:5px; }
        .output-feedback { min-height:36px; margin-top:4px; color:var(--el-muted);
          font-size:12px; overflow-wrap:anywhere; }
        .field-error { margin:4px 0; color:var(--el-error); font-weight:600; }
        .output-feedback.error { color:var(--el-error); }
        .receiver-action { display:flex; align-items:center; flex-wrap:wrap; gap:8px 14px; min-height:40px; margin-top:4px; }
        .receiver-action .help { flex:1 1 180px; min-width:0; min-height:34px; display:flex; align-items:center; overflow-wrap:anywhere; }
        .receiver-action .help.error { color:var(--el-error); }
        .receiver-action .button { flex:0 0 auto; }

        .form { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px 16px; }
        .field { display:grid; gap:5px; min-width:0; color:var(--el-muted); font-size:12px; align-content:start; }
        input:not([type="checkbox"]):not([type="range"]),select {
          width:100%; min-width:0; height:36px; padding:6px 9px; border:1px solid var(--el-line);
          border-radius:6px; background:var(--el-field); color:var(--el-text); font-size:14px; }
        .layout :is(input,select)[aria-invalid="true"] {
          border-color:var(--el-error); box-shadow:inset 0 0 0 1px var(--el-error);
          background-color:color-mix(in srgb,var(--el-field,transparent) 88%,var(--el-error));
          outline-color:var(--el-error); }
        input:disabled,select:disabled { opacity:.45; }
        .check { display:flex; align-items:center; gap:10px; color:var(--el-text); min-height:36px; font-size:14px; }
        .toggle { display:inline-flex; align-items:center; justify-content:center; width:42px; min-height:32px;
          position:relative; cursor:pointer; flex:0 0 auto; }
        .toggle input { position:absolute; inset:0; margin:0; width:100%; height:100%; opacity:0; cursor:inherit; }
        .toggle-track { pointer-events:none; width:30px; height:18px; border-radius:20px;
          background:var(--switch-unchecked-track-color,var(--disabled-text-color,#999)); opacity:.65; }
        .toggle-track:after { content:""; display:block; width:14px; height:14px; margin:2px;
          border-radius:50%; background:var(--switch-unchecked-button-color,var(--el-surface)); }
        .toggle input:checked+.toggle-track { background:var(--switch-checked-track-color,var(--el-accent)); opacity:1; }
        .toggle input:checked+.toggle-track:after { transform:translateX(12px); background:var(--switch-checked-button-color,var(--el-on-accent)); }
        .toggle input:focus-visible+.toggle-track { outline:2px solid var(--el-accent); outline-offset:3px; }
        .toggle input:disabled { cursor:default; }
        .toggle input:disabled+.toggle-track { opacity:.35; }
        .help { font-size:11px; color:var(--el-muted); line-height:1.45; }
        .schedule-banner { display:grid; grid-template-columns:22px minmax(0,1fr) auto; gap:12px; align-items:start;
          --el-schedule-surface:var(--card-background-color,var(--ha-card-background,#fff));
          padding:14px; margin-bottom:18px; border:1px solid var(--el-line); border-radius:8px;
          background:var(--el-schedule-surface); background:color-mix(in srgb,var(--el-schedule-surface) 88%,#d89422);
          border-color:color-mix(in srgb,var(--el-line) 52%,#b7812a); }
        .schedule-banner[data-state="on"],.schedule-banner[data-state="pending-on"] { background:color-mix(in srgb,var(--el-schedule-surface) 88%,#1595a4);
          border-color:color-mix(in srgb,var(--el-line) 52%,#1595a4); }
        .schedule-banner-icon { --mdc-icon-size:22px; width:22px; height:22px; margin-top:1px; color:#b47c20; }
        .schedule-banner[data-state="on"] .schedule-banner-icon,.schedule-banner[data-state="pending-on"] .schedule-banner-icon { color:var(--el-accent); }
        .schedule-banner-copy { min-width:0; }
        .schedule-banner h3 { font-size:14px; line-height:1.4; font-weight:600; }
        .schedule-banner p { margin-top:5px; font-size:12px; line-height:1.5; overflow-wrap:anywhere; }
        .schedule-editor { align-self:center; }
        .schedule-action { min-height:36px; background:var(--el-schedule-surface); }
        .schedule-table-head { display:flex; justify-content:space-between; align-items:baseline; gap:10px;
          margin-bottom:12px; color:var(--el-muted); font-size:12px; }
        .schedule-table-head [data-schedule-summary] { text-align:right; font-size:11px; }
        .week-panel[data-schedule-preview="off"] .toggle input:checked+.toggle-track {
          background:var(--disabled-text-color,#8995a1); opacity:.8; }
        .edit-week { display:grid; grid-template-columns:84px repeat(7,minmax(0,1fr)); gap:9px 12px; align-items:center; }
        .week-label,.edit-day { color:var(--el-muted); font-size:12px; }
        .edit-day { text-align:center; }
        .week-cell { min-width:0; display:flex; align-items:center; justify-content:center; }
        .week-cell input:not([type="checkbox"]) { height:32px; padding:4px; text-align:center;
          font-size:13px; font-variant-numeric:tabular-nums; }
        .mobile-head { display:none; }
        .advanced { margin-top:18px; padding-top:14px; border-top:1px solid var(--el-line); color:var(--el-muted); font-size:12px; }
        summary { cursor:pointer; }
        .advanced-body { display:grid; gap:10px; padding-top:12px; }
        .advanced-body .button { justify-self:start; }
        .reset-notice { font-size:12px; color:var(--el-error); }
        .edit-footer { display:flex; justify-content:space-between; align-items:center; gap:14px;
          margin-top:17px; padding-top:14px; border-top:1px solid var(--el-line); }
        .save-state { font-size:12px; }
        .edit-footer .note { font-size:11px; margin-top:2px; }
        .message { padding:10px 12px; border-radius:6px; background:var(--el-soft);
          color:var(--el-muted); font-size:12px; overflow-wrap:anywhere; }
        .message.error { color:var(--el-error); }
        .conflict { margin:0 0 12px; display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px; }
        dialog { background:var(--el-surface); color:var(--el-text); border:1px solid var(--el-line);
          border-radius:12px; padding:22px; max-width:min(420px,calc(100% - 28px)); }
        .track-picker { flex:none; margin-inline-start:auto; color:var(--el-accent); font-weight:600; border-radius:9px; }
        .track-picker svg { flex:none; width:18px; height:18px; }
        .track-picker:not(:disabled):hover,.track-option:enabled:hover { background:var(--wash,var(--el-soft)); }
        .track-dialog[open] { display:flex; flex-direction:column; width:480px; max-width:calc(100% - 28px);
          max-height:min(78vh,640px); max-height:min(80dvh,640px); padding:0; border-radius:18px; overflow:hidden; }
        .track-dialog-head { padding:18px 20px 12px; display:flex; align-items:start; gap:10px; }
        .track-dialog-head>div { min-width:0; flex:1; }
        .track-dialog-head h2 { font-size:21px; font-weight:700; }
        .track-dialog-head p { margin-top:3px; white-space:nowrap; text-overflow:ellipsis; overflow:hidden; color:var(--el-muted); }
        .track-dialog .track-close { padding:0; width:38px; height:38px; border-radius:50%; font-size:23px; }
        .track-dialog.searchable[open] { height:min(78dvh,640px); }
        .track-dialog.searchable .track-hint { margin-top:auto; }
        .track-dialog input[type="search"] { margin:0 20px 10px; width:calc(100% - 40px); min-height:40px; font-size:16px; flex-shrink:0;
          border:1px solid var(--el-line); border-radius:9px; background:var(--el-field); color:var(--el-text); padding:7px 12px; }
        .track-options { overflow:auto; min-height:0; overscroll-behavior:contain; padding:6px 10px; border-top:1px solid var(--el-line); }
        .track-option { border:0; border-radius:10px; background:transparent; color:inherit; display:grid;
          grid-template-columns:2.2em minmax(0,1fr) auto; width:100%; min-height:50px; gap:10px; padding:9px 10px 9px 2px;
          align-items:center; text-align:start; font-size:15px; font-weight:550; cursor:pointer; }
        .track-option small { font-size:13px; font-variant-numeric:tabular-nums; font-weight:400; color:var(--el-muted); }
        .track-option small:first-child { text-align:center; }
        .track-option span { overflow-wrap:anywhere; }
        .track-option[aria-current] { background:var(--wash,var(--el-soft)); color:var(--el-accent); font-weight:700; cursor:default; opacity:1; }
        .track-option[aria-current] small { color:inherit; }
        .track-option b { font-size:12px; margin-inline-start:8px; display:inline-block; }
        .track-empty { padding:16px 20px; color:var(--el-muted); }
        .track-hint { padding:12px 20px; border-top:1px solid var(--el-line); color:var(--el-muted); font-size:13px; }
        @media(max-width:520px) {
          .track-dialog[open] { max-height:85dvh; }
          .track-picker.button { padding:6px 9px; min-height:42px; gap:4px; }
        }
        dialog::backdrop { background:rgba(0,0,0,.4); }
        .dialog-text { margin-top:12px; font-size:14px; color:var(--el-muted); }
        .dialog-actions { display:flex; flex-wrap:wrap; justify-content:flex-end; gap:9px; margin-top:20px; }
        .compact .heading { align-items:flex-start; }
        .compact .heading-copy { flex-basis:150px; }
        .compact .header-edit,.compact .header-edit-state { height:44px; }
        .compact ha-card { padding:15px 14px; }
        .compact .playback-main { grid-template-columns:1fr; gap:18px; }
        .compact .playback-main>.actions { grid-column:1; grid-row:3; }
        .compact .volume-control { grid-column:1; grid-row:4; }
        .compact input.range { height:44px; --range-thumb-size:17px; }
        .compact .learning-grid { gap:8px; }
        .compact .learning-grid dd { font-size:15px; }
        .compact .runtime-meta { grid-template-columns:89px minmax(0,1fr); gap:8px 10px; }
        .compact .week-info { grid-template-columns:1fr; gap:0; }
        .compact .day-info { grid-template-columns:44px 1fr auto; align-items:center; text-align:left; min-height:31px; gap:12px; }
        .compact .day-time { font-size:14px; }
        .compact .summary { grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px 18px; }
        .compact .output-control { display:grid; grid-template-columns:minmax(0,1fr); gap:8px; }
        .compact .output-control .button { justify-self:start; }
        .compact .output-read { align-items:flex-start; }
        .compact .output-read ha-icon,.compact .output-status { margin-top:3px; }
        .compact .output-feedback { min-height:54px; }
        .compact .schedule-banner { grid-template-columns:22px minmax(0,1fr); gap:10px; padding:12px; }
        .compact .schedule-editor { grid-column:2; justify-self:start; }
        .compact .schedule-table-head { align-items:flex-start; flex-wrap:wrap; }
        .compact .schedule-table-head [data-schedule-summary] { text-align:left; }
        .compact .form { grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px 12px; }
        .compact .field-wide { grid-column:1/-1; }
        .compact .edit-week { grid-template-columns:36px 34px minmax(70px,1fr) minmax(50px,1fr); gap:0 8px; }
        .compact .mobile-head { display:block; font-size:11px; color:var(--el-muted); text-align:center; padding-bottom:7px; }
        .compact .week-label,.compact .week-spacer { display:none; }
        .edit-week .field-error { grid-column:1/-1; }
        .compact .edit-week .field-error { grid-row:calc(var(--day-row) * 2 - 1); }
        .compact .edit-day,.compact .week-cell { grid-row:calc(var(--day-row) * 2 - 2); min-height:44px; }
        .compact .edit-day { grid-column:1; display:flex; align-items:center; text-align:left; }
        .compact .on-cell { grid-column:2; }
        .compact .time-cell { grid-column:3; }
        .compact .min-cell { grid-column:4; }
        .compact input:not([type="checkbox"]):not([type="range"]),.compact select { font-size:16px; height:44px; }
        .compact .week-cell input:not([type="checkbox"]) { height:36px; font-size:16px; }
        .compact .button { min-height:44px; }
        @media (max-width:360px) {
          .compact .playback-main>.actions { gap:6px }
          .compact .playback-main>.actions .button { padding-inline:7px }
        }
        .compact .time-status { grid-template-columns:1fr; gap:10px; }
        .compact .edit-footer { align-items:stretch; flex-direction:column; gap:12px; }
        .compact .edit-footer .actions { justify-content:flex-end; }
        @media(pointer:coarse) {
          .button,.toggle,.check,.week-cell { min-height:44px; }
          input.range { min-height:44px; }
          .header-edit,.header-edit-state { height:44px; }
          input:not([type="checkbox"]):not([type="range"]),select { font-size:16px; }
        }
        .voice-settings { grid-column:1; display:grid; grid-template-columns:fit-content(33%) minmax(0,1fr); gap:5px 12px; }
        .voice-settings > .field { grid-row:1 / span 3; grid-template-rows:subgrid; }
        .voice-settings .toggle { justify-content:flex-start; min-height:36px; }
        .compact .voice-settings { grid-column:1/-1; }
        .compact .voice-settings .toggle { min-height:44px; }
        :host([archived]) :is([data-edit],[data-change-device],[data-receiver-read],[data-estimate],[data-play],[data-pause],[data-skip-track],[data-skip],.volume-control),
        :host([archived]) :is([data-output-status],[data-output-session],[data-schedule-banner],[data-schedule-summary]) { display:none !important }
        :host([creating]) :is([data-playback-panel],[data-advanced]) { display:none !important }
        .detail-only { display:none }
        :host([cuckoo-detail]) { font-family:inherit; --el-on-accent:var(--paper); --ha-card-border-color:var(--line) }
        :host([cuckoo-detail][plan-paused]) .heading {
          color:var(--pause-title); --el-muted:var(--pause-muted);
          background:var(--pause-bg); border:1px solid var(--pause-border); border-radius:16px; padding:18px;
        }
        :host([cuckoo-detail][plan-paused]) [data-detail-cover] { filter:grayscale(.96); opacity:.75 }
        :host([cuckoo-detail]) .heading-actions { flex-wrap:wrap; max-width:100%; gap:8px }
        :host([cuckoo-detail]) .compact .heading-actions { width:100% }
        :host([cuckoo-detail][plan-paused]) .compact .heading { padding:14px }
        :host([cuckoo-detail]) .detail-only { display:block }
        :host([cuckoo-detail]) .original-title { display:none }
        :host([cuckoo-detail]) h1 { font-size:clamp(29px,4vw,42px); font-weight:700; letter-spacing:-.04em }
        :host([cuckoo-detail]) h2 { font-size:19px; font-weight:650 }
        :host([cuckoo-detail]) ha-card { padding:20px; border-radius:16px }
        :host([cuckoo-detail]) [data-playback-panel] { display:grid; grid-template-columns:minmax(0,1.55fr) minmax(0,1fr); gap:16px; background:none; padding:0; border:0 }
        :host([cuckoo-detail]) .audio-pane,:host([cuckoo-detail]) .progress-pane { min-width:0; border:1px solid var(--line); border-radius:16px; padding:20px; background:var(--paper) }
        :host([cuckoo-detail]) .audio-pane { background:linear-gradient(125deg,var(--wash),var(--paper) 74%) }
        :host([cuckoo-detail]) .playback-main { display:flex; flex-direction:column; align-items:stretch; gap:12px }
        :host([cuckoo-detail]) .playback-main>.actions { min-height:0 }
        :host([cuckoo-detail]) .track { display:flex; align-items:center; gap:12px }
        :host([cuckoo-detail]) .track p { margin:0 }
        :host([cuckoo-detail]) .track-title { font-size:21px; font-weight:650 }
        :host([cuckoo-detail]) .track-art { display:grid; place-items:center; flex:0 0 56px; height:56px; border-radius:9px; overflow:hidden; background:var(--wash); color:var(--primary-color); font:32px/1 Georgia,"Apple Symbols",serif }
        @media(max-width:520px) {
          :host([cuckoo-detail]) .track:has(.track-picker:not([hidden])) {
            display:grid; grid-template-columns:56px minmax(0,1fr) auto; gap:2px 10px;
          }
          .track:has(.track-picker:not([hidden])) .track-art { grid-row:1 / 4; }
          .track:has(.track-picker:not([hidden])) .track-copy { display:contents; }
          .track:has(.track-picker:not([hidden])) .track-title { grid-column:2 / 4; font-size:18px; }
          .track-picker { grid-column:3; grid-row:2 / 4; }
        }
        .track-art > * { grid-area:1 / 1 }
        .track-art img { width:56px; height:56px; object-fit:cover }
        .track-copy { min-width:0 }
        :host([cuckoo-detail]) .volume-control { border-top:1px solid var(--line); padding-top:9px }
        :host([cuckoo-detail]) [data-play] { background:var(--el-accent); color:var(--paper) }
        :host([cuckoo-detail][plan-paused]) [data-play] {
          background:transparent; color:var(--pause-text); border-color:var(--pause-outline);
          --el-on-accent:var(--pause-text);
        }
        :host([cuckoo-detail][plan-paused]) [data-play]:enabled:hover { background:var(--pause-hover) }
        :host([cuckoo-detail]) [data-pause] { background:var(--wash); color:var(--primary-text-color); border-color:var(--hill) }
        :host([cuckoo-detail]) .progress-pane .time-status { grid-template-columns:1fr; margin:12px 0 0; padding:0; border:0 }
        :host([cuckoo-detail]) [data-daily-bar] { width:100%; height:6px; margin-top:8px; accent-color:var(--el-accent) }
        :host([cuckoo-detail]) [data-daily-time] { font-size:16px; font-weight:600 }
        :host([cuckoo-detail]) .schedule-banner:is([data-state="on"],[data-state="pending-on"]) { background:var(--wash); border-color:var(--hill) }
        :host([cuckoo-detail]) .day-info { padding:8px; border-radius:9px; background:var(--canvas) }
        :host([cuckoo-detail]) .compact [data-playback-panel] { grid-template-columns:1fr; gap:12px }
        :host([cuckoo-detail]) .compact .week-info { gap:4px }
        :host([cuckoo-detail]) .compact .audio-pane,:host([cuckoo-detail]) .compact .progress-pane,:host([cuckoo-detail]) .compact ha-card:not([data-playback-panel]) { padding:15px }
      </style>
      <div class="layout">
        <header class="heading">
          <cq-plan-cover data-detail-cover hidden></cq-plan-cover>
          <div class="heading-copy"><h1 data-title>Listening plan</h1><p class="subtitle" data-subtitle>Connecting to the listening service…</p><slot name="schedule"></slot></div>
          <div class="heading-actions">
            <slot name="plan-actions" data-plan-controls hidden></slot>
            <button class="button header-edit" data-edit><ha-icon icon="mdi:pencil-outline" aria-hidden="true"></ha-icon>Edit plan</button>
            <span class="badge active header-edit-state" data-editing hidden>Editing plan</span>
          </div>
        </header>
        <div class="message" data-notice role="status" aria-live="polite" hidden></div>
        <div class="message error" data-error role="alert" hidden></div>
        <ha-card data-playback-panel aria-label="Playback and progress">
          <div class="audio-pane"><div class="panel-head"><h2 class="original-title">Playback and progress</h2><h2 class="detail-only">Playback controls</h2><span class="badge" data-play-state role="status">Connecting</span></div>
          <div class="playback-main">
            <div class="track"><span class="detail-only track-art" data-track-art hidden aria-hidden="true"><span>♫</span></span><div class="track-copy"><p class="track-title" data-track>No track started</p><p class="subtitle" data-track-playlist></p><p class="subtitle detail-only" data-track-device></p></div>
              <button class="button track-picker" data-choose-track hidden aria-haspopup="dialog" aria-controls="el-track-list">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5h18M3 11h10M3 17h8M17 14l5 3-5 3z"/></svg>
                <span>Tracks</span></button>
            </div>
            <div class="position-control"><div class="position"><label for="el-track-position">Track position</label><span class="position-value" data-position>—</span></div><input class="range" id="el-track-position" type="range" min="0" max="1" step="1" value="0" aria-label="Track position" data-seek disabled></div>
            <div class="actions" aria-label="Playback actions"><strong class="output-warning" data-play-warning role="status" hidden></strong><p data-play-help hidden></p><button class="button primary" data-play hidden>Listen now</button><button class="button primary" data-play-receiver hidden>Open local receiver</button><button class="button" data-play-dismiss hidden>Dismiss</button><button class="button primary" data-pause hidden>Pause</button><button class="button" data-skip-track hidden>Skip track</button><button class="button quiet" data-skip hidden>Skip today</button></div>
            <div class="volume-control"><div class="volume"><label for="el-player-volume">Volume</label><output data-volume-value>—</output></div><input class="range" id="el-player-volume" type="range" min="0" max="100" step="1" aria-label="Player volume" data-volume disabled></div>
          </div>
          </div><div class="progress-pane"><h2 class="detail-only">Listening progress</h2>
          <div class="time-status"><div><p class="field-label">Today's listening goal</p><p class="time-value" data-daily-time>—</p><progress class="detail-only" data-daily-bar aria-label="Today's listening goal" hidden></progress></div><div data-session-block hidden><p class="field-label" data-session-kind>Current session</p><p class="time-value" data-session-time>—</p></div></div>
          <section class="learning" aria-label="Learning progress"><h3>Learning progress</h3><dl class="learning-grid"><div><dt>Track</dt><dd data-learning-track>Not started</dd></div><div><dt>Play</dt><dd data-learning-play>—</dd></div><div><dt>Playlist round</dt><dd data-learning-round>—</dd></div></dl></section>
          <dl class="runtime-meta"><dt>Next session</dt><dd data-next>—</dd><dt>Last operation</dt><dd data-operation>—</dd></dl></div>
        </ha-card>
        <ha-card class="week-panel" data-week-panel aria-label="Weekly schedule"><div class="panel-head"><h2>Weekly schedule</h2><span class="note" data-week-note>24-hour time</span></div>
          <div class="schedule-banner" data-schedule-banner data-state="off" role="status" aria-live="polite" hidden>
            <ha-icon class="schedule-banner-icon" data-schedule-banner-icon icon="mdi:calendar-remove-outline" aria-hidden="true"></ha-icon>
            <div class="schedule-banner-copy"><h3 data-schedule-title>Scheduled playback is disabled</h3><p id="el-schedule-help" data-schedule-description>Scheduled playback is off. Listen now remains available.</p></div>
            <div class="schedule-editor" data-schedule-editor hidden>
              <input type="checkbox" name="enabled" data-schedule-enabled-input hidden aria-hidden="true" tabindex="-1">
              <button class="button schedule-action" data-schedule-toggle aria-describedby="el-schedule-help">Enable schedule</button>
            </div>
          </div>
          <div class="schedule-table-head" data-schedule-table-head hidden><span>Weekly times</span><span data-schedule-summary></span></div>
          <div class="week-info" data-week-info></div><div class="edit-week" data-week-editor hidden></div>
          <section class="estimate" data-estimate hidden>
            <div class="panel-head"><h3>Plan estimate</h3><span class="note" data-estimate-preview hidden>Editing preview</span></div>
            <p class="help" data-estimate-message role="status"></p>
            <dl class="summary" data-estimate-values hidden>
              <div><dt>Total listening time</dt><dd data-estimate-total></dd></div>
              <div><dt>Content progress</dt><dd data-estimate-done></dd><progress max="100" aria-label="Content progress"></progress></div>
              <div><dt>Remaining listening</dt><dd data-estimate-left></dd></div>
              <div><dt>Estimated finish</dt><dd data-estimate-finish></dd></div>
            </dl>
          </section>
        </ha-card>
        <ha-card aria-label="Plan settings"><div class="panel-head"><h2>Plan settings</h2><span class="note" data-settings-state>Saved</span></div>
          <div class="output-setting" data-output-summary>
            <p class="output-label" data-output-label>Output device</p>
            <div class="output-read"><ha-icon icon="mdi:speaker" aria-hidden="true"></ha-icon><span class="output-name" data-output-name>—</span><span class="output-status" data-output-status><span class="output-dot" aria-hidden="true"></span><span data-output-availability>Unknown</span></span><button class="button" data-change-device>Change device</button></div>
            <p class="help output-help" data-output-session hidden></p>
            <div class="receiver-action" data-receiver-read hidden><p class="help" data-receiver-read-status role="status" aria-live="polite"></p><button class="button" data-open-receiver-read hidden><ha-icon icon="mdi:speaker" aria-hidden="true"></ha-icon>Open local receiver</button></div>
          </div>
          <div data-editor hidden>
            <div class="message conflict" data-conflict hidden><span>Saved settings changed elsewhere. Reload to edit the latest plan.</span><button class="button" data-reload>Reload saved plan</button></div>
            <div class="output-setting">
              <label class="output-label" for="el-output-device">Output device</label>
              <div class="output-control"><select id="el-output-device" name="player_id" aria-describedby="el-output-help el-output-feedback" required></select><button class="button" data-refresh-players><ha-icon icon="mdi:refresh" aria-hidden="true"></ha-icon>Refresh</button></div>
              <label class="offline-filter" data-offline-filter hidden><input type="checkbox" data-show-offline aria-controls="el-output-device"><span>Show offline devices</span></label>
              <p class="help output-help" id="el-output-help">Save switches output now. Playing continues from the same position; paused playback stays paused.</p>
              <p class="output-feedback" id="el-output-feedback" data-output-feedback role="status" aria-live="polite"></p>
              <div class="receiver-action" data-receiver-edit hidden><p class="help" data-receiver-edit-status role="status" aria-live="polite"></p><button class="button" data-open-receiver-edit><ha-icon icon="mdi:speaker" aria-hidden="true"></ha-icon>Open local receiver</button></div>
            </div>
            <div class="form">
              <label class="field field-wide">Plan name<input name="name" required maxlength="64" autocomplete="off"></label>
              <div class="field field-wide">
                <label for="el-playlist">Playlist</label><select id="el-playlist" name="playlist_uri" required></select>
                <label class="offline-filter" data-playlist-filter hidden><input type="checkbox" data-show-all-playlists aria-controls="el-playlist"><span>Show all playlists</span></label>
              </div>
              <label class="field">Plays per track<input type="number" name="track_repeats" min="1" max="20" step="1" required><span class="help">Total plays of each track per round.</span></label>
              <label class="field">Playlist rounds<input type="number" name="group_rounds" min="1" max="100" step="1" required><span class="help">Full passes through the playlist, across days.</span></label>
              <label class="field field-wide">Resume behavior<select name="resume"><option value="position">Continue from saved position</option><option value="restart_track">Restart current track</option></select></label>
              <label class="field field-wide">Manual listening<select name="manual_time_mode"><option value="separate">Separate from daily target</option><option value="shared">Count toward daily target</option></select><span class="help" data-manual-help>Learning progress is always shared.</span></label>
              <div class="voice-settings"><label class="field">Voice announcements<span class="toggle"><input type="checkbox" role="switch" name="announcements"><span class="toggle-track"></span></span></label>
              <label class="field">Announcement language<select name="announcement_language"><option value="page">Follow page language</option><option value="zh">Chinese</option><option value="en">English voice</option></select><span class="help" data-voice-help>Use the page language when this plan is saved.</span></label></div>
            </div>
            <cq-cover-picker hidden></cq-cover-picker>
            <details class="advanced" data-advanced><summary>Advanced</summary><div class="advanced-body"><p>Start this plan from the first track, play, and playlist round.</p><button class="button danger" data-reset>Reset learning progress…</button><p class="reset-notice" data-reset-notice role="status" hidden>Progress will reset only after you save and confirm.</p></div></details>
            <p class="output-feedback error" data-output-save-error role="alert" hidden></p>
            <footer class="edit-footer"><button class="button danger" data-cancel-plan hidden>Cancel plan</button><div><p class="save-state" data-dirty>No changes yet</p><p class="note">Includes settings and weekly schedule</p></div><div class="actions"><button class="button" data-cancel>Cancel</button><button class="button primary" data-save disabled>Save plan</button></div></footer>
          </div>
          <dl class="summary" data-summary></dl>
        </ha-card>
        <dialog class="track-dialog" id="el-track-list" aria-labelledby="el-track-heading" aria-describedby="el-track-hint" data-track-dialog>
          <div class="track-dialog-head"><div><h2 id="el-track-heading">Choose track</h2><p data-list-name></p></div>
            <button class="button track-close" data-track-close aria-label="Close track list" autofocus>×</button></div>
          <input type="search" data-track-search hidden aria-label="Search tracks" autocomplete="off">
          <p class="track-empty" data-list-status role="status"></p>
          <div class="track-options" data-track-options hidden></div>
          <p class="track-hint" id="el-track-hint" data-list-hint></p>
        </dialog>
        <dialog aria-labelledby="el-plan-confirm-title" data-dialog><h2 id="el-plan-confirm-title" data-dialog-title></h2><p class="dialog-text" data-dialog-text></p><div class="dialog-actions"><button class="button" data-dialog-cancel autofocus>Keep editing</button><button class="button primary" data-dialog-confirm>Confirm</button></div></dialog>
      </div>`;
    this._layout = this.shadowRoot.querySelector(".layout");
    this._weekFields = new Map();
    this._fieldErrors = new Map();
    this._weekRead = new Map();
    this._summary = new Map();
    this._buildWeek();
    this._buildSummary();
    this._staticText = [];
    const walker = document.createTreeWalker(this.shadowRoot, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode, text = node.textContent.trim();
      if (Object.hasOwn(EL_PLAN_ZH, text)) this._staticText.push({node,text,prefix:node.textContent.match(/^\s*/)[0],suffix:node.textContent.match(/\s*$/)[0]});
    }
    this._staticLabels = this.$$('[aria-label]').map(node=>({node,text:node.getAttribute('aria-label')}));
    this._bindEvents();
  }

  $(selector) { return this.shadowRoot.querySelector(selector); }
  $$(selector) { return Array.from(this.shadowRoot.querySelectorAll(selector)); }
  _editorFields() { return this.$$('[data-editor] [name], [data-schedule-editor] [name]'); }
  _copy(value) { return JSON.parse(JSON.stringify(value)); }
  audioPhase(state, language) {
    const text = {preparing:"Preparing audio…",intro:"Opening message",fade:"Fading out…",
                  outro:"Closing message",standard:"Standard playback"}[state?.audio_phase];
    return text ? elText(language, text) : "";
  }
  _t(message, params) { return elText(this._language, message, params); }
  _applyLanguage() {
    this.lang = this._language;
    for (const {node,text,prefix,suffix} of this._staticText) node.textContent = prefix + this._t(text) + suffix;
    for (const {node,text} of this._staticLabels) {
      const day = EL_PLAN_DAYS.find(([, ,full])=>text.startsWith(full + " "));
      if (this._language === "zh-Hans" && day) {
        const kind = text.endsWith("enabled") ? "启用" : text.includes("start time") ? "开始时间（24 小时制 HH:mm）" : "时长（分钟）";
        node.setAttribute("aria-label",`${this._t(day[1])} ${kind}`);
      } else node.setAttribute("aria-label",this._t(text));
    }
    if (this._dialogCopy) {
      for (const [selector,text] of Object.entries(this._dialogCopy)) this.$(selector).textContent = this._t(text);
    }
  }

  setConfig(config) {
    if (!config || !/^plan_(?:[123]|new|[0-9a-f]{32})$/.test(config.plan_id || "")) {
      throw new Error("English Listening requires a valid plan_id.");
    }
    if (this._config && this._config.plan_id !== config.plan_id) {
      this._closeTracks();
      this._invalidateReceiverSelection();
      this._cacheDraft();
      this._clearPending(); this._outputOnly = false; this._editing = false; this._draft = null;
      this._pendingReset = false; this._payload = null; this._error = "";
    }
    this._config = {...config};
    if (config.sendPlanCommand) {
      this._sendCommand = config.sendPlanCommand;
      return;
    }
    this._entity = config.state_entity || `sensor.el_${config.plan_id}_state`;
    const prefix = String(config.topic_prefix || "english_listening").replace(/^\/+|\/+$/g, "");
    if (!prefix || /[+#\u0000]/.test(prefix)) throw new Error("The listening topic prefix is invalid.");
    this._topic = `${prefix}/${config.plan_id}/action`;
    if (this._hass) this.hass = this._hass;
  }

  set hass(hass) {
    this._hass = hass;
    this._sendCommand = (_id, message) => hass.callService("mqtt", "publish", {
      topic: this._topic, payload: JSON.stringify(message), qos: 1, retain: false,
    });
    const entity = hass.states?.[this._entity];
    this.presentPlan({language: hass.language || hass.locale?.language, payload: entity?.attributes,
      online: Boolean(entity && !["unavailable", "unknown"].includes(entity.state))});
  }

  presentPlan({language, payload, online}) {
    language = EL_LANGUAGE(language);
    if (language !== this._language) { this._language = language; this._applyLanguage(); }
    elLibraryLanguage(language);
    if (!this._config) return;
    this._available = Boolean(online && payload?.config);
    if (payload?.config) this._payload = payload;
    if (Array.isArray(payload?.player_options)) this._players = payload.player_options.filter(item => item && typeof item.player_id === "string" && item.player_id);
    if (this._available) this._reconcileCachedSave(payload);
    if (this._available) {
      for (const result of payload.recent_results || []) this._processResult(result);
      this._processResult(payload.last_result);
    }
    this._render();
    this._maybeRefreshPlayers();
  }

  connectedCallback() {
    window.addEventListener("beforeunload", this._beforeUnload);
    for (const [id, pending] of this._pending) {
      if (pending.timer === null) pending.timer = this._requestTimer(id, pending.kind);
    }
    if (typeof ResizeObserver !== "undefined" && !this._resize) {
      this._resize = new ResizeObserver(entries => {
        const compact = entries[0]?.contentRect.width < 700;
        if (compact === this._layout.classList.contains("compact")) return;
        this._layout.classList.toggle("compact", compact);
        if (this._fieldErrors.size) this._showFieldErrors([...this._fieldErrors.keys()], this._saveRejection, false);
      });
      this._resize.observe(this);
    }
    this._maybeRefreshPlayers();
  }

  disconnectedCallback() {
    this._closeTracks();
    this._invalidateReceiverSelection();
    this._cacheDraft();
    this._resize?.disconnect(); this._resize = null;
    window.removeEventListener("beforeunload", this._beforeUnload);
    for (const pending of this._pending.values()) { clearTimeout(pending.timer); pending.timer = null; }
    this._playersRequested = false;
  }

  getCardSize() { return this._editing ? 16 : 12; }
  getGridOptions() { return {columns: "full", rows: "auto", min_columns: 6}; }

  _buildWeek() {
    const read = this.$("[data-week-info]");
    const editor = this.$("[data-week-editor]");
    for (const text of ["Day", "On", "Start", "min"]) {
      const span = document.createElement("span"); span.className = "mobile-head";
      span.textContent = text; editor.append(span);
    }
    const spacer = document.createElement("span"); spacer.className = "week-spacer"; editor.append(spacer);
    EL_PLAN_DAYS.forEach(([key, short], index) => {
      const item = document.createElement("div"); item.className = "day-info";
      const name = document.createElement("span"); name.className = "day-name"; name.textContent = short;
      const time = document.createElement("span"); time.className = "day-time"; time.textContent = "—";
      const duration = document.createElement("span"); duration.className = "day-duration";
      item.append(name, time, duration); read.append(item); this._weekRead.set(key, {item, time, duration});
      const heading = document.createElement("span"); heading.className = "edit-day";
      heading.style.setProperty("--day-row", index + 2); heading.textContent = short; editor.append(heading);
    });
    for (const [kind, label, cellClass] of [["enabled", "Enabled", "on-cell"], ["start", "Start", "time-cell"], ["minutes", "Duration · min", "min-cell"]]) {
      const name = document.createElement("span"); name.className = "week-label"; name.textContent = label; editor.append(name);
      EL_PLAN_DAYS.forEach(([day, , full], index) => {
        const cell = document.createElement("label"); cell.className = `week-cell ${cellClass}`;
        cell.style.setProperty("--day-row", index + 2);
        const input = document.createElement("input");
        input.dataset.day = day; input.dataset.kind = kind;
        input.setAttribute("aria-label", `${full} ${kind === "enabled" ? "enabled" : kind === "start" ? "start time (24-hour HH:mm)" : "duration in minutes"}`);
        if (kind === "enabled") {
          const toggle = document.createElement("span"); toggle.className = "toggle";
          input.type = "checkbox"; input.setAttribute("role", "switch");
          const track = document.createElement("span"); track.className = "toggle-track"; track.setAttribute("aria-hidden", "true");
          toggle.append(input, track); cell.append(toggle);
        } else {
          input.type = kind === "minutes" ? "number" : "text";
          input.required = true;
          if (kind === "minutes") { input.min = "1"; input.max = "120"; input.step = "1"; }
          else {
            input.pattern = "([01]?[0-9]|2[0-3]):[0-5][0-9]";
            input.maxLength = 5; input.placeholder = "HH:mm"; input.autocomplete = "off";
            // Keep the default keyboard because some numeric keyboards lack a colon.
            input.addEventListener("blur", () => { input.value = weeklyStartValue(input); });
          }
          cell.append(input);
        }
        input.addEventListener("input", () => {
          if (!this._editing || this._saving) return;
          this._draft.days[day][kind] = kind === "enabled" ? input.checked : kind === "minutes" ? Number(input.value) : weeklyStartValue(input);
          this._error = ""; this._renderEditorState(); this._renderMessages();
        });
        editor.append(cell); this._weekFields.set(`${day}.${kind}`, input);
      });
    }
  }

  _buildSummary() {
    for (const [key, label] of [["playlist", "Playlist"], ["track_repeats", "Plays per track"], ["group_rounds", "Playlist rounds"], ["resume", "Resume behavior"], ["enabled", "Schedule"], ["manual_time_mode", "Manual listening"], ["announcements", "Voice announcements"]]) {
      const item = document.createElement("div"); const dt = document.createElement("dt"); const dd = document.createElement("dd");
      dt.textContent = label; dd.textContent = "—"; item.append(dt, dd); this.$("[data-summary]").append(item); this._summary.set(key, dd);
    }
  }

  _bindEvents() {
    this.shadowRoot.addEventListener("input", event => {
      if (this._saveRejection && [...this._fieldErrors.keys()].some(field => field.contains(event.target))) {
        this._clearFieldError();
        this._error = "";
      }
    }, true);
    this.shadowRoot.addEventListener("focusin", event => { this._lastFocused = event.composedPath()[0]; });
    this.$("[data-change-device]").addEventListener("click", () => this._beginEdit(false, true));
    this.$("[data-cancel-plan]").addEventListener("click", () => this._config.cancelPlan?.());
    this.$("[data-edit]").addEventListener("click", () => this._beginEdit());
    this.$("[data-cancel]").addEventListener("click", () => this._cancelEdit());
    this.$("[data-save]").addEventListener("click", () => this._save());
    this.$("[data-schedule-toggle]").addEventListener("click", () => this._toggleSchedule());
    this.$("[data-show-all-playlists]").addEventListener("change", () => this._renderPlaylistOptions());
    this.$("[data-show-offline]").addEventListener("change", () => this._renderPlayerOptions());
    this.$("[data-refresh-players]").addEventListener("click", () => this._refreshPlayers());
    this.$("[data-open-receiver-edit]").addEventListener("click", () => this._openLocalReceiver());
    this.$("[data-open-receiver-read]").addEventListener("click", () => this._openLocalReceiver(false));
    this.$("[data-reset]").addEventListener("click", () => {
      if (!this._editing || this._saving) return;
      this._pendingReset = !this._pendingReset; this._renderEditorState();
      this._cacheDraft();
    });
    this.$("[data-reload]").addEventListener("click", () => {
      const reload = () => { this._editing = false; this._beginEdit(true, this._outputOnly); };
      if (this._dirty()) this._confirm("Reload saved settings?", "Discard your unsaved edits and review the latest saved plan?", "Reload saved plan", "Keep editing", reload);
      else reload();
    });
    this.$("cq-cover-picker").addEventListener("cover-change", event => {
      if (!this._editing || this._saving || !this._available) return;
      if (this._fieldErrors.has(event.currentTarget)) { this._clearFieldError(); this._error = ""; }
      this._draft.cover_illustration = event.detail;
      this._renderEditorState();
      this._cacheDraft();
    });
    for (const input of this._editorFields()) {
      input.addEventListener("input", () => {
        if (!this._editing || this._saving) return;
        if (input.name === "player_id") {
          if (input.value === EL_LOCAL_RECEIVER && this._config.local_receiver) { this._openLocalReceiver(); return; }
          this._invalidateReceiverSelection();
        }
        this._draft[input.name] = input.type === "checkbox" ? input.checked : input.type === "number" ? Number(input.value) : input.value;
        if (input.name === "playlist_uri") this._renderPlaylistOptions();
        this._error = ""; this._renderEditorState(); this._renderMessages();
      });
    }
    this.$("[data-play-receiver]").addEventListener("click", () => this._openLocalReceiver(false, true, this._volumeTarget()));
    this.$("[data-play-dismiss]").addEventListener("click", () => {
      this._offlineAttempts.delete(this._config.plan_id);
      this._render();
      this.$("[data-play]").focus();
    });
    this.$("[data-play]").addEventListener("click", () => this._command("play"));
    this.$("[data-pause]").addEventListener("click", () => this._command("pause"));
    this.$("[data-choose-track]").addEventListener("click", () => this._openTracks());
    this.$("[data-track-close]").addEventListener("click", () => this._closeTracks());
    this.$("[data-track-dialog]").addEventListener("cancel", () => this._closeTracks());
    this.$("[data-track-search]").addEventListener("input", () => this._filterTracks());
    this.$("[data-track-options]").addEventListener("click", event => {
      const row = event.target.closest("[data-track-index]");
      const list = this._trackList;
      if (!row || row.disabled || !list?.token || !this._trackListCurrent()) return;
      this._closeTracks();
      this._send({action:"select_track", track_token:list.token, track_index:Number(row.dataset.trackIndex)},
        "runtime", () => { this._estimateRequest = null; });
    });
    this.$("[data-skip-track]").addEventListener("click", () => this._command("skip_track"));
    this.$("[data-skip]").addEventListener("click", () => this._command(this._skipAction));
    const volume = this.$("[data-volume]");
    volume.addEventListener("input", () => {
      this._volumeOptimistic = Number(volume.value); this.$("[data-volume-value]").textContent = `${volume.value}%`;
      this._updateRangeFill(volume);
      volume.setAttribute("aria-valuetext", `${volume.value}%`);
    });
    volume.addEventListener("pointercancel", () => {
      if (!this._volumePending) { this._volumeOptimistic = null; this._renderRuntime(); }
    });
    volume.addEventListener("change", () => {
      if (!this._available) return;
      const playerId = this._volumeTarget();
      if (!playerId) {
        this._volumeOptimistic = null;
        this._error = "The current output device is unknown. Refresh this page before changing volume.";
        this._render(); return;
      }
      if (volume.disabled) return;
      const value = Number(volume.value);
      const previous = this._payload.player.volume_level;
      this._send({action: "volume", value, expected_player_id: playerId}, "volume", () => {
        this._volumeOptimistic = null;
        this._rememberSlider("volume", playerId, previous, value);
      });
    });
    const seek = this.$("[data-seek]");
    seek.addEventListener("input", () => {
      if (!this._canSeek()) { this._cancelSeek(); return; }
      this._seekContext ||= this._payload.seek.track_token;
      this._seekPreview = Number(seek.value); this._renderRuntime();
    });
    seek.addEventListener("change", () => this._commitSeek());
    seek.addEventListener("pointerup", () => this._commitSeek());
    seek.addEventListener("pointercancel", () => this._cancelSeek());
    seek.addEventListener("keydown", event => {
      if (event.key === "Escape") { event.preventDefault(); this._cancelSeek(); }
    });
    this.$("[data-dialog-cancel]").addEventListener("click", () => this._closeConfirm(false));
    this.$("[data-dialog-confirm]").addEventListener("click", () => this._closeConfirm(true));
    this.$("[data-dialog]").addEventListener("cancel", () => { this._confirmation = null; });
    this._beforeUnload = event => { if (this._dirty() || this._saving) { event.preventDefault(); event.returnValue = ""; } };
  }

  _cleanConfig(config) {
    return {
      name: String(config.name || ""), enabled: Boolean(config.enabled), playlist_uri: String(config.playlist_uri || ""),
      cover_illustration: config.cover_illustration || 0,
      player_id: String(config.player_id || ""),
      track_repeats: Number(config.track_repeats ?? 1), group_rounds: Number(config.group_rounds ?? 1),
      resume: config.resume === "restart_track" ? "restart_track" : "position",
      announcements: config.announcements !== false,
      announcement_language: config.announcement_language || "page", page_language: config.page_language || "en",
      manual_time_mode: config.manual_time_mode === "shared" ? "shared" : "separate",
      days: Object.fromEntries(EL_PLAN_DAYS.map(([day]) => [day, {
        enabled: Boolean(config.days?.[day]?.enabled), start: String(config.days?.[day]?.start || ""),
        minutes: Number(config.days?.[day]?.minutes ?? 30),
      }])),
    };
  }

  _beginEdit(savedOnly = false, outputOnly = false) {
    if (this._payload?.archived || !this._available || !this._payload?.config || this._saving) return;
    this._clearFieldError();
    this._invalidateReceiverSelection();
    this._editNonce = globalThis.crypto?.randomUUID?.() || `edit-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    this._outputOnly = outputOnly;
    this.$("[data-show-offline]").checked = false;
    this.$("[data-show-all-playlists]").checked = false;
    if (savedOnly && !outputOnly) EL_PLAN_LOCAL_DRAFTS.delete(this._config.plan_id);
    const cached = !outputOnly && !savedOnly && EL_PLAN_LOCAL_DRAFTS.get(this._config.plan_id);
    const source = !outputOnly && !savedOnly && this._payload.dirty && this._payload.draft ? this._payload.draft : this._payload.config;
    this._draft = cached ? this._copy(cached.draft) : this._cleanConfig(source);
    this._baseConfig = cached ? this._copy(cached.baseConfig) : this._cleanConfig(this._payload.config);
    this._baseRevision = cached ? cached.baseRevision : Number(this._payload.revision || 0); this._editing = true;
    this._pendingReset = cached ? Boolean(cached.pendingReset) : false; this._error = ""; this._notice = "";
    this.$("[data-advanced]").open = false;
    this._renderPlaylistOptions();
    this._renderPlayerOptions();
    for (const field of this._editorFields()) {
      if (field.type === "checkbox") field.checked = this._draft[field.name]; else field.value = this._draft[field.name];
    }
    for (const [path, field] of this._weekFields) {
      const [day, kind] = path.split(".");
      if (kind === "enabled") field.checked = this._draft.days[day][kind]; else field.value = this._draft.days[day][kind];
    }
    this._render();
    this.$(outputOnly || this._config.cancelPlan ? '[name="player_id"]' : '[data-schedule-toggle]').focus({preventScroll: true});
  }

  _cancelEdit() {
    if (this._saving) return;
    this._invalidateReceiverSelection();
    const origin = this._outputOnly ? "[data-change-device]" : "[data-edit]";
    if (!this._outputOnly) EL_PLAN_LOCAL_DRAFTS.delete(this._config.plan_id);
    this._outputOnly = false; this._editing = false; this._draft = null; this._pendingReset = false;
    this._error = ""; this._notice = ""; this._render(); this.$(origin).focus({preventScroll: true});
    if (this._config.creating) this._config.cancelCreation();
  }

  _toggleSchedule() {
    if (!this._editing || !this._draft || this._saving || !this._available) return;
    this._draft.enabled = !this._draft.enabled;
    this.$('[name="enabled"]').checked = this._draft.enabled;
    this._error = ""; this._renderEditorState(); this._renderMessages();
  }

  _dirty() {
    return Boolean(this._editing && (this._config?.creating || this._pendingReset || JSON.stringify(this._draft) !== JSON.stringify(this._baseConfig)));
  }

  _outputNeedsSwitch() {
    const session = this._payload?.session;
    const current = session?.config?.player_id || this._payload?.session_config?.player_id;
    return Boolean(this._editing && this._draft?.player_id && session
      && session.status !== "ended" && session.remaining_seconds > 0
      && current && current !== this._draft.player_id);
  }

  _playlistReset() {
    return Boolean(this._editing && this._baseConfig?.playlist_uri && this._draft.playlist_uri !== this._baseConfig.playlist_uri);
  }

  _cacheDraft() {
    if (!this._config || !this._editing || this._outputOnly || !this._draft) return;
    if (!this._dirty()) { EL_PLAN_LOCAL_DRAFTS.delete(this._config.plan_id); return; }
    EL_PLAN_LOCAL_DRAFTS.set(this._config.plan_id, {
      draft: this._copy(this._draft), baseConfig: this._copy(this._baseConfig),
      baseRevision: this._baseRevision, pendingReset: this._pendingReset,
      saveRequestId: this._saving ? [...this._pending.entries()].find(([, pending]) => pending.kind === "save")?.[0] : null,
    });
  }

  _reconcileCachedSave(payload) {
    const cached = EL_PLAN_LOCAL_DRAFTS.get(this._config.plan_id);
    if (!cached?.saveRequestId) return;
    const result = [...(payload.recent_results || []), payload.last_result].find(item => item?.request_id === cached.saveRequestId);
    const sameConfig = payload.config && JSON.stringify(this._cleanConfig(payload.config)) === JSON.stringify(cached.draft);
    if (result?.ok === true) EL_PLAN_LOCAL_DRAFTS.delete(this._config.plan_id);
    else if (result?.ok === false) cached.saveRequestId = null;
    else if (!cached.pendingReset && Number(payload.revision || 0) > cached.baseRevision && sameConfig) EL_PLAN_LOCAL_DRAFTS.delete(this._config.plan_id);
  }

  _confirm(title, text, confirm, cancel, callback, destructive = false) {
    this._confirmation = callback;
    this._dialogCopy = {"[data-dialog-title]":title,"[data-dialog-text]":text,"[data-dialog-confirm]":confirm,"[data-dialog-cancel]":cancel};
    for (const [selector, message] of Object.entries(this._dialogCopy)) this.$(selector).textContent = this._t(message);
    this.$("[data-dialog-confirm]").classList.toggle("danger", destructive);
    this.$("[data-dialog]").showModal();
  }

  _closeConfirm(confirmed) {
    const callback = this._confirmation; this._confirmation = null; this.$("[data-dialog]").close();
    if (confirmed) callback?.();
  }

  _fieldIsInvalid(field) {
    if (field.disabled) return false;
    if (["player_id", "playlist_uri", "name"].includes(field.name)) {
      if (!this._draft[field.name].trim()) return true;
    }
    return !field.validity.valid;
  }

  _removeFieldError(field, message) {
    field.removeAttribute("aria-invalid");
    const hints = (field.getAttribute("aria-describedby") || "").split(" ").filter(id => id && id !== message.id);
    if (hints.length) field.setAttribute("aria-describedby", hints.join(" "));
    else field.removeAttribute("aria-describedby");
    this._fieldErrors.delete(field);
    if (![...this._fieldErrors.values()].includes(message)) message.remove();
  }

  _clearFieldError() {
    for (const [field, message] of this._fieldErrors) this._removeFieldError(field, message);
    this._saveRejection = null;
  }

  _updateFieldError() {
    if (!this._fieldErrors.size) return;
    if (!this._editing) return this._clearFieldError();
    const messages = {
      player_id: "Choose an output device, then save the plan.",
      name: "Enter a plan name.",
      playlist_uri: "Choose a playlist.",
      minutes: "Use {min} to {max} whole minutes.",
      start: "Enter a start time in 24-hour format, such as 18:00.",
    };
    const groups = new Map();
    for (const [field, message] of this._fieldErrors) {
      if (!this._saveRejection && !this._fieldIsInvalid(field)) {
        this._removeFieldError(field, message);
        continue;
      }
      if (!groups.has(message)) groups.set(message, {days:new Set(), lines:new Set()});
      const {days, lines} = groups.get(message);
      if (this._saveRejection) {
        lines.add(elMessage(this._language, this._saveRejection));
        continue;
      }
      if (field.dataset.day) {
        const [, short, full] = EL_PLAN_DAYS.find(([day]) => day === field.dataset.day);
        days.add(this._language === "zh-Hans" ? this._t(short) : full);
      }
      lines.add(this._t(messages[field.name || field.dataset.kind] || "Enter a whole number from {min} to {max}.", {min:field.min, max:field.max}));
    }
    for (const [message, {days, lines}] of groups) {
      const prefix = days.size ? [...days].join(this._language === "zh-Hans" ? "、" : ", ") + " · " : "";
      const text = prefix + [...lines].join(" ");
      if (message.textContent !== text) message.textContent = text;
    }
  }

  _showFieldErrors(fields, rejection = null, focusFirst = true) {
    this._clearFieldError();
    this._saveRejection = rejection;
    const compact = this._layout.classList.contains("compact");
    const groups = new Map();
    for (const field of fields) {
      // Each row is one day on phones and one setting on wide screens.
      const key = field.dataset.day ? (compact ? field.dataset.day : field.dataset.kind) : field;
      let message = groups.get(key);
      if (!message) {
        message = document.createElement("p");
        message.id = groups.size ? "el-field-error-" + groups.size : "el-field-error";
        message.className = "field-error";
        message.setAttribute("role", "alert");
        if (field.dataset.day) {
          message.style.setProperty("--day-row", field.closest(".week-cell").style.getPropertyValue("--day-row"));
          field.closest("[data-week-editor]").append(message);
        } else if (field.matches(".edit-footer")) field.before(message);
        else (field.closest(".output-control") || field).after(message);
        groups.set(key, message);
      }
      this._fieldErrors.set(field, message);
      if (field.matches("input, select")) field.setAttribute("aria-invalid", "true");
      field.setAttribute("aria-describedby", [field.getAttribute("aria-describedby"), message.id].filter(Boolean).join(" "));
    }
    this._updateFieldError();
    if (!focusFirst) return;
    // The mobile schedule is arranged by day, unlike its DOM order.
    const {field} = fields.map(field => ({field, rect:field.getBoundingClientRect()}))
      .sort((a,b) => a.rect.top - b.rect.top || a.rect.left - b.rect.left)[0];
    const message = this._fieldErrors.get(field);
    const focus = field.matches("input, select, button") ? field : message;
    if (focus === message) message.tabIndex = -1;
    focus.focus({preventScroll:true});
    focus.scrollIntoView({block:"center", behavior:"instant"});
  }

  _saveWarningTarget(message) {
    const code = message?.code || "";
    const target = {
      "plan.name_invalid": '[name="name"]', "plan.names_invalid": '[name="name"]',
      "plan.output_invalid": "#el-output-device", "plan.device_change": "#el-output-device", "plan.online_output": "#el-output-device",
      "plan.manual_mode": '[name="manual_time_mode"]', "plan.resume_mode": '[name="resume"]',
      "plan.cover_invalid": "cq-cover-picker", "plan.voice_invalid": ".voice-settings",
      "plan.enabled_boolean": "[data-schedule-toggle]", "plan.enabled_on_off": "[data-schedule-toggle]",
      "plan.seven_days": "[data-week-editor]", "plan.invalid_day": "[data-week-editor]",
      "plan.duration": "[data-week-editor]", "plan.start_time": "[data-week-editor]",
      "plan.create_playlist": "#el-playlist", "plan.playlist_required_enable": "#el-playlist",
      "plan.empty_playlist": "#el-playlist", "plan.duration_required": "#el-playlist",
      "plan.playlist_required": "#el-playlist", "plan.playlist_reset_confirm": "#el-playlist",
      "import.playlist_missing": "#el-playlist", "import.playlist_missing_refresh": "#el-playlist",
      "plan.conflict": "[data-conflict]",
    }[code];
    let field;
    if (code === "plan.day_start_time") field = this._weekFields.get(message.params?.day + ".start");
    else if (code === "plan.field_bounds" && ["track_repeats", "group_rounds"].includes(message.params?.field))
      field = this.$(`[name="${message.params.field}"]`);
    else if (target) field = this.$(target);
    else if (code.startsWith("player.") || code.startsWith("receiver.")) field = this.$("#el-output-device");
    return field?.getClientRects().length ? field : this.$(".edit-footer");
  }

  _save() {
    if (!this._editing || this._saving || !this._available || this._receiverUnresolved() || !(this._dirty() || this._outputNeedsSwitch() || this._receiverConfirmationPending())) return;
    this._clearFieldError();
    if (!this.$("[data-conflict]").hidden) {
      const reload = this.$("[data-reload]");
      reload.focus({preventScroll:true});
      reload.scrollIntoView({block:"center", behavior:"instant"});
      return;
    }
    if (this._outputOnly) {
      const selected = this._draft.player_id, plan = this._config.plan_id;
      if (!selected || this.$("[data-save]").disabled) return;
      const baseRevision = this._baseRevision, oldOutput = this._baseConfig.player_id;
      const retryPending = this._offlineAttempts.has(plan);
      this._send({action:"save", player_id:selected, expected_revision:baseRevision}, "save", () => {
        const cached = EL_PLAN_LOCAL_DRAFTS.get(plan);
        if (cached && cached.baseRevision === baseRevision) {
          if (cached.draft.player_id === oldOutput) cached.draft.player_id = selected;
          cached.baseConfig.player_id = selected;
          cached.baseRevision = baseRevision + 1;
        }
        if (retryPending) this._offlineAttempts.set(plan, selected);
        this._cancelEdit();
      });
      return;
    }
    const invalid = [...this._editorFields(), ...this._weekFields.values()]
      .filter(field => this._fieldIsInvalid(field));
    if (invalid.length) {
      this._showFieldErrors(invalid);
      return;
    }
    const reset = this._pendingReset || this._playlistReset();
    const submit = () => {
      const config = this._copy(this._draft); config.name = config.name.trim();
      const session = this._payload?.session;
      const sessionOutput = session?.config?.player_id || this._payload?.session_config?.player_id;
      const outputChanged = config.player_id !== this._payload?.config?.player_id
        || Boolean(session && session.status !== "ended" && session.remaining_seconds > 0 && sessionOutput && sessionOutput !== config.player_id);
      this._invalidateReceiverSelection();
      this._send({action: "save", config, reset_progress: reset, expected_revision: this._baseRevision}, "save", () => {
        EL_PLAN_LOCAL_DRAFTS.delete(this._config.plan_id);
        this._editing = false; this._draft = null; this._pendingReset = false;
        this._notice = outputChanged
          ? reset ? "Plan saved. Output updated; playback remains stopped after the progress reset."
            : "Plan saved. Output switched. Other playback settings apply to the next new session."
          : "Plan saved. Playback settings apply to the next new session.";
        const focused = this.shadowRoot.activeElement || this._lastFocused;
        if (!focused || this.$("[data-editor]").contains(focused) || this.$("[data-schedule-editor]").contains(focused) || this.$("[data-week-editor]").contains(focused)) {
          queueMicrotask(() => this.$("[data-edit]").focus({preventScroll: true}));
        }
      });
    };
    if (reset) this._confirm("Save and reset progress?", "This clears this plan's saved track position, play count, and playlist round, and stops its current playback. You will start from the first track. This cannot be undone.", "Save and reset", "Keep editing", submit, true);
    else submit();
  }

  // Same feedback on the home tile and detail card, including the time before
  // the command response arrives. Only the server can confirm a transition.
  playbackFeedback(state, language, pending) {
    const change = state.playback_transition;
    const local = pending === "pause" || (pending === "play" && (state.playback_state === "Paused" || change));
    const action = local ? pending : change?.action;
    if (action !== "play" && action !== "pause") return null;
    const pause = action === "pause";
    const waiting = local || change.phase === "pending";
    const label = waiting ? (pause ? "Pausing…" : "Resuming…") : (pause ? "Check pause again" : "Check playback again");
    return {action, waiting, label: elText(language, label),
      status: elText(language, waiting ? label : pause ? "Pause unconfirmed" : "Playback unconfirmed"),
      warning: waiting ? "" : elText(language, pause ? "Could not confirm that the speaker paused." : "Could not confirm that the speaker resumed.")};
  }

  _allowedActions() {
    if (!this._available) return [];
    const state = this._payload?.playback_state;
    const transition = this._payload?.playback_transition;
    if (transition?.phase === "pending") return [];
    const canonical = transition?.phase === "unconfirmed" ? ["play","pause"] : EL_PLAN_ACTIONS[state] || [];
    return (Array.isArray(this._payload?.actions) ? this._payload.actions : []).filter(action => canonical.includes(action));
  }

  _trackListKey() {
    const state = this._payload;
    return JSON.stringify([this._config?.plan_id, state?.revision, state?.playback_state,
      state?.seek?.track_token, state?.progress?.track_index, this._language]);
  }

  _trackListCurrent() {
    return this._trackList?.key === this._trackListKey() && !this.$("[data-choose-track]").disabled;
  }

  _closeTracks() {
    this._trackList?.controller.abort();
    this._trackList = null;
    this.$("[data-track-dialog]").close();
    this.$("[data-track-options]").replaceChildren();
  }

  async _openTracks() {
    if (this.$("[data-choose-track]").disabled || this._trackList) return;
    const list = {key:this._trackListKey(),controller:new AbortController()};
    this._trackList = list;
    const dialog = this.$("[data-track-dialog]"), options = this.$("[data-track-options]");
    const search = this.$("[data-track-search]"), status = this.$("[data-list-status]");
    const label = this.$("[data-track-playlist]").textContent;
    this.$("[data-list-name]").textContent = label;
    const mode = this._payload.playback_state;
    this.$("[data-list-hint]").textContent = this._t(mode === "Playing" ? "Play the selected track from the beginning."
      : mode === "Paused" ? "Choose a track, then press Resume to play." : "Your next session will start here.");
    dialog.classList.remove("searchable");
    search.value = ""; search.hidden = true; options.hidden = true;
    status.hidden = false; status.textContent = this._t("Loading tracks…");
    dialog.showModal();
    try {
      const data = await this._config.planTracks(this._config.plan_id, list.controller.signal);
      if (this._trackList !== list || !this._trackListCurrent()) return;
      if (!data?.track_token || !Array.isArray(data.tracks) || !data.tracks.length) throw new Error();
      const count = data.tracks.length;
      this.$("[data-list-name]").textContent = this._t(count === 1 ? "{playlist} · 1 track" : "{playlist} · {count} tracks",
        {playlist:label,count});
      const rows = data.tracks.map((track,index) => {
        const row = document.createElement("button");
        row.className = "track-option"; row.dataset.trackIndex = index;
        const number = document.createElement("small"), name = document.createElement("span"), time = document.createElement("small");
        number.textContent = String(index+1);
        name.textContent = track.name;
        time.textContent = this._time(track.duration);
        row.append(number,name,time);
        if (index === data.current) {
          row.setAttribute("aria-current","true"); row.disabled = true;
          const current = document.createElement("b"); current.textContent = this._t("Current"); name.append(current);
        }
        return row;
      });
      options.replaceChildren(...rows);
      list.token = data.track_token;
      status.hidden = true; options.hidden = false;
      search.placeholder = this._t("Search tracks"); search.hidden = count < 10;
      dialog.classList.toggle("searchable", !search.hidden);
      options.scrollTop = 0;
      options.querySelector("[aria-current]")?.scrollIntoView({block:"center"});
    } catch (error) {
      if (this._trackList === list) status.textContent = elMessage(this._language, error?.descriptor,
        this._t("Could not load the track list. Reopen it to try again."));
    }
  }

  _filterTracks() {
    const query = this.$("[data-track-search]").value.trim().toLowerCase();
    const options = this.$("[data-track-options]");
    let matches = 0;
    for (const row of options.children) {
      const title = row.children[1].firstChild?.textContent || "";
      row.hidden = !title.toLowerCase().includes(query) && row.firstChild.textContent !== query;
      if (!row.hidden) matches++;
    }
    options.scrollTop = 0;
    const status = this.$("[data-list-status]");
    status.hidden = matches > 0;
    status.textContent = this._t("No matching tracks.");
  }

  _command(action) {
    if (!action || this._saving || this._runtimePending || this._seekPending || !this._allowedActions().includes(action)) return;
    if (action === "skip_track") {
      const token = this._payload?.seek?.track_token;
      if (token) this._send({action, track_token: token}, "runtime");
      return;
    }
    this._send({action}, "runtime");
  }

  _canSeek() {
    const seek = this._payload?.seek;
    return Boolean(this._available && !this._saving && !this._runtimePending && !this._seekPending
      && ["Playing", "Paused"].includes(this._payload?.playback_state)
      && this._payload?.player?.available !== false && seek?.available === true
      && typeof seek.track_token === "string" && seek.track_token
      && Number.isFinite(seek.duration_seconds) && seek.duration_seconds >= 2);
  }

  _updateRangeFill(input) {
    // Native range inputs quantize to step and clamp to min/max. Paint the same
    // value as the thumb, over its center's travel rather than the full track.
    const minimum = Number(input.min), maximum = Number(input.max), value = input.valueAsNumber;
    const ratio = Number.isFinite(value) && maximum > minimum
      ? Math.min(1, Math.max(0, (value - minimum) / (maximum - minimum))) : 0;
    input.style.setProperty("--range-ratio", String(ratio));
  }

  _cancelSeek() {
    this._seekPreview = null; this._seekContext = null; this._renderRuntime();
  }

  _commitSeek() {
    if (this._seekPreview === null) return;
    if (!this._canSeek() || this._seekContext !== this._payload?.seek?.track_token) {
      this._cancelSeek(); return;
    }
    const position = this._seekPreview, token = this._seekContext;
    this._seekTarget = {position, token}; this._seekPreview = null; this._seekContext = null;
    const previous = this._payload.progress?.position;
    this._send({action: "seek", position_seconds: position, track_token: token}, "seek",
      () => this._rememberSlider("seek", token, previous, position));
  }

  // A command acknowledgement may echo the requested value before the
  // next poll sees it. Ignore only known pre-command values, briefly.
  _rememberSlider(kind, key, previous, target) {
    const last = this._sliderChanges.get(kind);
    const stale = new Set([previous]);
    if (last?.key === key) {
      stale.add(last.target);
      for (const value of last.stale) stale.add(value);
    }
    stale.delete(target);
    this._forgetSlider(kind);
    if (!stale.size) return;
    const timer = setTimeout(() => {
      this._sliderChanges.delete(kind);
      if (this.isConnected) this._renderRuntime();
    }, 3000);
    this._sliderChanges.set(kind, {key, stale, target, timer});
  }

  _forgetSlider(kind) {
    clearTimeout(this._sliderChanges.get(kind)?.timer);
    this._sliderChanges.delete(kind);
  }

  _sliderValue(kind, key, current) {
    const change = this._sliderChanges.get(kind);
    if (!change) return current;
    if (this._available && key === change.key && Number.isFinite(current)) {
      if (change.stale.has(current)) return change.target;
      if (current === change.target) return current;
    }
    // A different device, occurrence, or independent adjustment wins.
    this._forgetSlider(kind);
    return current;
  }

  _send(message, kind, onSuccess) {
    if (!this._sendCommand || !this._available || !this._config) return;
    const id = `el-${Date.now().toString(36)}-${(++this._sequence).toString(36)}-${Math.random().toString(36).slice(2, 9)}`;
    const timer = this._requestTimer(id, kind);
    const focusOrigin = this.shadowRoot.activeElement;
    this._pending.set(id, {kind, timer, onSuccess, focusOrigin, action: message.action, playerId: this._volumeTarget()});
    if (kind === "save") this._saving = true;
    else if (kind === "runtime") this._runtimePending = id;
    else if (kind === "volume") this._volumePending = id;
    else if (kind === "seek") this._seekPending = id;
    else if (kind === "players") this._playersPending = id;
    if (kind === "save") this._cacheDraft();
    this._error = ""; this._notice = ""; this._render();
    const failed = () => this._finishPending(id, false, this._config.sendPlanCommand
      ? "The listening service could not complete this request."
      : "Home Assistant could not send the request. Check the listening connection and try again.");
    try {
      Promise.resolve(this._sendCommand(this._config.plan_id, {...message, request_id: id})).catch(failed);
    } catch (_) { failed(); }
  }

  _processResult(result) {
    if (!result?.request_id || !this._pending.has(result.request_id)) return;
    this._finishPending(result.request_id, result.ok === true, result.error_message?.fallback ? result.error_message : result.error || "The listening service could not complete this request.", false);
  }

  _requestTimer(id, kind) {
    return setTimeout(() => {
      if (!this._pending.has(id)) return;
      this._finishPending(id, false, "The listening service has not confirmed this request. Check its status before trying again.");
    }, kind === "save" ? 75000 : kind === "players" ? 45000 : 30000);
  }

  _finishPending(id, success, message, render = true) {
    const pending = this._pending.get(id); if (!pending) return;
    clearTimeout(pending.timer); this._pending.delete(id);
    if (pending.kind === "save") this._saving = false;
    if (this._runtimePending === id) this._runtimePending = null;
    if (this._volumePending === id) this._volumePending = null;
    if (this._playersPending === id) {
      this._playersPending = null; this._playersError = !success;
      this._playersMessage = success ? "Device list updated. Your selection is unchanged." : "Could not refresh devices. Your selection is unchanged. Try Refresh again.";
    }
    if (this._seekPending === id) {
      this._seekPending = null; this._seekTarget = null;
      if (success) this._estimateRequest = null;
    }
    if (pending.kind === "volume" && !success) this._volumeOptimistic = null;
    if (pending.kind === "volume" && pending.focusOrigin === this.$("[data-volume]") && !this.shadowRoot.activeElement && this._lastFocused === pending.focusOrigin) {
      queueMicrotask(() => this.$("[data-volume]").focus({preventScroll: true}));
    }
    if (pending.action === "play") {
      const offline = ["player.selected_unavailable", "receiver.enable_audio", "receiver.enable_before_listening",
        "receiver.start_disconnected", "receiver.start_not_ready"].includes(message?.code);
      if (!success && offline) this._offlineAttempts.set(this._config.plan_id, pending.playerId);
      else this._offlineAttempts.delete(this._config.plan_id);
    }
    if (success) {
      this._error = ""; pending.onSuccess?.();
      const focus = this.shadowRoot.activeElement;
      if (pending.kind === "runtime" && pending.focusOrigin?.matches("[data-play],[data-pause],[data-skip-track],[data-skip]") && (!focus || focus === pending.focusOrigin)) {
        queueMicrotask(() => this.$$('.playback-main>.actions button').find(button => !button.hidden && !button.disabled)?.focus({preventScroll: true}));
      }
    }
    else if (pending.kind !== "players") this._error = message;
    if (render) this._render();
    if (!success && pending.kind === "save") {
      const edit = this._editNonce;
      queueMicrotask(() => {
        if (!this.isConnected || !this._editing || this._editNonce !== edit) return;
        this._showFieldErrors([this._saveWarningTarget(message)], message);
        this._renderMessages();
      });
    }
  }

  _clearPending() {
    for (const pending of this._pending.values()) clearTimeout(pending.timer);
    this._forgetSlider("seek"); this._forgetSlider("volume");
    this._pending.clear(); this._saving = false; this._runtimePending = null;
    this._volumePending = null; this._volumeOptimistic = null;
    this._seekPending = null; this._seekTarget = null; this._seekPreview = null; this._seekContext = null;
    this._playersPending = null;
  }

  _maybeRefreshPlayers() {
    if (!this.isConnected || !this._available || this._playersRequested || this._playersPending) return;
    this._playersRequested = true;
    this._refreshPlayers();
  }

  _refreshPlayers() {
    if (!this._available || this._playersPending || this._saving) return;
    this._playersMessage = "Checking available devices…"; this._playersError = false;
    this._send({action: "refresh_players"}, "players");
  }

  _managedDevice(playerId) {
    const managed = this._config?.local_receiver?.device(playerId);
    const actual = this._payload?.player;
    return managed ? {...managed, ready:managed.ready === true
      && !(actual?.player_id === playerId && actual.available === false)} : null;
  }

  _device(playerId) {
    const managed = this._managedDevice(playerId);
    const listed = this._players.find(item => item.player_id === playerId);
    if (listed?.host_output_unavailable) return listed;
    if (managed) return {...listed, ...managed, player_id:playerId, available:managed.ready === true,
      enabled:true, protocol:listed?.protocol || "Sendspin"};
    const actual = this._payload?.player;
    if (listed) return actual?.player_id === playerId && typeof actual.available === "boolean"
      ? {...listed, available: actual.available} : listed;
    if (actual?.player_id === playerId) return {...actual, name: actual.name || actual.display_name || playerId, available: null};
    return {player_id: playerId, name: playerId || this._t("No output device"), available: null};
  }

  _volumeTarget() {
    const playerId = this._payload?.player?.player_id;
    return typeof playerId === "string" && playerId.trim() && !/[\u0000-\u001f\u007f]/.test(playerId) ? playerId : null;
  }

  _deviceLabel(playerId) {
    const device = this._device(playerId);
    return String(device.name || playerId || this._t("No output device")) + (device.protocol ? ` · ${device.protocol}` : "");
  }

  _renderPlayerOptions() {
    if (!this._editing || !this._draft) return;
    const select = this.$('[name="player_id"]');
    const ids = [...new Set([...this._players.map(item => item.player_id), this._payload?.config?.player_id, this._draft.player_id].filter(Boolean))];
    const filter = this.$("[data-show-offline]");
    const options = [];
    let hasOtherOffline = false;
    for (const playerId of ids) {
      const device = this._device(playerId);
      if (device.host_output_unavailable && playerId !== this._payload?.config?.player_id) continue;
      if (device.available === false && playerId !== this._payload?.config?.player_id && playerId !== this._draft.player_id) {
        hasOtherOffline = true;
        if (!filter.checked) continue;
      }
      const disabled = device.available !== true || device.enabled === false;
      const availability = device.host_output_unavailable ? "Unavailable" : device.enabled === false ? "Disabled" : device.available === false ? "Offline" : device.available !== true ? "Unavailable" : "";
      options.push({playerId, disabled, label: this._deviceLabel(playerId) + (availability ? ` · ${this._t(availability)}` : "")});
    }
    this.$("[data-offline-filter]").hidden = !hasOtherOffline;
    if (this._config?.local_receiver) options.unshift({playerId:EL_LOCAL_RECEIVER, label:this._t("Local receiver (this device)"), disabled:false});
    if (!options.length || !this._draft.player_id && !this._receiverSelection?.intent) options.unshift({playerId: "", label: this._t(this._playersPending ? "Loading devices…" : "Choose an output device"), disabled: true});
    const signature = JSON.stringify(options);
    if (signature !== this._playerOptionsSignature) {
      const previous = new Map(Array.from(select.options).map(option=>[option.value,option]));
      for (const item of options) {
        const option = previous.get(item.playerId) || document.createElement("option"); previous.delete(item.playerId); option.value = item.playerId;
        option.textContent = item.label; option.disabled = item.disabled; select.append(option);
      }
      previous.forEach(option=>option.remove());
      this._playerOptionsSignature = signature;
    }
    select.value = this._receiverSelection?.intent ? EL_LOCAL_RECEIVER : this._draft.player_id;
  }

  _renderOutput() {
    const configuredId = this._payload?.config?.player_id || "";
    const configured = this._device(configuredId);
    this.$("[data-output-summary]").hidden = this._editing;
    this.$("[data-output-name]").textContent = this._deviceLabel(configuredId);
    const online = configured.available === true && configured.enabled !== false;
    this.$("[data-output-availability]").textContent = this._t(configured.host_output_unavailable ? "Unavailable" : configured.enabled === false ? "Disabled"
      : configured.available === false ? "Offline" : online ? "Online" : "Unknown");
    this.$("[data-output-status]").classList.toggle("online", online);
    const session = this._payload?.session;
    const sessionId = session?.config?.player_id || this._payload?.session_config?.player_id;
    const different = session && session.status !== "ended" && session.remaining_seconds > 0 && sessionId && sessionId !== configuredId;
    this.$("[data-output-session]").hidden = !different;
    this.$("[data-output-session]").textContent = different
      ? this._t("Current session: {device}. Save this plan to switch its output.", {device:this._deviceLabel(sessionId)}) : "";
    this.$("[data-output-feedback]").textContent = this._t(this._playersMessage || "Device list loads when this page opens. Refresh to check for changes.");
    this.$("[data-output-feedback]").classList.toggle("error", this._playersError);
    const refresh = this.$("[data-refresh-players]");
    refresh.disabled = !this._available || this._saving || Boolean(this._playersPending);
    refresh.classList.toggle("is-pending", Boolean(this._playersPending));
    if (this._playersPending) refresh.setAttribute("aria-busy", "true"); else refresh.removeAttribute("aria-busy");
    this._renderPlayerOptions();
    this._renderReceiver();
  }

  _invalidateReceiverSelection() {
    this._receiverEpoch++;
    this._receiverSelection?.controller.abort();
    this._receiverSelection = null;
  }

  _receiverUnresolved() {
    const selection = this._receiverSelection;
    // Registry readiness is fresh, authenticated receiver evidence. The plan's
    // separate playback snapshot can still describe this output before it
    // reconnected; it must not veto a newly verified output selection.
    return Boolean(selection?.intent && (!selection.verified
      || this._config?.local_receiver?.device(this._draft?.player_id)?.ready !== true));
  }

  _receiverConfirmationPending() {
    // Choosing an already-saved local output is still an explicit confirmation
    // flow. It must be possible to finish it without editing an unrelated field.
    return Boolean(this._receiverSelection?.intent && this._receiverSelection.verified);
  }

  _openLocalReceiver(editing = true, reopen = true, playerId = this._payload?.config?.player_id) {
    const adapter = this._config?.local_receiver;
    if (!adapter || !this._available || this._saving || editing && (!this._editing || !this._draft)) return;
    if (!editing) {
      const saved = this._managedDevice(playerId);
      if (!saved?.this_browser || saved.ready) return;
    }
    this._invalidateReceiverSelection();
    const selection = {intent:editing, verified:false, epoch:this._receiverEpoch,
      edit:this._editNonce, plan:this._config.plan_id, controller:new AbortController(),
      message:reopen ? "On the receiver page, select Enable audio. Keep that page open, then return here to save." : "Checking the receiver before saving…", error:false};
    this._receiverSelection = selection;
    const current = () => this._receiverSelection === selection && this._config?.plan_id === selection.plan
      && (!editing || this._editing && this._editNonce === selection.edit);
    // adapter.open opens/focuses the window synchronously in this user gesture.
    const operation = adapter[reopen ? "open" : "verify"]({plan_id:selection.plan, edit_nonce:selection.edit || `overview-${Date.now()}`,
      selection_epoch:selection.epoch, signal:selection.controller.signal,
      onStatus:message => { if(current()){selection.message=message; this._renderReceiver();} }});
    this._renderOutput(); this._renderEditorState();
    Promise.resolve(operation).then(receiver => {
      if (!current() || selection.controller.signal.aborted) return;
      if (!receiver?.ready || typeof receiver.player_id !== "string" || !receiver.player_id
          || receiver.player_id === EL_LOCAL_RECEIVER) throw new Error("Could not verify this receiver. Try again.");
      selection.verified = true;
      if (editing) {
        this._draft.player_id = receiver.player_id;
        selection.message = "Connected · not saved";
      } else selection.message = "Receiver connected.";
      selection.error = false; this._renderOutput(); this._renderEditorState();
    }).catch(error => {
      if (!current() || selection.controller.signal.aborted || error.name === "AbortError") return;
      const known = ["Allow browser storage to connect a local receiver.","Connection timed out. Open the receiver and try again."];
      selection.message = known.includes(error.message) ? error.message : "Could not verify this receiver. Try again.";
      selection.retryable = error.message === "Connection timed out. Open the receiver and try again." || error.status === 404;
      selection.retryAfterRevision = adapter.statusRevision;
      selection.error = true; this._renderReceiver(); this._renderEditorState();
    });
  }

  _renderReceiver() {
    const adapter = this._config?.local_receiver;
    const selection = this._receiverSelection;
    const saved = this._managedDevice(this._payload?.config?.player_id);
    const selected = this._managedDevice(this._draft?.player_id);
    // A user may enable audio after the short-lived launch expired. A newer
    // authenticated ready hint can start a fresh verification for this still
    // current draft, without opening/reloading its audio page or auto-saving.
    if (this._editing && selection?.intent && selection.error && selection.retryable
        && !this._saving && adapter?.statusRevision > selection.retryAfterRevision
        && adapter.thisBrowserDevice?.()?.ready === true && typeof adapter.verify === "function") {
      this._openLocalReceiver(true, false);
      return;
    }
    const normalVisible = Boolean(adapter && !this._editing && saved && !saved.ready);
    this.$("[data-receiver-read]").hidden = !normalVisible;
    this.$("[data-open-receiver-read]").hidden = !normalVisible || !saved.this_browser;
    this.$("[data-open-receiver-read]").disabled = !this._available || this._saving;
    this.$("[data-receiver-read-status]").textContent = normalVisible ? this._t(saved.this_browser
      ? selection?.message || "Open the receiver to reconnect this device."
      : "Open the receiver on {device}.", {device:saved.name || this._deviceLabel(this._payload.config.player_id)}) : "";
    const editingVisible = Boolean(adapter && this._editing && (selection?.intent || selected?.this_browser && !selected.ready));
    this.$("[data-receiver-edit]").hidden = !editingVisible;
    let message = selection?.intent ? selection.message : "Open the receiver to reconnect this device.";
    if (selection?.verified && adapter?.device(this._draft?.player_id)?.ready !== true)
      message = "Receiver disconnected. Open it, enable audio and keep its page open before saving.";
    this.$("[data-receiver-edit-status]").textContent = editingVisible ? this._t(message) : "";
    this.$("[data-receiver-edit-status]").classList.toggle("error", Boolean(selection?.error));
    this.$("[data-open-receiver-edit]").disabled = !this._available || this._saving;
  }

  _playlistLabel(uri) {
    if (this._payload?.archived?.playlist && this._payload.config?.playlist_uri === uri) return this._payload.archived.playlist;
    const option = this._payload?.playlist_options?.find(item => item.uri === uri);
    if (option) return option.label || this._t("Untitled playlist");
    if (!uri) return this._t("Choose a playlist");
    if (this._payload?.config?.playlist_uri === uri && this._payload?.playlist_label) return this._payload.playlist_label;
    return this._t("Selected playlist unavailable");
  }

  _renderPlaylistOptions() {
    if (!this._editing) return;
    const select = this.$('[name="playlist_uri"]');
    const uri = this._draft.playlist_uri;
    const catalog = (this._payload?.playlist_options || []).filter(item => item.uri);
    const filter = Boolean(this._config.filter_playlists);
    this.$("[data-playlist-filter]").hidden = !filter;
    const all = this.$("[data-show-all-playlists]").checked;
    const groups = [["", [{uri: "", label: this._t("Choose a playlist")}]]];
    if (filter) {
      groups.push([this._t("Created by English Listening"), catalog.filter(item => item.created_by_listening)]);
      const other = catalog.filter(item => !item.created_by_listening);
      groups.push(all ? [this._t("Other playlists"), other]
        : [this._t("Current selection"), other.filter(item => item.uri === uri)]);
    } else {
      groups[0][1].push(...catalog);
    }
    if (uri && !catalog.some(item => item.uri === uri)) {
      groups.push([filter ? this._t("Current selection") : "", [{uri, label: this._playlistLabel(uri)}]]);
    }
    const signature = JSON.stringify(groups);
    if (signature !== this._playlistSignature) {
      const fragment = document.createDocumentFragment();
      for (const [label, items] of groups) {
        if (!items.length) continue;
        const parent = label ? document.createElement("optgroup") : fragment;
        if (label) { parent.label = label; fragment.append(parent); }
        for (const item of items) parent.append(new Option(item.label, item.uri));
      }
      select.replaceChildren(fragment);
      this._playlistSignature = signature;
    }
    select.value = uri;
  }

  _time(value) {
    const seconds = Math.max(0, Math.ceil(Number(value) || 0));
    const minutes = Math.floor(seconds / 60);
    return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
  }

  _nextLabel() {
    const state = this._payload;
    if (!state?.config.enabled) return this._t(this._config?.cancelPlan ? "Plan paused" : "Schedule disabled");
    if (state.progress?.completed) return this._t("Plan completed");
    if (state.daily?.scheduled_pending) return this._t("Scheduled session pending");
    if (!state.next_run) return this._t("Not scheduled");
    try {
      return new Intl.DateTimeFormat(this._language === "zh-Hans" ? "zh-CN" : "en", {timeZone: this._config.timezone || this._hass?.config?.time_zone || "UTC", weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false}).format(new Date(state.next_run));
    } catch (_) { return this._t("Not scheduled"); }
  }

  _render() {
    const state = this._payload; const config = state?.config;
    if (state?.archived && this._editing) {
      this._invalidateReceiverSelection();
      EL_PLAN_LOCAL_DRAFTS.delete(state.id);
      this._editing = false; this._draft = null; this._outputOnly = false;
    }
    this.toggleAttribute("archived", Boolean(state?.archived));
    this.toggleAttribute("creating", Boolean(this._config?.creating));
    const managed = !!this._config?.cancelPlan;
    const editablePlan = managed && config && !state.archived && !this._config.creating;
    this.toggleAttribute("plan-paused", Boolean(editablePlan && !config.enabled));
    this.toggleAttribute("plan-editing", Boolean(managed && this._editing));
    this.$("[data-plan-controls]").hidden = !editablePlan || this._editing;
    this._summary.get("enabled").parentElement.hidden = managed;
    this.$("[data-edit]").hidden = this._editing;
    this.$("[data-edit]").disabled = !this._available;
    this.$("[data-editing]").hidden = !this._editing;
    const fullEdit = this._editing && !this._outputOnly;
    this.$("[data-change-device]").disabled = !this._available || this._saving;
    this.$("[data-editor]").toggleAttribute("data-output-only", this._outputOnly);
    this.$("[data-cancel-plan]").hidden = !fullEdit || !this._config?.cancelPlan || this._config.creating;
    this.$("[data-cancel-plan]").disabled = this._saving;
    this.$("[data-summary]").hidden = fullEdit;
    this.$("[data-editor]").hidden = !this._editing;
    this.$("[data-schedule-editor]").hidden = managed || !fullEdit;
    this.$("[data-week-info]").hidden = fullEdit;
    this.$("[data-week-editor]").hidden = !fullEdit;
    this.$("[data-week-note]").textContent = this._t(fullEdit ? "Editing · 24-hour time" : "24-hour time");
    if (config) {
      const artwork = this.$("[data-detail-cover]");
      artwork.hidden = !this._config?.planCovers;
      if (!artwork.hidden) artwork.configure(config, state.fallback_cover);
      this.$("[data-title]").textContent = config.name || this._t("Listening plan");
      this.$("[data-subtitle]").textContent = this._playlistLabel(config.playlist_uri);
      const summary = {playlist: this._playlistLabel(config.playlist_uri), track_repeats: config.track_repeats, group_rounds: config.group_rounds,
        resume: config.resume === "restart_track" ? "Restart current track" : "Continue from saved position", enabled: config.enabled ? "Enabled" : "Disabled",
        announcements: config.announcements === false ? "Off" : (config.announcement_language === "page" || !config.announcement_language
          ? config.page_language : config.announcement_language) === "zh" ? "Chinese" : "English voice",
        manual_time_mode: config.manual_time_mode === "shared" ? "Count toward daily target" : "Separate from daily target"};
      for (const [key, element] of this._summary) element.textContent = key === "playlist" ? summary[key] : this._t(String(summary[key] ?? "—"));
      for (const [day, elements] of this._weekRead) {
        const rule = config.days?.[day]; elements.item.classList.toggle("off", !rule?.enabled);
        elements.time.textContent = rule?.enabled ? rule.start : this._t("Off");
        elements.duration.textContent = rule?.enabled ? this._t("{count} min",{count:rule.minutes}) : "";
      }
    }
    this._renderRuntime();
    this._renderOutput();
    this._renderPlaylistOptions();
    this._renderEditorState();
    this._renderMessages();
  }

  noteOfflineAttempt(planId,playerId) { this._offlineAttempts.set(planId,playerId); }

  _renderPlaybackOutput(player, label, pendingAction, feedback) {
    const id = this._volumeTarget(), plan = this._config?.plan_id;
    const play = this.$("[data-play]"), actions = play.parentElement;
    const canPlay = !play.hidden && !feedback;
    if ((id && id !== this._offlineAttempts.get(plan)) || ["Starting", "Playing", "Completed"].includes(label))
      this._offlineAttempts.delete(plan);
    const failed = canPlay && !!id && this._offlineAttempts.has(plan);
    const device = this._device(id);
    const available = device.ready ?? player.available ?? device.available;
    const show = canPlay && !!id && (failed || available === false);
    const online = available === true;
    const openReceiver = failed && !online && device.this_browser === true;
    const warning = this.$("[data-play-warning]");
    warning.hidden = !show && !feedback?.warning;
    const title = !failed ? device.name + " · " + this._t("Offline")
      : this._t(online ? "{device} is online. Ready to retry." : "{device} is offline. Playback did not start.", {device:device.name});
    const text = feedback?.warning || (online ? "" : "⚠ ") + title;
    if (!warning.hidden && warning.textContent !== text) warning.textContent = text;
    actions.classList.toggle("has-warning", !warning.hidden);
    const help = this.$("[data-play-help]");
    help.hidden = !failed;
    if (failed) help.textContent = this._t(online ? "Select Retry playback to start."
      : device.ready !== undefined ? "Open the receiver on its device and enable audio."
      : "Check that the speaker is on and connected to your home network.");
    this.$("[data-play-dismiss]").hidden = !failed || !!pendingAction;
    this.$("[data-play-receiver]").hidden = !openReceiver || !!pendingAction;
    play.hidden ||= openReceiver && !pendingAction;
    play.textContent = this._t(pendingAction === "play" ? "Checking device…" : failed ? "Retry playback" : label === "Paused" ? "Resume" : "Listen now");
  }

  _renderTrackArt(progress) {
    const tile = this.$("[data-track-art]");
    tile.hidden = !this._config?.planCovers || !progress.track_name;
    const uri = tile.hidden ? "" : progress.track_uri || "";
    if (uri === tile.dataset.uri) return;
    tile.dataset.uri = uri;
    tile.querySelector("img")?.remove();
    tile.firstElementChild.hidden = false;
    if (!uri) return;
    const image = new Image();
    image.alt = "";
    image.onload = () => {
      if (tile.dataset.uri !== uri || !tile.contains(image)) return;
      tile.firstElementChild.hidden = true;
      image.hidden = false;
    };
    image.hidden = true;
    tile.append(image);
    image.src = "/api/library/track-cover?" + new URLSearchParams({uri});
  }

  _renderRuntime() {
    const state = this._payload || {}; const progress = state.progress || {};
    const session = state.session; const config = session?.config || state.session_config || state.config || {};
    const player = state.player || {};
    const label = this._available ? state.playback_state || "Ready" : "Unavailable";
    const pendingAction = this._pending.get(this._runtimePending)?.action;
    const feedback = this._available && this.playbackFeedback(state, this._language, pendingAction);
    this.$("[data-play-state]").textContent = feedback?.status || this.audioPhase(state, this._language) || this._t(label === "Playing" && state.playback_confirmed === false ? "Starting playback…" : label);
    this.$("[data-play-state]").classList.toggle("active", !feedback && label === "Playing" && state.playback_confirmed !== false);
    const choose = this.$("[data-choose-track]");
    choose.hidden = !this._config?.planTracks || !state.config?.playlist_uri || state.can_select_track === undefined || Boolean(state.archived || progress.completed);
    choose.disabled = choose.hidden || !this._available || !state.can_select_track || Boolean(
      this._saving || this._runtimePending || this._seekPending || state.playback_transition);
    choose.querySelector("span").textContent = this._t(pendingAction === "select_track" ? "Switching track…" : "Tracks");
    if (this._trackList && !this._trackListCurrent()) {
      this._closeTracks();
      this._error = "Playback or playlist changed. Reopen the track list.";
    }
    this._renderTrackArt(progress);
    this.$("[data-track]").textContent = progress.track_name || this._t(progress.completed ? "Plan completed" : "No track started");
    this.$("[data-track-playlist]").textContent = state.config ? this._playlistLabel(config.playlist_uri) : "";
    const count = Number(progress.track_count || 0); const completed = Boolean(progress.completed);
    this.$("[data-learning-track]").textContent = completed ? this._t("Completed") : count ? this._t("{current} of {total}",{current:Number(progress.track_index || 0) + 1,total:count}) : this._t("Not started");
    this.$("[data-learning-play]").textContent = count && !completed ? this._t("{current} of {total}",{current:Number(progress.repeat_index || 0) + 1,total:config.track_repeats || 1}) : "—";
    this.$("[data-learning-round]").textContent = completed ? this._t("{current} of {total}",{current:state.config?.group_rounds || 1,total:state.config?.group_rounds || 1}) : count ? this._t("{current} of {total}",{current:Number(progress.round_index || 0) + 1,total:config.group_rounds || 1}) : "—";
    const duration = Number(progress.track_duration || progress.duration || 0);
    const position = Number(progress.position || 0);
    const seekState = state.seek;
    if (this._seekPreview !== null && (this._seekContext !== seekState?.track_token || !this._canSeek())) {
      this._seekPreview = null; this._seekContext = null;
    }
    if (this._seekTarget && this._seekTarget.token !== seekState?.track_token && this._seekPending) {
      this._finishPending(this._seekPending, false, "The track changed before the position was confirmed. Check the current track and try again.", false);
    }
    const seekDuration = Number(seekState?.duration_seconds || duration);
    const maximum = Number.isFinite(seekDuration) ? Math.max(0, Math.floor(seekDuration - 1)) : 0;
    const reported = this._sliderValue("seek", seekState?.track_token, position);
    const shown = this._seekPreview ?? this._seekTarget?.position ?? reported;
    const seek = this.$("[data-seek]");
    if (seek.max !== String(Math.max(1, maximum))) seek.max = String(Math.max(1, maximum));
    const displayed = String(Math.min(maximum, Math.max(0, Math.floor(shown))));
    if (this._seekPreview === null && seek.value !== displayed) seek.value = displayed;
    this._updateRangeFill(seek);
    seek.disabled = !!state.archived || !this._canSeek() || maximum <= 0;
    seek.setAttribute("aria-valuetext", count && seekDuration > 0 ? this._t("{current} of {total}",{current:this._time(shown),total:this._time(seekDuration)}) : this._t("Track position unavailable"));
    if (this._seekPending) seek.setAttribute("aria-busy", "true"); else seek.removeAttribute("aria-busy");
    this.$("[data-position]").textContent = count ? seekDuration > 0 ? `${this._time(shown)} / ${this._time(seekDuration)}` : this._time(shown) : "—";
    this.$("[data-position]").classList.toggle("preview", this._seekPreview !== null || Boolean(this._seekPending));
    const daily = state.daily;
    // Remaining time rounds up, so credit only whole seconds on the same line.
    this.$("[data-daily-time]").textContent = daily ? this._t("{played} of {target} · {remaining} remaining",{played:this._time(Math.floor(daily.played_seconds)),target:this._time(daily.target_seconds),remaining:this._time(daily.remaining_seconds)}) : this._t("Not started");
    const dailyBar = this.$("[data-daily-bar]");
    dailyBar.hidden = !(daily?.target_seconds > 0);
    if (!dailyBar.hidden) {
      dailyBar.max = daily.target_seconds;
      dailyBar.value = daily.played_seconds;
    }
    this.$("[data-track-device]").textContent = config.player_id ? this._deviceLabel(config.player_id) : "";
    const showSession = !state.archived && (label === "Playing" || label === "Paused") && !!session;
    this.$("[data-session-block]").hidden = !showSession;
    if (showSession) {
      const independent = session.kind === "manual" && !session.shared;
      this.$("[data-session-kind]").textContent = this._t(independent ? "Manual session · independent" : session.kind === "manual" ? "Manual session · shared target" : "Current scheduled session");
      this.$("[data-session-time]").textContent = this._t("{remaining} remaining",{remaining:this._time(session.remaining_seconds)});
    }
    const nextLabel = this._nextLabel();
    this.$("[data-next]").textContent = nextLabel;
    this.$("[data-operation]").textContent = elMessage(this._language,state.message,state.message_label || state.status_message?.translations?.[this._language] || state.status || "—");
    const allowed = this._allowedActions(); const focused = this.shadowRoot.activeElement;
    this._skipAction = allowed.includes("undo_skip") ? "undo_skip" : "skip_today";
    const actions = {play: "play", pause: "pause", "skip-track": "skip_track", skip: this._skipAction};
    for (const [key, action] of Object.entries(actions)) {
      const button = this.$(`[data-${key}]`);
      const waiting = feedback?.waiting && feedback.action === action;
      button.hidden = feedback?.waiting ? !waiting : !allowed.includes(action);
      button.disabled = button.hidden || waiting || this._saving || Boolean(this._runtimePending) || Boolean(this._seekPending);
      const busy = waiting || (!button.hidden && action === pendingAction);
      button.classList.toggle("waiting-output", Boolean(waiting));
      button.classList.toggle("is-pending", busy && !waiting);
      if (busy) button.setAttribute("aria-busy", "true");
      else button.removeAttribute("aria-busy");
    }
    this._renderPlaybackOutput(player, label, pendingAction, feedback);
    this.$("[data-pause]").textContent = this._t("Pause");
    if (feedback) this.$(`[data-${feedback.action}]`).textContent = feedback.label;
    this.$("[data-skip-track]").textContent = this._t("Skip track");
    this.$("[data-skip]").textContent = this._t(this._skipAction === "undo_skip" ? "Undo skip" : "Skip today");
    this.$("[data-skip]").classList.toggle("undo", this._skipAction === "undo_skip");
    this.$("[data-skip]").setAttribute("aria-pressed", String(this._skipAction === "undo_skip"));
    if (focused?.matches("[data-play],[data-pause],[data-skip-track],[data-skip]") && focused.hidden) {
      this.$$('.playback-main>.actions button').find(button => !button.hidden && !button.disabled)?.focus({preventScroll: true});
    }
    const playerId = this._volumeTarget();
    const outputChanged = this._volumePlayerId !== playerId;
    if (outputChanged) { this._volumeOptimistic = null; this._volumePlayerId = playerId; }
    const level = this._volumeOptimistic ?? this._sliderValue("volume", player.available === false ? null : playerId, player.volume_level);
    const validLevel = typeof level === "number" && Number.isFinite(level);
    if (validLevel) this.$("[data-volume]").value = Math.max(0, Math.min(100, level));
    this.$("[data-volume-value]").textContent = validLevel ? `${Math.round(level)}%` : "—";
    this._updateRangeFill(this.$("[data-volume]"));
    this.$("[data-volume]").setAttribute("aria-valuetext", validLevel ? `${Math.round(level)}%` : this._t("Volume unavailable"));
    this.$("[data-volume]").disabled = !this._available || this._saving || !playerId || player.available === false || !validLevel || Boolean(this._volumePending);
  }

  _renderSchedule() {
    const config = this._payload?.config;
    const banner = this.$("[data-schedule-banner]");
    banner.hidden = !config; this.$("[data-schedule-table-head]").hidden = !config;
    if (!config) return;
    const editing = Boolean(this._editing && !this._outputOnly && this._draft);
    if (this._config?.cancelPlan) {
      // The household Plan page owns pausing. Keep the legacy HA editor independent.
      banner.hidden = true;
      this.$("[data-week-panel]").removeAttribute("data-schedule-preview");
      const rules = editing ? this._draft.days : config.days;
      const changed = editing && JSON.stringify(rules) !== JSON.stringify(config.days);
      const hint = !config.enabled ? "Your weekly schedule will apply when the plan resumes."
        : !Object.values(rules).some(day => day.enabled) ? editing ? "Select days for scheduled listening." : "On demand only"
        : changed ? "Schedule changes not saved" : "";
      this.$("[data-schedule-summary]").textContent = this._t(hint);
      this.$("[data-schedule-table-head]").hidden = !hint;
      return;
    }
    const saved = Boolean(config.enabled), draft = editing ? Boolean(this._draft.enabled) : saved;
    const pending = editing && draft !== saved;
    const state = pending ? draft ? "pending-on" : "pending-off" : saved ? "on" : "off";
    const savedDays = Object.values(config.days || {}).some(day => day?.enabled);
    const scheduleDirty = editing && (pending || JSON.stringify(this._draft.days) !== JSON.stringify(config.days));
    banner.dataset.state = state;
    this.$("[data-week-panel]").dataset.schedulePreview = draft ? "on" : "off";
    this.$("[data-schedule-banner-icon]").setAttribute("icon", pending ? "mdi:clock-outline" : saved ? "mdi:calendar-check-outline" : "mdi:calendar-remove-outline");
    this.$("[data-schedule-title]").textContent = this._t(pending
      ? draft ? "Scheduled playback will be enabled" : "Scheduled playback will be disabled"
      : saved ? "Scheduled playback is enabled" : "Scheduled playback is disabled");
    this.$("[data-schedule-description]").hidden = !editing;
    this.$("[data-schedule-description]").textContent = this._t(pending
      ? draft ? "Save the plan to enable scheduled playback. Listen now remains available." : "Your saved schedule remains enabled until you save the plan."
      : !saved ? "Scheduled playback is off. Listen now remains available."
      : savedDays ? "Playback follows your saved schedule. Listen now is also available."
      : "No days are enabled in the saved schedule. Listen now remains available.");
    const summary = scheduleDirty
      ? saved && savedDays ? "Changes not saved · Saved schedule active" : !saved ? "Changes not saved · Scheduling off" : "Schedule changes not saved"
      : !saved ? "Saved · Not active" : savedDays ? "Saved · Scheduling active" : "Saved · No playback days";
    this.$("[data-schedule-summary]").textContent = this._t(summary);
    const action = this.$("[data-schedule-toggle]");
    action.textContent = this._t(pending ? draft ? "Undo enable" : "Undo disable" : saved ? "Disable schedule" : "Enable schedule");
    action.disabled = !editing || this._saving || !this._available;
    this.$('[name="enabled"]').checked = draft;
  }

  _estimateTime(seconds) {
    const n = Math.round(seconds), minutes = Math.floor(n / 60);
    if (minutes >= 60) return this._t("{hours}h {minutes}m", {hours:Math.floor(minutes/60), minutes:minutes%60});
    if (minutes) return this._t("{minutes}m {seconds}s", {minutes, seconds:n%60});
    return this._t("{seconds}s", {seconds:n});
  }

  _renderEstimate() {
    const section = this.$("[data-estimate]");
    const load = this._payload?.archived ? null : this._config?.estimate;
    section.hidden = !load || !this._payload?.config;
    if (section.hidden) { clearTimeout(this._estimateTimer); this._estimateRequest = null; return; }
    const preview = this._editing && !this._outputOnly;
    const {playlist_uri, enabled, track_repeats, group_rounds, days} = preview ? this._draft : this._payload.config;
    const settings = {playlist_uri, enabled, track_repeats, group_rounds, days, reset:preview && this._pendingReset};
    const id = this._config.plan_id;
    const key = JSON.stringify([id, settings, this._payload.playback_state, this._payload.revision, this._payload.seek?.track_token, this._payload.progress?.track_index]);
    let request = this._estimateRequest;
    const changed = request?.key !== key;
    if (changed || Date.now() >= request.refreshAt) {
      clearTimeout(this._estimateTimer);
      request = {key, result:changed ? null : request.result, refreshAt:Infinity};
      this._estimateRequest = request;
      this._estimateTimer = setTimeout(async () => {
        try { request.result = await load(id, settings); }
        catch { request.result = {reason:"unavailable"}; }
        if (this._estimateRequest !== request) return;
        request.refreshAt = Date.now() + (this._payload?.playback_state === "Playing" ? 10000 : 60000);
        this._renderEstimate();
      }, 180);
    }
    const data = request.result;
    const reasons = {empty:"This playlist is empty.", unknown_duration:"Some track durations are unknown.",
      no_playlist:"Choose a playlist to estimate.", invalid:"Check the repeat counts and weekly times.",
      disabled:this._config?.cancelPlan ? "Plan paused" : "Schedule disabled", no_days:"No scheduled days", complete:"Plan completed", over_ten_years:"Beyond 10 years"};
    this.$("[data-estimate-preview]").hidden = !preview;
    const known = Number.isFinite(data?.total);
    const message = this.$("[data-estimate-message]");
    message.hidden = known;
    this.$("[data-estimate-values]").hidden = !known;
    if (!known) {
      message.textContent = this._t(data ? reasons[data.reason] || "Estimate unavailable" : "Estimating…");
      return;
    }
    this.$("[data-estimate-total]").textContent = this._estimateTime(data.total);
    const percent = data.remaining > 0 ? Math.min(99, Math.floor(data.done / data.total * 100)) : 100;
    this.$("[data-estimate-done]").textContent = this._estimateTime(data.done) + " · " + percent + "%";
    section.querySelector("progress").value = percent;
    this.$("[data-estimate-left]").textContent = this._estimateTime(data.remaining);
    let finish = this._t(reasons[data.reason] || "Estimate unavailable");
    if (data.date) {
      const date = new Intl.DateTimeFormat(this._language === "zh-Hans" ? "zh-CN" : "en", {
        timeZone:"UTC",year:"numeric",month:"short",day:"numeric"
      }).format(new Date(data.date + "T12:00:00Z"));
      finish = this._t(data.days === 0 ? "Today" : data.days === 1 ? "Tomorrow" : "In {days} days", {days:data.days}) + " · " + date;
    }
    this.$("[data-estimate-finish]").textContent = finish;
  }

  _renderEditorState() {
    this._renderSchedule();
    this._renderEstimate();
    const picker = this.$("cq-cover-picker");
    picker.hidden = !this._config?.planCovers || !this._editing || this._outputOnly || !this._draft;
    if (!picker.hidden) picker.configure(this._draft, this._payload.fallback_cover, this._language, this._saving || !this._available);
    if (!this._editing || !this._draft) {
      this._clearFieldError();
      this.$("[data-settings-state]").textContent = this._t(this._payload?.save_label || "Saved");
      return;
    }
    if (!this._outputOnly && this._draft.announcement_language === "page") {
      const scheduleEdit = this._draft.enabled !== this._baseConfig.enabled
        || JSON.stringify(this._draft.days) !== JSON.stringify(this._baseConfig.days);
      const sameVoice = this._draft.announcements === this._baseConfig.announcements
        && this._draft.announcement_language === this._baseConfig.announcement_language;
      this._draft.page_language = scheduleEdit && sameVoice && !this._config.creating
        ? this._baseConfig.page_language : this._language === "zh-Hans" ? "zh" : "en";
    }
    const playlistReset = this._playlistReset();
    const reset = this._pendingReset || playlistReset;
    this.$("[data-settings-state]").textContent = this._t(this._saving ? "Saving…" : this._outputOnly ? "Changing device" : "Editing");
    this.$("[data-dirty]").textContent = this._t(this._saving ? "Waiting for confirmation…" : this._pendingReset ? "Progress reset pending" : playlistReset ? "Playlist change resets progress" : this._dirty() ? "Unsaved changes" : this._outputNeedsSwitch() ? "Output switch pending" : this._receiverConfirmationPending() ? "Output selection pending" : "No changes yet");
    this.$("[data-save]").textContent = this._t(this._saving ? "Saving…" : this._outputOnly ? "Save" : reset ? "Save and reset" : "Save plan");
    this.$("[data-save]").classList.toggle("danger", reset);
    this.$("[data-save]").disabled = !this._available || this._saving || this._receiverUnresolved() || !(this._dirty() || this._outputNeedsSwitch() || this._receiverConfirmationPending());
    if (this._outputOnly && (Number(this._payload?.revision) !== this._baseRevision
        || (!this._receiverConfirmationPending() && this.$('[name="player_id"]').selectedOptions[0]?.disabled))) {
      this.$("[data-save]").disabled = true;
    }
    this.$("[data-cancel]").disabled = this._saving;
    this.$("[data-reload]").disabled = this._saving || !this._available;
    this.$("[data-conflict]").hidden = !this._available || Number(this._payload?.revision || 0) === this._baseRevision;
    this.$("[data-reset]").textContent = this._t(this._pendingReset ? "Keep current progress" : "Reset learning progress…");
    this.$("[data-reset]").classList.toggle("danger", !this._pendingReset);
    this.$("[data-reset]").disabled = this._saving;
    this.$("[data-reset-notice]").hidden = !this._pendingReset;
    this.$("[data-manual-help]").textContent = this._t(this._draft.manual_time_mode === "shared"
      ? "Manual playback counts toward today's remaining target. Learning progress is always shared."
      : "Each new manual session uses today's configured duration. Resume keeps its remaining time. Learning progress is always shared.");
    for (const field of this._editorFields()) field.disabled = this._saving || !this._available;
    this.$('[name="announcement_language"]').closest("label").hidden = !this._draft.announcements;
    this.$('[name="announcement_language"]').disabled ||= !this._draft.announcements;
    this.$('[data-voice-help]').hidden = this._draft.announcement_language !== "page";
    for (const [path, field] of this._weekFields) {
      const [day, kind] = path.split(".");
      field.disabled = this._saving || !this._available || (kind !== "enabled" && !this._draft.days[day].enabled);
    }
    this._updateFieldError();
    this._cacheDraft();
  }

  _renderMessages() {
    const source = this._error || (this._available ? this._payload?.error_message || this._payload?.error : "");
    const error = elMessage(this._language,source);
    this.$("[data-error]").textContent = error; this.$("[data-error]").hidden = !error || this._outputOnly || Boolean(this._saveRejection);
    this.$("[data-output-save-error]").textContent = error;
    this.$("[data-output-save-error]").hidden = !this._outputOnly || !error || Boolean(this._saveRejection);
    let notice = this._notice;
    if (!this._available) notice = "The listening service is unavailable. Reconnect before changing the plan or playback.";
    else if (!this._editing && EL_PLAN_LOCAL_DRAFTS.has(this._config?.plan_id)) notice = "Unsaved edits are stored on this browser. Select Edit plan to review them.";
    else if (!this._editing && this._payload?.dirty) notice = "A pending selection is waiting for review. Select Edit plan to review and save it.";
    this.$("[data-notice]").textContent = this._t(notice || ""); this.$("[data-notice]").hidden = !notice;
  }
}

if (!customElements.get("english-listening-plan-card")) {
  customElements.define("english-listening-plan-card", EnglishListeningPlanCard);
}
// A localized Library entry replaces the old static markdown/URL-button pair.
// It shares the module, so HA needs only its existing content-hashed resource.
class EnglishListeningLibraryCard extends HTMLElement {
  constructor() {
    super();this.attachShadow({mode:"open"});this._language="en";
    this.shadowRoot.innerHTML=`<style>
      :host { display:block; color:var(--primary-text-color); font:400 14px/1.5 var(--paper-font-body1_-_font-family,Roboto,Arial,sans-serif); }
      ha-card { display:block; padding:22px; border:1px solid var(--ha-card-border-color,var(--divider-color)); border-radius:12px; box-shadow:none; }
      h1 { margin:0 0 12px; font-size:22px; font-weight:500; }
      p { margin:8px 0; color:var(--secondary-text-color); }
      button { display:inline-flex; align-items:center; gap:8px; min-height:44px; margin-top:14px; padding:8px 14px; border:1px solid var(--divider-color); border-radius:7px; background:var(--primary-color); color:var(--text-primary-color,#fff); font:inherit; cursor:pointer; }
      ha-icon { --mdc-icon-size:20px; }
      button:focus-visible { outline:2px solid var(--primary-color); outline-offset:3px; }
      [data-error] { color:var(--error-color); }
      [hidden] { display:none!important; }
    </style><ha-card><h1 data-title></h1><p data-description></p><p data-help></p><button type="button" data-open><ha-icon icon="mdi:folder-open-outline" aria-hidden="true"></ha-icon><span data-label></span></button><p data-error role="alert" hidden></p></ha-card>`;
    this.shadowRoot.querySelector('[data-open]').addEventListener('click',()=>{
      let opened=false;
      try { opened=elOpenLibrary(this._config.content_url,this._language); } catch (_) { /* Show a localized actionable failure. */ }
      this._failed=!opened;this._render();
    });
    this._render();
  }
  setConfig(config) {
    if (!config?.content_url) throw new Error("English Listening Library requires content_url.");
    this._config={...config};
  }
  set hass(hass) { this._language=EL_LANGUAGE(hass.language || hass.locale?.language);this.lang=this._language;elLibraryLanguage(this._language);this._render(); }
  getCardSize() { return 4; }
  _render() {
    const text={title:"Library",description:"Browse existing playlists, or upload audio files and ZIP collections.",help:"After adding audio, select its playlist in a plan and save.",label:"Browse playlists / Add audio",error:"Could not open the library. Allow this page to open a new tab and try again."};
    for (const [key,value] of Object.entries(text)) this.shadowRoot.querySelector(`[data-${key}]`).textContent=elText(this._language,value);
    this.shadowRoot.querySelector('[data-error]').hidden=!this._failed;
  }
}
if (!customElements.get("english-listening-library-card")) customElements.define("english-listening-library-card",EnglishListeningLibraryCard);
window.customCards = window.customCards || [];
if (!window.customCards.some(card => card.type === "english-listening-plan-card")) {
  window.customCards.push({type: "english-listening-plan-card", name: "English Listening plan", description: "Family listening schedules, playback, and saved learning progress."});
}
