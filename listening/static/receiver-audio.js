/* Pinned Sendspin 6.0.0 adapter. The two @internal accessors connect its exported
 * protocol core and renderer; all application lifecycle/gating lives here.
 * Upgrade only with first-audio, generation, loss and render-clock tests.
 */
import {SendspinCore, AudioScheduler, loadSendspinClientIdentity} from './receiver-sdk.js';
import {RenderedAudioClock} from './receiver-render-clock.js';

export const receiverStorage = {
  getItem: key => localStorage.getItem('english-listening.receiver.sdk.' + key),
  setItem: (key, value) => localStorage.setItem('english-listening.receiver.sdk.' + key, value),
  removeItem: key => localStorage.removeItem('english-listening.receiver.sdk.' + key),
};

export function receiverIdentity() {
  return loadSendspinClientIdentity(receiverStorage).clientId;
}

export class ReceiverAudio {
  constructor({transport, name, marker, onState, onLost, onStream = () => {}}) {
    this.permit = null;
    this.acceptedStream = null;
    this.closed = false;
    this.decoded = 0;
    this.submitted = 0;
    this.awaitingStream = null;
    this.pending = [];
    this.pendingSamples = 0; this.pendingBytes = 0;
    this.streamOffsetUs = null;
    this.streamEnded = false;
    this.lastMediaEvent = 0;
    this.rendererGeneration = null;
    const isAppleMobile = /iPhone|iPad|iPod/.test(navigator.userAgent)
      || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    const isSafari = /Safari/.test(navigator.userAgent) && !/Chrome|Chromium|Edg/.test(navigator.userAgent);
    // PCM is widely supported and lossless; HTTP Chromium also decodes FLAC.
    // Do not advertise Opus: the application bundle excludes its unused codec.
    this.core = new SendspinCore({webSocket: transport, storage: receiverStorage,
      clientName: name, productName: 'Web Player', manufacturer: 'English Listening',
      onStateChange: snapshot => { this.state = snapshot; onState(); },
      softwareVersion: marker, codecs: isAppleMobile || isSafari ? ['pcm'] : ['flac', 'pcm'],
      unpairedAccess: true, requiredLeadTimeMs: 1000});
    // Core advances its decoder generation at stream/end to fence async decodes.
    // The renderer must retain already-decoded, authorized samples until their
    // tail drains. Its reset must never advance Core's decoder generation.
    const rendererState = new Proxy(this.core._stateManager, {get: (target, key) => {
      if (key === 'streamGeneration') return this.rendererGeneration;
      if (key === 'isPlaying') return Boolean(this.permit && this.rendererGeneration !== null);
      if (key === 'resetStreamAnchors') return () => { this.rendererGeneration = null; };
      const value = Reflect.get(target, key, target);
      return typeof value === 'function' ? value.bind(target) : value;
    }});
    this.scheduler = new AudioScheduler({stateManager: rendererState,
      timeFilter: this.core._timeFilter, storage: receiverStorage,
      outputMode: 'direct', useOutputLatencyCompensation: true,
      correctionMode: 'quality-local', correctionThresholds: {'quality-local': {
        resyncAboveMs: Infinity, rate2AboveMs: Infinity, rate1AboveMs: Infinity,
        samplesBelowMs: 0, deadbandBelowMs: 5, enableRecorrectionMonitor: false}}});
    this.scheduler.initAudioContext();
    this.context = this.scheduler.getAudioContext();
    this.clock = new RenderedAudioClock(this.context);
    // This call must be made synchronously in the receiver page's button gesture.
    this.unlocked = this.scheduler.resumeAudioContext();
    this.context.addEventListener('statechange', () => {
      if (this.closed) return;
      if (this.context.state !== 'running') {
        this.revoke();
        onLost('audio_suspended');
      }
      onState();
    });
    this.core.onAudioData = chunk => {
      this.decoded++;
      this.lastMediaEvent = performance.now();
      if (this.permit && this.context.state === 'running'
          && chunk.generation === this.awaitingStream) {
        this.pendingSamples += chunk.samples[0].length;
        this.pendingBytes += chunk.samples.reduce((sum, channel) => sum + channel.byteLength, 0);
        // MA can pre-send a full runway before authorization completes. Bound
        // held PCM to 60 audio seconds, 32 MiB and 1,024 chunks. Failure stops
        // the renderer instead of silently dropping a word at the front.
        if (this.pending.length >= 1024 || this.pendingSamples > chunk.sampleRate * 60 || this.pendingBytes > 32 * 1024 * 1024) {
          this.revoke(); onLost('stream_verification_timeout'); return;
        }
        this.pending.push(chunk);
        return;
      }
      if (this.permit && this.context.state === 'running'
          && chunk.generation === this.acceptedStream) {
        this.pending.push(chunk);
        this.pendingSamples += chunk.samples[0].length;
        this.pendingBytes += chunk.samples.reduce((sum, channel) => sum + channel.byteLength, 0);
        if (this.pending.length >= 1024 || this.pendingSamples > chunk.sampleRate * 60 || this.pendingBytes > 32 * 1024 * 1024) {
          this.revoke(); onLost('stream_verification_timeout'); return;
        }
        this.flush();
      }
    };
    this.core.onStreamStart = (_format, isFormatUpdate) => {
      if (isFormatUpdate) { onState(); return; }
      this.scheduler.clearBuffers();
      this.pending = []; this.pendingSamples = 0; this.pendingBytes = 0;
      this.streamOffsetUs = null;
      this.streamEnded = false;
      this.acceptedStream = null;
      this.rendererGeneration = this.permit ? this.core._stateManager.streamGeneration : null;
      this.awaitingStream = this.permit ? this.core._stateManager.streamGeneration : null;
      if (this.awaitingStream !== null) onStream(this.awaitingStream, this.permit);
      onState();
    };
    this.core.onStreamClear = () => {
      this.streamEnded = false;
      this.clock.read();
      this.scheduler.clearBuffers();
      this.acceptedStream = null;
      this.awaitingStream = null;
      this.pending = []; this.pendingSamples = 0; this.pendingBytes = 0;
    };
    // Let already-scheduled final samples drain; clearBuffers at stream/end
    // would truncate the last syllables. A new prepare/stream clears leftovers.
    this.core.onStreamEnd = () => {
      this.streamEnded = true;
      this.lastMediaEvent = performance.now();
      onState();
    };
    this.core.onVolumeUpdate = () => { this.scheduler.updateVolume(); onState(); };
    this.core.onSyncDelayChange = delay => this.scheduler.setSyncDelay(delay);
    this.core.onConnectionClose = () => {
      if (!this.closed) { this.revoke(); onLost('transport_closed'); }
    };
  }

  async connect() {
    await this.unlocked;
    if (this.context.state !== 'running') throw new Error('audio_blocked');
    await this.core.connect();
  }

  prepare(permit) {
    if (this.closed || this.context.state !== 'running') throw new Error('audio_blocked');
    this.revoke();
    this.core.resetPlaybackState();
    this.permit = permit;
    this.clock.begin(permit);
  }

  allowStream(stream, permit, allowed) {
    if (permit !== this.permit || stream !== this.awaitingStream) return;
    if (!allowed) { this.revoke(); return; }
    this.acceptedStream = stream;
    this.awaitingStream = null;
    this.flush();
  }

  flush() {
    if (!this.permit || this.awaitingStream !== null || !this.core.timeSyncInfo.synced) return;
    const pending = this.pending;
    this.pending = []; this.pendingSamples = 0; this.pendingBytes = 0;
    for (const chunk of pending) this.submit(chunk);
  }

  submit(chunk) {
    if (this.streamOffsetUs === null) {
      // Authorization can finish after the timestamp of a held first chunk.
      // Give the entire stream one constant local playout offset instead of
      // letting the SDK silently discard its first syllables as late. This
      // managed single-device output does not promise multiroom clock sync.
      this.streamOffsetUs = Math.max(0,
        this.core.getCurrentServerTimeUs() + 250000 - chunk.serverTimeUs);
    }
    this.scheduler.handleDecodedChunk({...chunk, serverTimeUs:chunk.serverTimeUs + this.streamOffsetUs});
    this.submitted++;
  }

  telemetry() {
    this.flush();
    const rendered = this.clock.read();
    const drained = Boolean(this.permit && this.acceptedStream !== null && this.streamEnded
      && this.pending.length === 0 && this.clock.intervals.length === 0
      && performance.now() - this.lastMediaEvent >= 250
      && (this.scheduler.measureBufferedPlaybackRunwaySec?.() ?? 0) <= 0.001
      && this.context.state === 'running');
    return {audio_state: this.context.state, permit_id: this.permit,
      rendered_seconds: rendered, stream_drained: drained};
  }

  async announce(id, language, cue) {
    if (!['zh','en'].includes(language) || !['start','end','complete'].includes(cue)
        || this.closed || this.context.state !== 'running' || this.permit) return false;
    this.cancelAnnouncement();
    const clip = {id, abort:new AbortController()};
    this.announcement = clip;
    try {
      const result = await fetch(`/static/announcements/${language}-${cue}.mp3`, {signal:clip.abort.signal});
      if (!result.ok) return false;
      const buffer = await this.context.decodeAudioData(await result.arrayBuffer());
      if (this.announcement !== clip || this.context.state !== 'running') return false;
      const source = this.context.createBufferSource(), gain = this.context.createGain();
      clip.source = source;
      source.buffer = buffer;
      gain.gain.value = this.core.muted ? 0 : this.core.volume / 100;
      source.connect(gain).connect(this.context.destination);
      try {
        await new Promise(resolve => { source.onended = resolve; source.start(); });
      } finally { source.disconnect(); gain.disconnect(); }
      return this.announcement === clip;
    } catch (_) { return false; }
    finally { if (this.announcement === clip) this.announcement = null; }
  }

  cancelAnnouncement(id) {
    const clip = this.announcement;
    if (!clip || (id && clip.id !== id)) return;
    this.announcement = null;
    clip.abort.abort();
    clip.source?.stop();
  }

  revoke() {
    this.cancelAnnouncement();
    this.clock.read();
    this.scheduler.stop();
    this.clock.end();
    this.permit = null;
    this.acceptedStream = null;
    this.awaitingStream = null;
    this.pending = []; this.pendingSamples = 0; this.pendingBytes = 0;
    this.streamOffsetUs = null;
    this.streamEnded = false;
  }

  close() {
    if (this.closed) return;
    this.closed = true;
    this.revoke();
    this.core.disconnect();
    this.scheduler.close();
  }
}
