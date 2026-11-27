import {SendspinCore, AudioScheduler, loadSendspinClientIdentity} from '@sendspin/sendspin-js';

const $ = id => document.getElementById(id);
const storage = {
  getItem: key => localStorage.getItem('listening-poc.' + key),
  setItem: (key, value) => localStorage.setItem('listening-poc.' + key, value),
  removeItem: key => localStorage.removeItem('listening-poc.' + key),
};
let core, scheduler, socket, generation, connectionMarker, renderAllowed = false, timer, busy = false, localEpoch = 0;
let decodedFrames = 0, renderedFrames = 0, droppedFrames = 0, submittedSamples = 0, peak = 0;
const receiverId = loadSendspinClientIdentity(storage).clientId;
const audioState = () => scheduler?.getAudioContext()?.state ?? 'none';
$('identity').textContent = receiverId;
window.receiverDiagnostics = () => ({receiverId, generation, connectionMarker, renderAllowed, audioState: audioState(),
  decodedFrames, renderedFrames, droppedFrames, secureContext: isSecureContext,
  webCodecs: typeof AudioDecoder !== 'undefined', cryptoRandom: typeof crypto?.getRandomValues === 'function',
  streamFormat:core?.currentFormat,audioClock:scheduler?.getAudioContext()?.currentTime,
  submittedSamples,peak});

async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {method: 'POST',
    headers: {'Content-Type':'application/json', 'X-Requested-With':'EnglishListening'}, body:JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}
const context = extra => ({receiver_id: receiverId, generation, connection_marker:connectionMarker, ...extra});
function stopRendering() {
  renderAllowed = false;
  scheduler?.stop();
}
async function report() {
  if (!generation || !socket || socket.readyState !== WebSocket.OPEN) return;
  await api('/api/telemetry', context({audio_state: audioState(), decoded_frames: decodedFrames,
    rendered_frames: renderedFrames, dropped_frames: droppedFrames}));
}

async function refresh() {
  const epoch=localEpoch;
  const state = await api('/api/state?receiver_id=' + encodeURIComponent(receiverId)
    + '&connection_marker=' + encodeURIComponent(connectionMarker));
  if(epoch!==localEpoch)return state;
  if(generation && state.generation && generation!==state.generation) {
    stopRendering();throw new Error('Receiver connection changed; reconnect explicitly.');
  }
  generation ??= state.generation;
  const wasAllowed = renderAllowed;
  renderAllowed = Boolean(state.render_allowed && audioState() === 'running');
  if (wasAllowed && !renderAllowed) scheduler?.clearBuffers();
  $('bind').disabled = !state.verified;
  const bound = state.plan?.config?.player_id === receiverId;
  $('play').disabled = !state.verified || !bound || audioState() !== 'running';
  $('pause').disabled = state.plan?.playback_state !== 'Playing';
  $('name').textContent = state.name || 'Not connected';
  $('audio').textContent = audioState();
  const session = state.plan?.session;
  $('details').textContent = JSON.stringify({state:state.plan?.playback_state, session:session?.id,
    remaining:session?.remaining_seconds, position:state.plan?.progress?.position,
    repeat:state.plan?.progress?.repeat_index, round:state.plan?.progress?.round_index,
    renderAllowed, decodedFrames, renderedFrames, droppedFrames}, null, 2);
  if (state.verified) $('status').textContent = state.plan?.playback_state === 'Playing'
    ? 'Receiving audio' : 'Ready · use the test plan to start or resume';
  else if (state.error) $('status').textContent = 'Connection could not be verified: ' + state.error;
  await report();
  return state;
}

async function connect() {
  if (busy || socket?.readyState === WebSocket.OPEN) return;
  busy = true;
  const epoch = ++localEpoch;
  core?.disconnect();scheduler?.close();clearInterval(timer);generation=undefined;
  connectionMarker='receiver-poc/1.' + Array.from(crypto.getRandomValues(new Uint8Array(16)),
    value=>value.toString(16).padStart(2,'0')).join('');
  // The SDK adopts a WebSocket-compatible transport. This adapter delays the
  // native socket until admission, preserving one gesture-unlocked renderer.
  const adopted = {
    get readyState(){return socket?.readyState ?? WebSocket.CONNECTING;},
    get binaryType(){return socket?.binaryType ?? 'arraybuffer';},
    set binaryType(value){if(socket)socket.binaryType=value;},
    send(data){socket.send(data);},close(...args){socket?.close(...args);},
    onopen:null,onmessage:null,onerror:null,onclose:null,
  };
  $('status').textContent = 'Enabling audio…';
  try {
  // Construct the SDK renderer and unlock directly in the button gesture,
  // before any network work. The two @internal adapters are pinned-PoC coupling.
  core = new SendspinCore({storage,webSocket:adopted,clientName:'Listening Receiver PoC',
    productName:'Web Player', manufacturer:'English Listening',
    softwareVersion:connectionMarker, codecs:['flac','pcm'], unpairedAccess:true});
  scheduler = new AudioScheduler({stateManager:core._stateManager, timeFilter:core._timeFilter,
    storage, outputMode:'direct', useOutputLatencyCompensation:true});
  scheduler.initAudioContext();
  await scheduler.resumeAudioContext();
  const renderer=scheduler;
  renderer.getAudioContext().addEventListener('statechange', () => {
    if(localEpoch!==epoch)return;
    if (audioState() !== 'running') stopRendering();
    void report().catch(() => {});
  });
    const {ticket} = await api('/api/ticket', {});
    socket = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/api/transport`);
    await new Promise((resolve, reject) => {socket.onopen=resolve; socket.onerror=reject;});
    socket.send(JSON.stringify({ticket,receiver_id:receiverId,connection_marker:connectionMarker}));
    await new Promise((resolve,reject) => {
      socket.onmessage = event => {
        try {const result=JSON.parse(event.data);result.admitted ? resolve() : reject(new Error('Admission rejected'));}
        catch(error){reject(error);}
      };
      socket.onclose=()=>reject(new Error('Admission closed'));
    });
    socket.binaryType='arraybuffer';
    socket.onmessage=event=>adopted.onmessage?.(event);
    socket.onerror=event=>adopted.onerror?.(event);
    socket.onclose=event=>adopted.onclose?.(event);
    core.onAudioData = chunk => {
      decodedFrames++;
      if (renderAllowed && audioState() === 'running') {
        submittedSamples+=chunk.samples[0].length;
        for(const value of chunk.samples[0])peak=Math.max(peak,Math.abs(value));
        scheduler.handleDecodedChunk(chunk); renderedFrames++;
      } else droppedFrames++;
    };
    core.onStreamStart = () => scheduler.clearBuffers();
    core.onStreamClear = () => scheduler.clearBuffers();
    core.onStreamEnd = () => scheduler.clearBuffers();
    core.onVolumeUpdate = () => scheduler.updateVolume();
    core.onSyncDelayChange = delay => scheduler.setSyncDelay(delay);
    core.onConnectionClose = () => {
      if(localEpoch!==epoch)return;
      stopRendering(); clearInterval(timer); $('enable').disabled=false; $('disconnect').disabled=true;
      $('status').textContent='Connection lost · reconnect to recover, then Resume';
    };
    await core.connect();
    core.setVolume(Number($('volume').value));
    $('status').textContent='Connected · verifying this receiver…';
    $('enable').disabled=true; $('disconnect').disabled=false;
    timer=setInterval(()=>refresh().catch(error=>{stopRendering();$('status').textContent=error.message;}),500);
    await refresh();
  } catch(error) {
    stopRendering();socket?.close();$('status').textContent=String(error.message || error);
  } finally {busy=false;}
}

$('enable').onclick = () => void connect();
$('bind').onclick = async () => {await api('/api/bind',context({}));await refresh();};
$('play').onclick = async () => {
  const result=await api('/api/command',context({action:'play'}));
  renderAllowed=result.render_allowed;await refresh();
};
$('pause').onclick = async () => {stopRendering();await api('/api/command',context({action:'pause'}));await refresh();};
$('disconnect').onclick = async () => {
  stopRendering(); await api('/api/disconnect',context({})); core?.disconnect(); socket?.close();
  clearInterval(timer);$('enable').disabled=false;$('disconnect').disabled=true;
};
$('volume').oninput = event => {core?.setVolume(Number(event.target.value));$('volume-value').textContent=event.target.value+'%';};
// No async unload request is needed for correctness. Closing the transport is
// observed by the server, which performs the guarded ownership reconciliation.
window.addEventListener('pagehide',()=>{stopRendering();core?.disconnect();socket?.close();});
window.receiverSuspendAudio = async () => {await scheduler.getAudioContext().suspend(); stopRendering();await report();};
