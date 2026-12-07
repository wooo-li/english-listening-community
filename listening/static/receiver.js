import {observeTheme} from './theme.js';
import {getLocale, setLocalePreference, subscribeLocale} from './locale.js';
import {getBrowserRef, RECEIVER_WINDOW_NAME} from './receiver-identity.js';
import {ReceiverAudio, receiverIdentity} from './receiver-audio.js';

const $ = id => document.getElementById(id);
const strings = {
  en: {brand:'CuckooCue',language:'Language',automatic:'Automatic',receiver:'Local receiver',title:'Listen on this device',
    now:'Now receiving',volume:'Volume',enable:'Enable audio',reconnect:'Reconnect',disconnect:'Disconnect',
    back:'Back to listening controls',idle:'Audio not enabled',connecting:'Connecting…',ready:'Ready to receive',
    receiving:'Receiving audio',offline:'Receiver disconnected',blocked:'Enable audio to reconnect',nothing:'Nothing playing',
    idleDetail:'Select Enable audio, then return to your plan and save. Keep this receiver page open; closing it disconnects playback. Enabling audio does not start listening.',
    connectingDetail:'Connecting and verifying this device.',readyDetail:'Start or resume listening from your plan.',
    recoveringDetail:'Reconnecting this device automatically. Playback will stay paused.',
    receivingDetail:'Playback and learning progress are controlled by your plan.',
    offlineDetail:'Progress and remaining time are kept. Reconnect, then resume from your plan.',
    blockedDetail:'Your browser paused audio. Enable audio here, then resume from your plan.',
    keepOpen:'Keep this page open and this device awake.',
    embeddedKeepOpen:'Keep the listening control page open and this device awake. Returning to the plan only hides this panel; the receiver stays connected.',
    embeddedIdleDetail:'Select Enable audio, then return to your plan and save. You can hide this panel without disconnecting the receiver.',
    mobileNote:'Mobile foreground playback is experimental. Lock-screen and background playback have not been verified.',
    duplicate:'This receiver is already open. Return to its existing tab.',
    occupied:'This receiver still has an existing connection. Close any other receiver page, or wait briefly and reconnect.',
    failed:'The receiver could not connect. Check the connection and try again.',
    unsupported:'This browser cannot enable the required audio features. Try a current Chrome, Edge or Safari browser.',
    storage:'Allow browser storage to connect this receiver.',rejected:'This stream is no longer owned by the listening plan. Resume from the plan.',
    lease:'Connection lost. Reconnect, then resume from your plan.'},
  'zh-Hans': {brand:'布谷铃 · CuckooCue',language:'界面语言',automatic:'跟随浏览器',receiver:'本机接收端',title:'在当前设备播放',
    now:'正在接收',volume:'音量',enable:'启用声音',reconnect:'重新连接',disconnect:'断开连接',
    back:'返回熏听控制',idle:'尚未启用声音',connecting:'正在连接…',ready:'已就绪，可接收播放',
    receiving:'正在接收音频',offline:'接收端已断开',blocked:'请启用声音以重新连接',nothing:'尚未播放',
    idleDetail:'请先点击“启用声音”，再返回计划保存。请保持接收页打开，关闭它会断开本机播放。启用声音不会开始播放。',connectingDetail:'正在连接并验证当前设备。',
    recoveringDetail:'正在自动重新连接当前设备，播放会保持暂停。',
    readyDetail:'请从计划中开始或继续熏听。',receivingDetail:'播放和学习进度由熏听计划控制。',
    offlineDetail:'进度和剩余时间已保留。请重新连接，再从计划中继续。',
    blockedDetail:'浏览器已暂停声音。请在此启用声音，再从计划中继续。',keepOpen:'请保持此页面打开，并让当前设备保持唤醒。',
    embeddedKeepOpen:'请保持熏听控制页打开，并让当前设备保持唤醒。返回计划只会收起此面板，接收端会保持连接。',
    embeddedIdleDetail:'请先点击“启用声音”，再返回计划保存。收起此面板不会断开接收端。',
    mobileNote:'手机和平板的前台播放为实验支持，锁屏和后台播放尚未验证。',
    duplicate:'本机接收端已在另一页面打开，请返回原来的接收页。',
    occupied:'此接收端仍有连接占用。请关闭其他接收页面，或稍后重新连接。',
    failed:'接收端连接失败，请检查连接后重试。',
    unsupported:'当前浏览器无法启用所需的音频功能，请使用较新的 Chrome、Edge 或 Safari。',
    storage:'请允许浏览器存储，才能连接本机接收端。',rejected:'当前音频流已不属于熏听计划，请从计划中继续播放。',
    lease:'连接已断开，请重新连接，再从计划中继续。'}
};
const mobile = /iPhone|iPad|iPod|Android/.test(navigator.userAgent)
  || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const platform = /iPhone/.test(navigator.userAgent) ? 'iPhone' : /iPad/.test(navigator.userAgent)
  || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1) ? 'iPad'
  : /Android/.test(navigator.userAgent) ? 'Android' : /Mac/.test(navigator.platform) ? 'Mac'
  : /Win/.test(navigator.platform) ? 'Windows' : 'Browser';
const browser = /Edg\//.test(navigator.userAgent) ? 'Edge' : /Chrome|Chromium/.test(navigator.userAgent)
  ? 'Chrome' : /Safari/.test(navigator.userAgent) ? 'Safari' : 'Browser';
const deviceName = `${platform} · ${browser}`;
const embedded = window.parent !== window && new URL(location.href).searchParams.get('embedded') === '1';
let state = 'idle', errorKey = '', busy = false, epoch = 0, generation = null;
let audio = null, socket = null, heartbeat = null, lastAlive = 0, verified = false;
let wakeRefreshPending = false;
// Intent is local to this document, never restored from storage on page load.
const retryDelays = [1000, 2000, 4000, 8000, 15000];
let wanted = false, recoveryBlocked = false, frozen = false, retryCount = 0, retryTimer = null;
let requestAbort = null, networkOnline = navigator.onLine !== false, visibility = document.visibilityState;
let channel;
try { channel = new BroadcastChannel('english-listening.receiver.lifecycle'); } catch (_) {}
try { if (!window.name || window.name === RECEIVER_WINDOW_NAME) window.name = RECEIVER_WINDOW_NAME; } catch (_) {}
const controlsWindowName = 'english-listening-controls:' + encodeURIComponent(location.origin);
$('back-controls').target = controlsWindowName;
function t(key) { return strings[getLocale().language][key] || key; }
function notify() {
  const message = {type:'english-listening:receiver-changed'};
  try { if (embedded) window.parent.postMessage(message, location.origin); } catch (_) {}
  try { if (window.opener && !window.opener.closed) window.opener.postMessage(message, location.origin); } catch (_) {}
  try { channel?.postMessage(message); } catch (_) {}
}
function draw() {
  const locale = getLocale();
  document.documentElement.lang = locale.language;
  document.title = `${t('receiver')} · ${t('brand')}`;
  document.querySelectorAll('[data-i18n]').forEach(node => node.textContent = t(node.dataset.i18n));
  $('language-select').setAttribute('aria-label', t('language'));
  $('language-select').value = locale.preference;
  $('device-name').textContent = deviceName;
  $('receiver-card').dataset.state = state;
  $('receiver-status').textContent = t(state);
  $('receiver-detail').textContent = t(retryTimer !== null ? 'recoveringDetail'
    : embedded && state === 'idle' ? 'embeddedIdleDetail' : `${state}Detail`);
  const metadata = audio?.state?.serverState?.metadata;
  $('current-track').textContent = state === 'receiving' && metadata?.title ? metadata.title : t('nothing');
  $('receiver-error').textContent = errorKey && retryTimer === null ? t(errorKey) : '';
  $('enable-audio').hidden = busy || verified;
  $('enable-audio').disabled = busy;
  $('enable-audio').textContent = t(state === 'idle' || state === 'blocked' ? 'enable' : 'reconnect');
  $('disconnect-receiver').hidden = !busy && !verified && !wanted;
  $('receiver-volume').disabled = !verified;
  if (audio && verified) {
    $('receiver-volume').value = audio.core.volume;
    $('volume-value').textContent = `${audio.core.volume}%${audio.core.muted ? ' · 🔇' : ''}`;
  } else $('volume-value').textContent = '—';
  $('keep-open').textContent = t(embedded ? 'embeddedKeepOpen' : 'keepOpen') + (mobile ? ' ' + t('mobileNote') : '');
}
async function api(path, body, signal) {
  const response = await fetch(path, {method:'POST', credentials:'same-origin',
    headers:{'Content-Type':'application/json','X-Requested-With':'EnglishListening'}, body:JSON.stringify(body),signal});
  if (response.status === 401) { clearIntent(); location.replace('/?return_to=receiver'); throw new Error('signed_out'); }
  if (!response.ok) throw new Error(response.status === 409 ? 'duplicate'
    : response.status === 400 || response.status === 403 ? 'protocol' : 'failed');
  return response.json();
}
function send(kind, fields = {}) {
  if (socket?.readyState === WebSocket.OPEN && generation) {
    socket.send(JSON.stringify({$receiver:kind, generation, ...fields}));
  }
}
function report() { if (audio && generation) send('telemetry', audio.telemetry()); }
function wake(renew = false) {
  if (verified && !frozen && networkOnline) {
    // A delayed background timer is not evidence that the native WebSocket
    // died. Refresh audio eligibility before asking Controls to fetch it.
    if (!wakeRefreshPending) { wakeRefreshPending = true; report(); }
    return;
  }
  recover(renew);
}
function cancelRetry() { clearTimeout(retryTimer); retryTimer = null; }
function clearIntent() {
  wanted = false; recoveryBlocked = false; retryCount = 0; cancelRetry();
}
function recover(renew = false) {
  if (!wanted || recoveryBlocked || frozen || !networkOnline || busy || verified || retryTimer !== null) return;
  if (renew && retryCount >= retryDelays.length) retryCount = 0;
  if (retryCount >= retryDelays.length) return;
  retryTimer = setTimeout(() => {
    retryTimer = null;
    if (!wanted || recoveryBlocked || frozen || !networkOnline || busy || verified) { draw(); return; }
    ++retryCount;
    void connect(true);
  }, retryDelays[retryCount]);
  draw();
}
function stop(nextState = 'offline', reason = '', terminal = false) {
  ++epoch;
  cancelRetry();
  clearInterval(heartbeat); heartbeat = null;
  verified = false; busy = false; generation = null;
  wakeRefreshPending = false;
  // Close rendering first, before any network work or UI message.
  const previousAudio = audio, previousSocket = socket, previousRequest = requestAbort;
  audio = null; socket = null; requestAbort = null;
  previousAudio?.close();
  previousSocket?.close();
  previousRequest?.abort();
  if (terminal) recoveryBlocked = true;
  state = nextState; errorKey = reason;
  draw(); notify(); recover();
}
function audioLost(reason) {
  stop(reason === 'audio_suspended' ? 'blocked' : 'offline',
    reason === 'stream_verification_timeout' ? 'failed' : '');
}
async function connect(automatic = false) {
  if (busy || verified) return;
  if (automatic && (!wanted || recoveryBlocked || frozen || !networkOnline)) return;
  cancelRetry();
  if (!automatic) { recoveryBlocked = false; retryCount = 0; }
  const attempt = ++epoch;
  busy = true; errorKey = ''; state = 'connecting'; draw();
  let ownAudio;
  try {
    const browserRef = getBrowserRef(), receiverId = receiverIdentity();
    const marker = 'el-receiver/2.' + Array.from(crypto.getRandomValues(new Uint8Array(16)),
      byte => byte.toString(16).padStart(2, '0')).join('');
    let ownSocket;
    const adopted = {
      get readyState() { return ownSocket?.readyState ?? WebSocket.CONNECTING; },
      get binaryType() { return ownSocket?.binaryType ?? 'arraybuffer'; },
      set binaryType(value) { if (ownSocket) ownSocket.binaryType = value; },
      send(data) { ownSocket.send(data); }, close(...args) { ownSocket?.close(...args); },
      onopen:null,onmessage:null,onerror:null,onclose:null,
    };
    // Manual attempts construct/resume directly in this page's Enable gesture.
    // Automatic attempts use its earlier consent and fall back if audio is blocked.
    ownAudio = new ReceiverAudio({transport:adopted, name:deviceName, marker,
      onLost: reason => { if (attempt === epoch) audioLost(reason); },
      onState: () => { if (attempt === epoch) draw(); },
      onStream: (stream, permit) => {
        if (attempt === epoch) send('stream_check', {permit_id:permit,stream_id:stream});
      }});
    // A constructor can synchronously report loss before its result is assigned.
    if (attempt !== epoch) { ownAudio.close(); return; }
    audio = ownAudio;
    let unlockDeadline;
    try {
      await Promise.race([ownAudio.unlocked, new Promise((_, reject) => {
        unlockDeadline = setTimeout(() => reject(new Error('audio_blocked')), 2000);
      })]);
    } finally { clearTimeout(unlockDeadline); }
    if (attempt !== epoch) return;
    if (ownAudio.context.state !== 'running') throw new Error('audio_blocked');
    if (!automatic) wanted = true;
    const controller = new AbortController(); requestAbort = controller;
    const requestDeadline = setTimeout(() => controller.abort(), 10000);
    let ticket;
    try {
      ticket = await api('/api/receivers/ticket', {browser_ref:browserRef,
        receiver_id:receiverId,name:deviceName,connection_marker:marker}, controller.signal);
    } finally {
      clearTimeout(requestDeadline);
      if (requestAbort === controller) requestAbort = null;
    }
    if (attempt !== epoch) return;
    generation = ticket.generation;
    ownSocket = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/api/receivers/transport`);
    socket = ownSocket; ownSocket.binaryType = 'arraybuffer';
    await new Promise((resolve, reject) => {
      const deadline = setTimeout(() => reject(new Error('failed')), 10000);
      ownSocket.onopen = () => ownSocket.send(JSON.stringify({$receiver:'admit',ticket:ticket.ticket,browser_ref:browserRef}));
      ownSocket.onerror = () => { clearTimeout(deadline); reject(new Error('failed')); };
      ownSocket.onclose = () => { clearTimeout(deadline); reject(new Error('failed')); };
      ownSocket.onmessage = event => {
        try {
          const answer = JSON.parse(event.data);
          if (answer.$receiver !== 'admitted' || answer.generation !== generation
              || answer.receiver_id !== receiverId || answer.connection_marker !== marker) throw new Error('failed');
          clearTimeout(deadline); resolve();
        } catch (_) { clearTimeout(deadline); reject(new Error('failed')); }
      };
    });
    if (attempt !== epoch) return;
    ownSocket.onmessage = event => {
      if (attempt !== epoch) return;
      try {
        let frame;
        if (typeof event.data === 'string') frame = JSON.parse(event.data);
        if (frame && '$receiver' in frame) {
          if (frame.generation !== generation) return;
          if (frame.$receiver === 'verified') {
            verified = true; busy = false; retryCount = 0; state = 'ready'; draw(); notify(); report();
          } else if (frame.$receiver === 'alive') {
            lastAlive = performance.now();
            if (wakeRefreshPending) { wakeRefreshPending = false; notify(); }
          }
          else if (frame.$receiver === 'announcement') {
            ownAudio.announce(frame.cue_id, frame.language, frame.cue).then(ok => {
              if (attempt === epoch) send('announcement_done', {cue_id:frame.cue_id, ok});
            });
          } else if (frame.$receiver === 'cancel_announcement') {
            ownAudio.cancelAnnouncement(frame.cue_id);
          } else if (frame.$receiver === 'prepare') {
            ownAudio.prepare(frame.permit_id);
            send('prepared', {permit_id:frame.permit_id});
            report();
          } else if (frame.$receiver === 'stream_allowed') {
            if (frame.permit_id !== ownAudio.permit || frame.stream_id !== ownAudio.awaitingStream) return;
            ownAudio.allowStream(frame.stream_id, frame.permit_id, frame.allowed === true);
            if (!frame.allowed) { state = 'ready'; errorKey = 'rejected'; }
            else { state = 'receiving'; errorKey = ''; }
            draw(); report();
          } else if (frame.$receiver === 'revoke') {
            if (ownAudio.permit !== frame.permit_id) return;
            ownAudio.revoke();
            if (verified) state = 'ready';
            draw(); report();
          } else if (frame.$receiver === 'error') {
            // Only bounded application-owned codes select recovery copy. Never
            // render upstream messages, protocol payloads or unknown reasons.
            const reason = frame.reason_code === 'ma_already_connected' ? 'occupied'
              : frame.reason_code === 'duplicate_receiver' ? 'duplicate' : 'failed';
            stop('offline', reason, true);
          }
          return;
        }
        adopted.onmessage?.(event);
      } catch (_) { stop('offline', 'failed', true); }
    };
    ownSocket.onerror = event => adopted.onerror?.(event);
    ownSocket.onclose = event => {
      adopted.onclose?.(event);
      if (attempt === epoch) stop('offline');
    };
    lastAlive = performance.now();
    heartbeat = setInterval(() => {
      if (attempt !== epoch) return;
      // Browser background timers may run tens of seconds late. An idle,
      // verified receiver keeps its native ping/pong transport; active audio
      // and unverified handshakes retain the strict application lease.
      if ((!verified || ownAudio.permit !== null) && performance.now() - lastAlive > 5000) {
        stop('offline', 'lease'); return;
      }
      report();
    }, 1000);
    await ownAudio.connect();
    // client/init must be the first post-admission frame. SDK adopt sends it
    // before resolving; telemetry may then share the established transport.
    report();
  } catch (error) {
    if (attempt === epoch) {
      const blocked = error.name === 'NotAllowedError' || error.message === 'audio_blocked';
      const reason = error.message === 'duplicate' ? 'duplicate'
        : /storage/i.test(error.message) ? 'storage' : error.message === 'unsupported' ? 'unsupported' : 'failed';
      stop(blocked ? 'blocked' : 'offline', blocked ? '' : reason,
        blocked || ['duplicate','storage','unsupported'].includes(reason) || error.message === 'protocol');
    }
  } finally {
    if (attempt !== epoch && ownAudio !== audio) ownAudio?.close();
  }
}
$('enable-audio').addEventListener('click', () => { void connect(); });
$('disconnect-receiver').addEventListener('click', () => {
  // SDK close sends its encrypted client/goodbye before closing the socket.
  // An application disconnect frame would close the relay ahead of that
  // farewell, leaving MA's old receiver online and rejecting a reconnect.
  report(); clearIntent(); stop('offline');
});
$('receiver-volume').addEventListener('input', event => {
  if (audio && verified) { audio.core.setVolume(Number(event.target.value)); draw(); }
});
$('language-select').addEventListener('change', event => setLocalePreference(event.target.value));
$('back-controls').addEventListener('click', event => {
  if (embedded) {
    event.preventDefault();
    window.parent.postMessage({type:'english-listening:receiver-return'}, location.origin);
    return;
  }
  // A browser may silently ignore opener.focus(), especially inside an overlay.
  // Keep the native link activation: target the opener's current document with a
  // fragment-only navigation, retaining its unsaved edit form and this audio tab.
  const link = event.currentTarget;
  link.href = '/'; link.target = controlsWindowName;
  try {
    if (window.opener && !window.opener.closed && window.opener.location.origin === location.origin
        && window.opener.location.pathname !== '/receiver') {
      if (!window.opener.name || /^_(blank|self|parent|top)$/i.test(window.opener.name)
          || window.opener.name === RECEIVER_WINDOW_NAME) {
        const suffix = Array.from(crypto.getRandomValues(new Uint32Array(2)), value => value.toString(16)).join('-');
        window.opener.name = controlsWindowName + ':' + suffix;
      }
      const target = new URL(window.opener.location.href);
      // Even an empty fragment is a same-document navigation; navigating to a
      // fragmentless identical URL would reload Controls and discard its draft.
      if (!target.href.includes('#')) target.href += '#';
      link.target = window.opener.name;
      link.href = target.href;
    }
  } catch (_) { /* The ordinary named-tab link remains a usable fallback. */ }
});
observeTheme(theme => {
  document.documentElement.dataset.theme = theme;
  const mark = '/static/icons/cuckoo-' + theme + '.svg';
  $('brand-mark').src = mark;
  document.querySelector('link[rel="icon"][sizes="any"]').href = mark;
  document.querySelector('meta[name="theme-color"]').content = getComputedStyle(document.documentElement).getPropertyValue('--canvas').trim();
});
subscribeLocale(draw);
window.addEventListener('pagehide', event => {
  frozen = true;
  if (!event.persisted) clearIntent();
  stop('offline');
});
document.addEventListener('freeze', () => { frozen = true; stop('offline'); });
document.addEventListener('resume', () => { const thawed = frozen; frozen = false; wake(thawed); });
window.addEventListener('pageshow', event => {
  if (event.persisted) { const thawed = frozen; frozen = false; wake(thawed); }
});
window.addEventListener('offline', () => {
  networkOnline = false;
  if (wanted || busy || verified) stop('offline', 'lease');
});
window.addEventListener('online', () => {
  const restored = !networkOnline; networkOnline = navigator.onLine !== false; wake(restored);
});
document.addEventListener('visibilitychange', () => {
  const returned = visibility !== 'visible' && document.visibilityState === 'visible';
  visibility = document.visibilityState;
  wake(returned);
});
window.addEventListener('focus', () => wake());
draw();
