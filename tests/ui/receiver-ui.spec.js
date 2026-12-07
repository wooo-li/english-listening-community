import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

// The real receiver adapter is used, with only the pinned upstream SDK replaced
// by a deterministic, silent Web Audio scheduler. These tests make no network
// connection and create no real AudioContext or audio output.
const silentSDK = `
window.receiverEvents=[];
class Context extends EventTarget {
  constructor(){super();this.state='suspended';this.currentTime=0;this.outputLatency=0;}
  addEventListener(type,listener,...options){super.addEventListener(type,listener,...options);if(type==='statechange'&&window.fixtureConstructorLoss){this.state='interrupted';listener.call(this,new Event(type));}}
  createBufferSource(){return {buffer:{duration:1},playbackRate:{value:1},
    start(){window.receiverEvents.push('source:start');},stop(){window.receiverEvents.push('source:stop');}};}
}
export class SendspinCore {
  constructor(options){this.options=options;this.snapshot={isPlaying:false,volume:40,muted:false,playerState:'synchronized',serverState:{metadata:{title:'Fixture story'}},groupState:{}};this._stateManager={streamGeneration:1,volume:40,serverState:this.snapshot.serverState};this._timeFilter={is_synchronized:true};this.muted=false;this.playerState='synchronized';window.receiverCore=this;}
  async connect(){window.receiverEvents.push('protocol:connect');this.options.onStateChange?.(this.snapshot);this.options.webSocket?.send?.(JSON.stringify({type:'client/init',payload:{version:1,client_id:'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'}}));}
  get volume(){return this._stateManager.volume;}
  setVolume(value){this._stateManager.volume=value;this.snapshot.volume=value;this.options.onStateChange?.(this.snapshot);this.onVolumeUpdate?.();}
  emitMetadata(title){this.snapshot={...this.snapshot,serverState:{...this.snapshot.serverState,metadata:{title}}};this._stateManager.serverState=this.snapshot.serverState;this.options.onStateChange?.(this.snapshot);}
  get timeSyncInfo(){return {synced:this._timeFilter.is_synchronized,offset:0,error:0};}
  getCurrentServerTimeUs(){return window.receiverNowUs || 0;}
  resetPlaybackState(){window.receiverEvents.push('protocol:reset');}
  disconnect(){window.receiverEvents.push('protocol:disconnect');if(window.emitFixtureGoodbye){window.receiverEvents.push('protocol:goodbye');this.options.webSocket.send(new Uint8Array([71,79,79,68,66,89,69]));this.options.webSocket.close();}this.onConnectionClose?.();}
}
export class AudioScheduler {
  constructor(options={}){this.sources=[];this.stateManager=options.stateManager;window.receiverScheduler=this;}
  initAudioContext(){this.context=new Context();window.receiverEvents.push('audio:create');}
  getAudioContext(){return this.context;}
  resumeAudioContext(){window.receiverEvents.push('audio:unlock');if(window.fixtureUnlock==='deny')return Promise.reject(new DOMException('Fixture autoplay denied','NotAllowedError'));if(window.fixtureUnlock==='hang')return new Promise(()=>{});if(window.fixtureUnlock==='suspended')return Promise.resolve();this.context.state='running';return Promise.resolve();}
  handleDecodedChunk(chunk){window.receiverEvents.push('audio:submit:'+chunk.generation);const source=this.context.createBufferSource();source.buffer={duration:1};source.start(this.context.currentTime);this.sources.push(source);}
  clearBuffers(){window.receiverEvents.push('audio:clear');for(const source of this.sources)source.stop();this.sources=[];this.runway=0;this.stateManager?.resetStreamAnchors?.();}
  stop(){window.receiverEvents.push('audio:stop');this.clearBuffers();}
  close(){window.receiverEvents.push('audio:close');this.context.state='closed';}
  measureBufferedPlaybackRunwaySec(){return this.runway || 0;}
  updateVolume(){window.receiverEvents.push('audio:volume');}
  setSyncDelay(){}
}
export function loadSendspinClientIdentity(){return {clientId:'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'};}
`;

async function audioFixture(page) {
  await page.route('**/receiver-sdk.js',route=>route.fulfill({contentType:'application/javascript',body:silentSDK}));
  await page.goto('/tests/ui/fixture.html');
  await page.evaluate(async()=>{
    const {ReceiverAudio}=await import('/listening/static/receiver-audio.js');
    window.audioLosses=[];window.receiverStateChanges=0;window.streamChecks=[];
    window.chunk=generation=>({generation,serverTimeUs:0,sampleRate:48000,samples:[new Float32Array(480)]});
    window.adapter=new ReceiverAudio({transport:{},name:'Fixture browser',marker:'fixture',
      onState:()=>window.receiverStateChanges++,onLost:reason=>window.audioLosses.push(reason),
      onStream:(stream,permit)=>window.streamChecks.push({stream,permit})});
  });
}

test('receiver audio unlock is synchronous before protocol connection and PCM remains available',async({page})=>{
  await audioFixture(page);
  expect(await page.evaluate(()=>window.receiverEvents)).toEqual(['audio:create','audio:unlock']);
  const options=await page.evaluate(()=>window.receiverCore.options);
  expect(options.codecs).toContain('pcm');expect(options.codecs).not.toContain('opus');
  await page.evaluate(()=>window.adapter.connect());
  expect(await page.evaluate(()=>window.receiverEvents.at(-1))).toBe('protocol:connect');
});

test('first audio is admitted after prepare and stream start, and stale generations stay silent',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    core.onStreamStart({},false);core.onAudioData(window.chunk(1));
    const before=adapter.submitted;
    adapter.prepare('permit-a');core.onAudioData(window.chunk(1));
    const unstarted=adapter.submitted;
    core._stateManager.streamGeneration=2;core.onStreamStart({},false);adapter.allowStream(2,'permit-a',true);
    core.onAudioData(window.chunk(1));core.onAudioData(window.chunk(2));
    const first=adapter.submitted;
    adapter.revoke();core.onAudioData(window.chunk(2));
    adapter.prepare('permit-b');core.onAudioData(window.chunk(2));
    core._stateManager.streamGeneration=3;core.onStreamStart({},false);adapter.allowStream(3,'permit-b',true);
    core.onAudioData(window.chunk(2));core.onAudioData(window.chunk(3));
    return {before,unstarted,first,final:adapter.submitted,events:window.receiverEvents};
  });
  expect(result.before).toBe(0);expect(result.unstarted).toBe(0);expect(result.first).toBe(1);expect(result.final).toBe(2);
  expect(result.events.filter(item=>item.startsWith('audio:submit:'))).toEqual(['audio:submit:2','audio:submit:3']);
});

test('audio interruption revokes rendering immediately and does not implicitly resume',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('permit-a');core.onStreamStart({},false);adapter.allowStream(1,'permit-a',true);core.onAudioData(window.chunk(1));
    adapter.context.currentTime=.4;
    adapter.context.state='interrupted';adapter.context.dispatchEvent(new Event('statechange'));
    const lost=adapter.telemetry();
    adapter.context.state='running';adapter.context.dispatchEvent(new Event('statechange'));
    core.onStreamStart({},false);core.onAudioData(window.chunk(1));
    return {lost,permit:adapter.permit,submitted:adapter.submitted,losses:window.audioLosses};
  });
  expect(result.losses).toEqual(['audio_suspended']);expect(result.permit).toBeNull();
  expect(result.lost.permit_id).toBeNull();expect(result.submitted).toBe(1);
});

test('transport loss clears old sources before a fresh connection and requires a new permit',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('permit-a');core.onStreamStart({},false);adapter.allowStream(1,'permit-a',true);core.onAudioData(window.chunk(1));
    core.onConnectionClose();core.onAudioData(window.chunk(1));
    const afterLoss={permit:adapter.permit,acceptedStream:adapter.acceptedStream,submitted:adapter.submitted};
    core._stateManager.streamGeneration=2;core.onStreamStart({},false);core.onAudioData(window.chunk(2));
    const beforeResume=adapter.submitted;
    adapter.prepare('permit-b');core.onStreamStart({},false);adapter.allowStream(2,'permit-b',true);core.onAudioData(window.chunk(2));
    return {afterLoss,beforeResume,afterResume:adapter.submitted,losses:window.audioLosses,events:window.receiverEvents};
  });
  expect(result.afterLoss).toEqual({permit:null,acceptedStream:null,submitted:1});
  expect(result.beforeResume).toBe(1);expect(result.afterResume).toBe(2);expect(result.losses).toEqual(['transport_closed']);
  expect(result.events).toContain('source:stop');
});

test('format-only updates preserve already scheduled audio and final samples drain at stream end',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('permit-a');core.onStreamStart({},false);adapter.allowStream(1,'permit-a',true);core.onAudioData(window.chunk(1));
    const before=window.receiverEvents.filter(item=>item==='audio:clear').length;
    core.onStreamStart({},true);core.onStreamEnd();
    const after=window.receiverEvents.filter(item=>item==='audio:clear').length;
    core.onAudioData(window.chunk(1));
    return {before,after,submitted:adapter.submitted};
  });
  expect(result.after).toBe(result.before);expect(result.submitted).toBe(2);
});

test('drained proof waits for the rendered tail, output latency and remaining scheduler runway',async({page})=>{
  await audioFixture(page);await page.clock.install();
  await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('drain-permit');core.onStreamStart({},false);adapter.allowStream(1,'drain-permit',true);
    core.onAudioData(window.chunk(1));core.onStreamEnd();
  });
  expect(await page.evaluate(()=>window.adapter.telemetry().stream_drained)).toBe(false);
  await page.clock.runFor(300);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter;adapter.context.outputLatency=.2;adapter.context.baseLatency=.1;
    adapter.context.currentTime=.5;const scheduledTail=adapter.telemetry().stream_drained;
    adapter.context.currentTime=1.05;const outputTail=adapter.telemetry().stream_drained;
    adapter.context.currentTime=1.25;const combinedTail=adapter.telemetry().stream_drained;
    adapter.context.currentTime=1.35;window.receiverScheduler.runway=.2;
    const queuedRunway=adapter.telemetry().stream_drained;
    window.receiverScheduler.runway=0;
    const complete=adapter.telemetry();
    return {scheduledTail,outputTail,combinedTail,queuedRunway,complete};
  });
  expect(result.scheduledTail).toBe(false);expect(result.outputTail).toBe(false);expect(result.combinedTail).toBe(false);expect(result.queuedRunway).toBe(false);
  expect(result.complete.stream_drained).toBe(true);expect(result.complete.rendered_seconds).toBe(1);
});

test('drained proof requires stream end plus a quiet interval after the last media event',async({page})=>{
  await page.clock.install({time:new Date('2026-01-01T00:00:00Z')});
  await audioFixture(page);await page.clock.pauseAt(new Date('2026-01-01T00:00:01Z'));
  await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('drain-permit');core.onStreamStart({},false);adapter.allowStream(1,'drain-permit',true);
    core.onAudioData(window.chunk(1));adapter.context.currentTime=2;
  });
  await page.clock.runFor(300);
  expect(await page.evaluate(()=>window.adapter.telemetry().stream_drained)).toBe(false);
  await page.evaluate(()=>window.receiverCore.onStreamEnd());
  expect(await page.evaluate(()=>window.adapter.telemetry().stream_drained)).toBe(false);
  await page.clock.runFor(249);
  expect(await page.evaluate(()=>window.adapter.telemetry().stream_drained)).toBe(false);
  await page.clock.runFor(1);
  expect(await page.evaluate(()=>window.adapter.telemetry().stream_drained)).toBe(true);
});

test('held decoded samples or missing permission and clock proof cannot claim drained',async({page})=>{
  await audioFixture(page);await page.clock.install();
  await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('drain-permit');core.onStreamStart({},false);
    core.onAudioData(window.chunk(1));core.onStreamEnd();adapter.context.currentTime=5;
  });
  await page.clock.runFor(300);
  const waiting=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    const permission=adapter.telemetry().stream_drained;
    core._timeFilter.is_synchronized=false;adapter.allowStream(1,'drain-permit',true);
    return {permission,clock:adapter.telemetry().stream_drained,pending:adapter.pending.length};
  });
  expect(waiting).toEqual({permission:false,clock:false,pending:1});
  await page.evaluate(()=>{window.receiverCore._timeFilter.is_synchronized=true;window.adapter.telemetry();});
  expect(await page.evaluate(()=>window.adapter.telemetry().stream_drained)).toBe(false);
  await page.evaluate(()=>{window.adapter.context.currentTime=6.1;});
  expect(await page.evaluate(()=>window.adapter.telemetry().stream_drained)).toBe(true);
});

test('clear, a new stream, prepare, revoke and suspended audio invalidate an old drained proof',async({page})=>{
  await audioFixture(page);await page.clock.install();
  const actions=['clear','new_stream','prepare','revoke','suspend'];
  for(let index=0;index<actions.length;index++){
    const action=actions[index];
    await page.evaluate(({index,action})=>{
      const adapter=window.adapter,core=window.receiverCore,generation=index+1,permit='drain-'+action;
      adapter.prepare(permit);core._stateManager.streamGeneration=generation;
      core.onStreamStart({},false);adapter.allowStream(generation,permit,true);
      core.onAudioData(window.chunk(generation));core.onStreamEnd();adapter.context.currentTime+=2;
    },{index,action});
    await page.clock.runFor(300);
    expect(await page.evaluate(()=>window.adapter.telemetry().stream_drained),action+' must start from a valid drained proof').toBe(true);
    const reset=await page.evaluate(action=>{
      const adapter=window.adapter,core=window.receiverCore;
      if(action==='clear')core.onStreamClear();
      else if(action==='new_stream'){core._stateManager.streamGeneration+=100;core.onStreamStart({},false);}
      else if(action==='prepare')adapter.prepare('replacement-permit');
      else if(action==='revoke')adapter.revoke();
      else adapter.context.state='suspended';
      return adapter.telemetry().stream_drained;
    },action);
    expect(reset,action+' must revoke the old drained proof').toBe(false);
  }
});

test('explicit close stays closed and ignores its own disconnect callback',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter;adapter.prepare('permit-a');adapter.close();adapter.close();
    window.receiverCore.onAudioData(window.chunk(1));
    return {closed:adapter.closed,permit:adapter.permit,submitted:adapter.submitted,losses:window.audioLosses,
      closes:window.receiverEvents.filter(item=>item==='audio:close').length};
  });
  expect(result).toEqual({closed:true,permit:null,submitted:0,losses:[],closes:1});
});


test('first decoded samples are buffered until the owned stream is verified, then submitted once in order',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('permit-a');core.onStreamStart({},false);
    core.onAudioData(window.chunk(1));core.onAudioData(window.chunk(1));
    const before={submitted:adapter.submitted,pending:adapter.pending.length,checks:[...window.streamChecks]};
    adapter.allowStream(9,'wrong-permit',true);
    const afterWrong=adapter.submitted;
    adapter.allowStream(1,'permit-a',true);
    const after={submitted:adapter.submitted,pending:adapter.pending.length};
    adapter.allowStream(1,'permit-a',true);
    return {before,afterWrong,after,final:adapter.submitted};
  });
  expect(result.before).toEqual({submitted:0,pending:2,checks:[{stream:1,permit:'permit-a'}]});
  expect(result.afterWrong).toBe(0);expect(result.after).toEqual({submitted:2,pending:0});expect(result.final).toBe(2);
});

test('a six-second decode-ahead burst survives a short authorization wait and releases without losing its opening',async({page})=>{
  await audioFixture(page);await page.clock.install();
  const before=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('burst-permit');core.onStreamStart({},false);
    for(let index=0;index<6;index++)core.onAudioData({generation:1,serverTimeUs:index*1_000_000,
      sampleRate:48000,samples:[new Float32Array(48000).fill(.25)]});
    return {pending:adapter.pending.length,bytes:adapter.pendingBytes,submitted:adapter.submitted,
      permit:adapter.permit,rendered:adapter.telemetry().rendered_seconds,losses:[...window.audioLosses]};
  });
  expect(before).toEqual({pending:6,bytes:1_152_000,submitted:0,permit:'burst-permit',rendered:0,losses:[]});
  await page.clock.runFor(750);
  const after=await page.evaluate(()=>{
    const adapter=window.adapter;adapter.allowStream(1,'burst-permit',true);
    return {pending:adapter.pending.length,bytes:adapter.pendingBytes,submitted:adapter.submitted,
      permit:adapter.permit,losses:window.audioLosses,events:window.receiverEvents};
  });
  expect(after.pending).toBe(0);expect(after.bytes).toBe(0);expect(after.submitted).toBe(6);
  expect(after.permit).toBe('burst-permit');expect(after.losses).toEqual([]);
  expect(after.events.filter(item=>item==='audio:submit:1')).toHaveLength(6);
});

test('more than sixty seconds of undecided decoded audio revokes the permit and clears held samples',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('duration-permit');core.onStreamStart({},false);
    const chunk=index=>({generation:1,serverTimeUs:index*1_000_000,sampleRate:48000,
      samples:[new Float32Array(48000).fill(.25)]});
    for(let index=0;index<60;index++)core.onAudioData(chunk(index));
    const boundary={pending:adapter.pending.length,permit:adapter.permit,losses:[...window.audioLosses]};
    core.onAudioData(chunk(60));adapter.allowStream(1,'duration-permit',true);
    return {boundary,pending:adapter.pending.length,bytes:adapter.pendingBytes,samples:adapter.pendingSamples,
      permit:adapter.permit,submitted:adapter.submitted,losses:window.audioLosses};
  });
  expect(result.boundary).toEqual({pending:60,permit:'duration-permit',losses:[]});
  expect(result.pending).toBe(0);expect(result.bytes).toBe(0);expect(result.samples).toBe(0);
  expect(result.permit).toBeNull();expect(result.submitted).toBe(0);
  expect(result.losses).toEqual(['stream_verification_timeout']);
});

test('decoded channel bytes over thirty-two MiB fail closed independently of the audio-duration bound',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('memory-permit');core.onStreamStart({},false);
    // Multichannel synthetic decoded input reaches the byte cap while its
    // per-channel duration stays below 22 seconds. No real audio is constructed.
    const channels=Array.from({length:8},()=>new Float32Array(1_048_576).fill(.25));
    core.onAudioData({generation:1,serverTimeUs:0,sampleRate:48000,samples:channels});
    const boundary={pending:adapter.pending.length,bytes:adapter.pendingBytes,
      seconds:adapter.pendingSamples/48000,permit:adapter.permit,losses:[...window.audioLosses]};
    core.onAudioData({generation:1,serverTimeUs:22_000_000,sampleRate:48000,
      samples:Array.from({length:8},()=>new Float32Array(64).fill(.25))});
    adapter.allowStream(1,'memory-permit',true);
    return {boundary,pending:adapter.pending.length,bytes:adapter.pendingBytes,samples:adapter.pendingSamples,
      permit:adapter.permit,submitted:adapter.submitted,losses:window.audioLosses};
  });
  expect(result.boundary.pending).toBe(1);expect(result.boundary.bytes).toBe(32*1024*1024);
  expect(result.boundary.seconds).toBeLessThan(22);expect(result.boundary.permit).toBe('memory-permit');
  expect(result.boundary.losses).toEqual([]);expect(result.pending).toBe(0);expect(result.bytes).toBe(0);
  expect(result.samples).toBe(0);expect(result.permit).toBeNull();expect(result.submitted).toBe(0);
  expect(result.losses).toEqual(['stream_verification_timeout']);
});

test('rejected or stale stream authorization cannot release buffered audio into a newer permit',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    adapter.prepare('permit-a');core.onStreamStart({},false);core.onAudioData(window.chunk(1));
    adapter.allowStream(1,'permit-a',false);
    const rejected={permit:adapter.permit,pending:adapter.pending.length,submitted:adapter.submitted};
    adapter.prepare('permit-b');core._stateManager.streamGeneration=2;core.onStreamStart({},false);
    core.onAudioData(window.chunk(2));adapter.allowStream(1,'permit-a',true);
    const stale=adapter.submitted;adapter.allowStream(2,'permit-b',true);
    return {rejected,stale,final:adapter.submitted};
  });
  expect(result.rejected).toEqual({permit:null,pending:0,submitted:0});expect(result.stale).toBe(0);expect(result.final).toBe(1);
});

test('an authorized first chunk waits for clock synchronization before choosing its local playout offset',async({page})=>{
  await audioFixture(page);
  const result=await page.evaluate(()=>{
    const adapter=window.adapter,core=window.receiverCore;
    core._timeFilter.is_synchronized=false;
    adapter.prepare('permit-a');core.onStreamStart({},false);
    core.onAudioData(window.chunk(1));adapter.allowStream(1,'permit-a',true);
    const waiting={submitted:adapter.submitted,pending:adapter.pending.length,offset:adapter.streamOffsetUs};
    core._timeFilter.is_synchronized=true;adapter.telemetry();
    return {waiting,submitted:adapter.submitted,pending:adapter.pending.length,offset:adapter.streamOffsetUs};
  });
  expect(result.waiting).toEqual({submitted:0,pending:1,offset:null});
  expect(result.submitted).toBe(1);expect(result.pending).toBe(0);expect(result.offset).toBeGreaterThanOrEqual(250000);
});

test('a cross-tab lifecycle broadcast can only refresh authenticated status, never bind its claimed player',async({page})=>{
  await page.route('**/static/receiver-identity.js',route=>route.fulfill({contentType:'application/javascript',
    body:readFileSync(new URL('../../listening/static/receiver-identity.js',import.meta.url),'utf8')}));
  await page.goto('/tests/ui/fixture.html');
  await page.evaluate(async()=>{
    const {ReceiverControls}=await import('/listening/static/receiver-controls.js');
    window.receiverReads=0;window.receiverWrites=0;
    window.controls=new ReceiverControls({api:async path=>{
      window.receiverReads++;
      return {browser_ref:new URL(path,location.origin).searchParams.get('browser_ref'),receiver:null,
        managed_players:[{player_id:'verified-server-player',name:'Verified',ready:false,connected:false,this_browser:true}]};
    },post:async()=>{window.receiverWrites++;throw new Error('unexpected mutation');},changed(){}});
    window.hints=new BroadcastChannel('english-listening.receiver.lifecycle');
    window.hints.postMessage({type:'english-listening:receiver-changed',receiver:{player_id:'forged-player',ready:true}});
  });
  await expect.poll(()=>page.evaluate(()=>window.receiverReads)).toBe(1);
  expect(await page.evaluate(()=>({writes:window.receiverWrites,players:[...window.controls.managed.keys()]})))
    .toEqual({writes:0,players:['verified-server-player']});
  await page.evaluate(()=>{
    window.controls.stop();
    window.hints.postMessage({type:'english-listening:receiver-changed'});window.hints.close();
  });
  await page.waitForTimeout(180);
  expect(await page.evaluate(()=>window.receiverReads)).toBe(1);
});

test('fresh player offline evidence exposes reconnect even before a cached receiver hint updates',async({page})=>{
  await page.goto('/tests/ui/fixture.html');await page.waitForFunction(()=>window.ready);
  await page.evaluate(()=>{
    const card=document.querySelector('english-listening-plan-card');
    card.setConfig({plan_id:'plan_1',state_entity:'sensor.el_fixture_plan_1_state',topic_prefix:'fixture/listening',
      local_receiver:{device:id=>id==='chrome'?{player_id:id,name:'This browser',ready:true,connected:true,this_browser:true}:null,
        open:()=>Promise.reject(new Error('not used'))}});
    window.update({player:{...window.payload.player,available:false}});
  });
  await expect(page.locator('[data-output-availability]')).toHaveText('Offline');
  await expect(page.locator('[data-open-receiver-read]')).toBeVisible();
  expect(await page.evaluate(()=>window.requests)).toEqual([]);
});


async function receiverPageFixture(page,{gracefulRelay=false}={}) {
  const model={requests:[],frames:[],sockets:[],ticketCount:0,alive:true,authorize:true,ticketStatus:200,
    gracefulRelay,maActive:false,forwardedGoodbyes:0,droppedGoodbyes:0,rejectReason:null};
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.addInitScript(()=>{
    window.fetchSnapshots=[];window.fetchAborts=[];const original=window.fetch;
    window.fetch=(...args)=>{window.fetchSnapshots.push({path:String(args[0]),events:[...(window.receiverEvents || [])]});args[1]?.signal?.addEventListener('abort',()=>window.fetchAborts.push(String(args[0])));return original(...args);};
  });
  await page.context().route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.pathname==='/api/receivers/ticket'){
      const body=request.postDataJSON();model.requests.push({path:url.pathname,headers:request.headers(),body});
      model.ticketCount++;const ticket={ticket:'private-fixture-ticket-'+model.ticketCount,receiver_id:body.receiver_id,
        generation:'fixture-generation-'+model.ticketCount,connection_marker:body.connection_marker};
      model.latestTicket=ticket;
      if(model.holdTicket){const hold=model.holdTicket;model.holdTicket=null;await hold();}
      return route.fulfill({status:model.ticketStatus,json:model.ticketStatus===200?ticket:{error:'Fixture rejected'}});
    }
    if(url.pathname==='/')return route.fulfill({contentType:'text/html',body:'<!doctype html><title>Fixture sign-in</title><p>Sign in</p>'});
    if(url.pathname==='/receiver')return route.fulfill({contentType:'text/html',body:readFileSync(new URL('../../listening/static/receiver.html',import.meta.url),'utf8')});
    const name=url.pathname.startsWith('/static/')?url.pathname.slice(8):'';
    if(name==='cuckoocue.css' || /^icons\/cuckoo-(terra|leaf|marigold)\.svg$/.test(name)){
      return route.fulfill({contentType:name.endsWith('.css')?'text/css':'image/svg+xml',body:readFileSync(new URL('../../listening/static/'+name,import.meta.url))});
    }
    if(name==='receiver-sdk.js')return route.fulfill({contentType:'application/javascript',body:silentSDK});
    if(['receiver.js','receiver-audio.js','receiver-render-clock.js','receiver-identity.js','theme.js','locale.js'].includes(name)){
      return route.fulfill({contentType:'application/javascript',body:readFileSync(new URL('../../listening/static/'+name,import.meta.url),'utf8')});
    }
    return route.fulfill({status:404,body:'No fixture endpoint'});
  });
  await page.context().routeWebSocket('**/api/receivers/transport',socket=>{
    const ticket=model.latestTicket;model.sockets.push(socket);
    let relayClosed=false;
    socket.onMessage(raw=>{
      if(typeof raw!=='string'){
        // Model the SDK's encrypted binary farewell: once the application closes
        // the relay, subsequent protocol bytes cannot reach MA to unregister it.
        if(Buffer.from(raw).equals(Buffer.from([71,79,79,68,66,89,69]))){
          if(relayClosed)model.droppedGoodbyes++;
          else{model.forwardedGoodbyes++;model.maActive=false;}
        }
        return;
      }
      const frame=JSON.parse(String(raw));model.frames.push(frame);
      if(frame.$receiver==='admit')socket.send(JSON.stringify({$receiver:'admitted',generation:ticket.generation,
        receiver_id:ticket.receiver_id,connection_marker:ticket.connection_marker}));
      else if(frame.type==='client/init'){
        if(model.rejectReason){socket.send(JSON.stringify({$receiver:'error',generation:ticket.generation,
          reason_code:model.rejectReason,message:'Private upstream detail must not be shown'}));return;}
        if(model.gracefulRelay&&model.maActive){socket.send(JSON.stringify({$receiver:'error',generation:ticket.generation,reason_code:'ma_already_connected'}));return;}
        model.maActive=true;socket.send(JSON.stringify({$receiver:'verified',generation:ticket.generation,
          player_id:ticket.receiver_id,name:'Fixture receiver',ready:true}));
      }
      else if(frame.$receiver==='disconnect'&&model.gracefulRelay)relayClosed=true;
      else if(frame.$receiver==='telemetry' && model.alive)socket.send(JSON.stringify({$receiver:'alive',generation:ticket.generation}));
      else if(frame.$receiver==='stream_check')socket.send(JSON.stringify({$receiver:'stream_allowed',generation:ticket.generation,
        permit_id:frame.permit_id,stream_id:frame.stream_id,allowed:model.authorize}));
    });
  });
  return {model,errors};
}

async function connectReceiverPage(page,model) {
  await page.goto('/receiver');
  await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(1);
}

async function wakeReceiver(page) {
  await page.evaluate(()=>{
    window.dispatchEvent(new Event('focus'));window.dispatchEvent(new Event('online'));
    document.dispatchEvent(new Event('resume'));document.dispatchEvent(new Event('visibilitychange'));
  });
}

test('receiver wake events never enable a fresh page or recover an initial audio rejection',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();
  await page.goto('/receiver');await wakeReceiver(page);await page.clock.runFor(60000);
  expect(model.ticketCount).toBe(0);
  expect(await page.evaluate(()=>window.receiverEvents)).toEqual([]);
  await page.evaluate(()=>window.fixtureUnlock='deny');await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','blocked');
  await wakeReceiver(page);await page.clock.runFor(60000);
  expect(model.ticketCount).toBe(0);expect(errors).toEqual([]);
});

test('receiver recovery coalesces wake events and fences callbacks from the old audio generation',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();
  await connectReceiverPage(page,model);let release;
  model.holdTicket=()=>new Promise(resolve=>release=resolve);
  await page.evaluate(()=>{window.oldReceiverCore=window.receiverCore;window.receiverCore.onConnectionClose();});
  await wakeReceiver(page);await page.clock.runFor(1100);
  await expect.poll(()=>Boolean(release)).toBe(true);
  await wakeReceiver(page);await page.clock.runFor(2000);
  expect(model.ticketCount).toBe(2);expect(model.sockets).toHaveLength(1);
  release();await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  await page.evaluate(()=>{
    window.oldReceiverCore.onConnectionClose();
    window.receiverCore.onStreamStart({},false);
    window.receiverCore.onAudioData({generation:1,serverTimeUs:0,sampleRate:48000,samples:[new Float32Array(480)]});
  });
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.requests[0].body.receiver_id).toBe(model.requests[1].body.receiver_id);
  expect(model.requests[0].body.connection_marker).not.toBe(model.requests[1].body.connection_marker);
  expect(model.frames.some(frame=>frame.$receiver==='prepared'||frame.type==='client/command')).toBe(false);
  expect(model.requests.every(request=>request.path==='/api/receivers/ticket')).toBe(true);
  expect(await page.evaluate(()=>window.receiverEvents.includes('source:start'))).toBe(false);
  expect(errors).toEqual([]);
});

test('a stalled recovery ticket is aborted by its deadline and cannot prevent the next serialized attempt',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();await connectReceiverPage(page,model);
  let release;model.holdTicket=()=>new Promise(resolve=>release=resolve);
  await page.evaluate(()=>window.receiverCore.onConnectionClose());await page.clock.runFor(1100);
  await expect.poll(()=>Boolean(release)).toBe(true);
  await page.clock.runFor(10100);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','offline');
  expect(await page.evaluate(()=>window.fetchAborts)).toEqual(['/api/receivers/ticket']);
  release();await page.clock.runFor(2100);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(3);expect(model.sockets).toHaveLength(2);expect(errors).toEqual([]);
});

test('an enabled hidden receiver recovers when its JavaScript is runnable without requiring its panel to become visible',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();await connectReceiverPage(page,model);
  await page.evaluate(()=>{
    Object.defineProperty(document,'visibilityState',{configurable:true,get:()=> 'hidden'});
    document.dispatchEvent(new Event('visibilitychange'));window.receiverCore.onConnectionClose();
  });
  await page.clock.runFor(1100);await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(2);expect(await page.evaluate(()=>document.visibilityState)).toBe('hidden');
  expect(await page.evaluate(()=>window.receiverEvents.includes('source:start'))).toBe(false);expect(errors).toEqual([]);
});

test('Disconnect cancels automatic recovery both while waiting and while its ticket is pending',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();
  await connectReceiverPage(page,model);
  await page.evaluate(()=>window.receiverCore.onConnectionClose());
  await expect(page.locator('#disconnect-receiver')).toBeVisible();
  await page.locator('#disconnect-receiver').click();await wakeReceiver(page);await page.clock.runFor(60000);
  expect(model.ticketCount).toBe(1);
  await page.locator('#enable-audio').click();await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  let release;model.holdTicket=()=>new Promise(resolve=>release=resolve);
  await page.evaluate(()=>window.receiverCore.onConnectionClose());await page.clock.runFor(1100);
  await expect.poll(()=>Boolean(release)).toBe(true);
  await page.locator('#disconnect-receiver').click();release();
  await wakeReceiver(page);await page.clock.runFor(60000);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','offline');
  expect(model.ticketCount).toBe(3);expect(model.sockets).toHaveLength(2);
  expect(model.frames.some(frame=>frame.type==='client/command')).toBe(false);expect(errors).toEqual([]);
});

for(const mode of ['deny','hang','suspended'])test(`automatic audio unlock ${mode} falls back to a bounded Enable audio gesture`,async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();
  await connectReceiverPage(page,model);
  await page.evaluate(mode=>{window.fixtureUnlock=mode;window.receiverScheduler.context.state='interrupted';window.receiverScheduler.context.dispatchEvent(new Event('statechange'));},mode);
  await page.clock.runFor(3200);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','blocked');
  await expect(page.locator('#enable-audio')).toHaveText('Enable audio');
  await wakeReceiver(page);await page.clock.runFor(60000);expect(model.ticketCount).toBe(1);
  await page.evaluate(()=>window.fixtureUnlock=null);await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(2);
  expect(await page.evaluate(()=>window.receiverEvents.includes('source:start'))).toBe(false);expect(errors).toEqual([]);
});

test('synchronous constructor audio loss closes its unassigned candidate and cannot arm recovery',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();await page.goto('/receiver');
  await page.evaluate(()=>window.fixtureConstructorLoss=true);await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','blocked');
  await wakeReceiver(page);await page.clock.runFor(60000);
  expect(model.ticketCount).toBe(0);
  expect(await page.evaluate(()=>window.receiverEvents.filter(event=>event==='audio:close'))).toHaveLength(1);
  await page.evaluate(()=>window.fixtureConstructorLoss=false);await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');expect(errors).toEqual([]);
});

test('automatic recovery exhausts a finite retry budget and real connectivity restoration permits a fresh cycle',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();await connectReceiverPage(page,model);
  model.ticketStatus=503;await page.evaluate(()=>window.receiverCore.onConnectionClose());
  for(const [index,delay] of [1100,2100,4100,8100,15100].entries()){
    await page.clock.runFor(delay);await expect.poll(()=>model.ticketCount).toBe(index+2);
    await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','offline');
  }
  await wakeReceiver(page);await wakeReceiver(page);await page.clock.runFor(60000);
  expect(model.ticketCount).toBe(6);await expect(page.locator('#enable-audio')).toBeVisible();
  model.ticketStatus=200;
  await page.evaluate(()=>{window.dispatchEvent(new Event('offline'));window.dispatchEvent(new Event('online'));});
  await page.clock.runFor(1100);await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(7);expect(model.frames.some(frame=>frame.type==='client/command')).toBe(false);
  expect(errors).toEqual([]);
});

for(const restore of ['resume then pageshow','pageshow only'])test(`BFcache ${restore} restores one receiver while ordinary page destruction opts out`,async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();await connectReceiverPage(page,model);
  await page.evaluate(()=>{window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}));document.dispatchEvent(new Event('freeze'));});
  await page.clock.runFor(60000);expect(model.ticketCount).toBe(1);
  await page.evaluate(restore=>{
    if(restore==='resume then pageshow')document.dispatchEvent(new Event('resume'));
    window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));
  },restore);
  await page.clock.runFor(1100);await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(2);
  await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:false})));
  await wakeReceiver(page);await page.clock.runFor(60000);
  expect(model.ticketCount).toBe(2);expect(await page.evaluate(()=>window.receiverEvents.includes('source:start'))).toBe(false);
  expect(errors).toEqual([]);
});

test('explicit Disconnect forwards SDK goodbye before relay close and permits immediate reconnect',async({page})=>{
  const {model,errors}=await receiverPageFixture(page,{gracefulRelay:true});
  await page.addInitScript(()=>{window.emitFixtureGoodbye=true;});
  await connectReceiverPage(page,model);
  const prepare={generation:model.latestTicket.generation,$receiver:'prepare',permit_id:'farewell-permit'};
  model.sockets[0].send(JSON.stringify(prepare));
  await expect.poll(()=>model.frames.some(frame=>frame.$receiver==='prepared')).toBe(true);
  await page.evaluate(()=>{
    window.receiverCore.onStreamStart({},false);
    window.receiverCore.onAudioData({generation:1,serverTimeUs:0,sampleRate:48000,samples:[new Float32Array(480)]});
  });
  await expect.poll(()=>page.evaluate(()=>window.receiverEvents.includes('source:start'))).toBe(true);
  await page.locator('#disconnect-receiver').click();
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','offline');
  await expect.poll(()=>model.forwardedGoodbyes).toBe(1);
  expect(model.maActive).toBe(false);expect(model.droppedGoodbyes).toBe(0);
  expect(model.frames.some(frame=>frame.$receiver==='disconnect')).toBe(false);
  const events=await page.evaluate(()=>window.receiverEvents);
  expect(events.indexOf('source:stop')).toBeLessThan(events.indexOf('protocol:goodbye'));
  expect(events.filter(event=>event==='audio:close')).toHaveLength(1);
  await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(2);expect(model.sockets).toHaveLength(2);
  expect(model.frames.some(frame=>frame.type==='client/command')).toBe(false);
  expect(errors).toEqual([]);
});

test('embedded receiver Back hides its host panel and reopening keeps its audio permission and live heartbeat',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);
  await page.route('**/embedded-host',route=>route.fulfill({contentType:'text/html',body:`<!doctype html><button id="reopen">Open receiver</button><section id="panel"><iframe id="receiver-frame" src="/receiver?embedded=1" allow="autoplay"></iframe></section><script>document.querySelector('#reopen').onclick=()=>document.querySelector('#panel').hidden=false;window.receiverHints=[];addEventListener('message',e=>{if(e.origin!==location.origin||e.source!==document.querySelector('iframe').contentWindow)return;window.receiverHints.push(e.data.type);if(e.data.type==='english-listening:receiver-return')document.querySelector('#panel').hidden=true;});</script>`}));
  await page.goto('/embedded-host');const receiver=page.frameLocator('#receiver-frame');
  await receiver.locator('#enable-audio').click();
  await expect(receiver.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  const origin=await receiver.locator('body').evaluate(()=>performance.timeOrigin);
  const before=model.frames.filter(frame=>frame.$receiver==='telemetry').length;
  await receiver.locator('#back-controls').click();
  await expect(page.locator('#panel')).toBeHidden();
  await expect.poll(()=>model.frames.filter(frame=>frame.$receiver==='telemetry').length).toBeGreaterThanOrEqual(before+3);
  await page.locator('#reopen').click();
  await expect(receiver.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  await expect(receiver.locator('#enable-audio')).toBeHidden();
  expect(await receiver.locator('body').evaluate(()=>performance.timeOrigin)).toBe(origin);
  expect(await receiver.locator('body').evaluate(()=>window.receiverEvents)).not.toContain('audio:close');
  expect(model.ticketCount).toBe(1);expect(model.sockets).toHaveLength(1);
  expect(await page.evaluate(()=>window.receiverHints)).toContain('english-listening:receiver-changed');
  expect(await page.evaluate(()=>window.receiverHints)).toContain('english-listening:receiver-return');
  expect(errors).toEqual([]);
});

test('dedicated receiver waits for its own audio gesture, signs in through same-origin transport and has no duplicate playback controls',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);
  await page.goto('/receiver');
  await expect(page.locator('#receiver-status')).toHaveText('Audio not enabled');
  expect(model.requests).toEqual([]);expect(model.sockets).toEqual([]);
  await expect(page.getByRole('button',{name:/^(Pause|Resume|Listen now|Use for this plan)$/})).toHaveCount(0);
  await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  const snapshots=await page.evaluate(()=>window.fetchSnapshots);
  expect(snapshots[0].path).toBe('/api/receivers/ticket');expect(snapshots[0].events).toContain('audio:unlock');
  expect(model.requests[0].headers['x-requested-with']).toBe('EnglishListening');
  expect(page.url()).not.toContain('private-fixture-ticket');
  expect(model.frames.some(frame=>frame.$receiver==='admit')).toBe(true);
  expect(model.frames.some(frame=>frame.type==='client/command')).toBe(false);
  await expect(page.locator('#receiver-volume')).toHaveValue('40');
  expect(errors).toEqual([]);
});

test('dedicated receiver prepares before acknowledging and releases first samples only after stream authorization',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await connectReceiverPage(page,model);
  model.sockets[0].send(JSON.stringify({$receiver:'prepare',generation:model.latestTicket.generation,permit_id:'permit-a'}));
  await expect.poll(()=>model.frames.some(frame=>frame.$receiver==='prepared' && frame.permit_id==='permit-a')).toBe(true);
  const prepared=await page.evaluate(()=>({events:window.receiverEvents,submissions:window.receiverEvents.filter(item=>item.startsWith('audio:submit:')).length}));
  expect(prepared.events).toContain('protocol:reset');expect(prepared.submissions).toBe(0);
  await page.evaluate(()=>{
    window.receiverCore.onStreamStart({},false);
    window.receiverCore.onAudioData({generation:1,serverTimeUs:0,sampleRate:48000,samples:[new Float32Array(480)]});
  });
  await expect.poll(()=>model.frames.some(frame=>frame.$receiver==='stream_check' && frame.permit_id==='permit-a')).toBe(true);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','receiving');
  await expect.poll(()=>page.evaluate(()=>window.receiverEvents.filter(item=>item.startsWith('audio:submit:')).length)).toBe(1);
  await expect(page.locator('#current-track')).toHaveText('Fixture story');
  await page.evaluate(()=>window.receiverCore.emitMetadata('Updated story title'));
  await expect(page.locator('#current-track')).toHaveText('Updated story title');
  expect(model.requests.every(request=>request.path==='/api/receivers/ticket')).toBe(true);expect(errors).toEqual([]);
});

test('dedicated receiver audio suspension closes rendering immediately and reconnect does not resume old audio',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await connectReceiverPage(page,model);
  await page.evaluate(()=>{window.receiverScheduler.context.state='interrupted';window.receiverScheduler.context.dispatchEvent(new Event('statechange'));});
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','blocked');
  await expect(page.locator('#enable-audio')).toHaveText('Enable audio');
  expect(await page.evaluate(()=>window.receiverEvents)).toContain('audio:close');
  await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(2);expect(model.requests).toHaveLength(2);
  await page.evaluate(()=>{
    window.receiverCore.onStreamStart({},false);
    window.receiverCore.onAudioData({generation:1,serverTimeUs:0,sampleRate:48000,samples:[new Float32Array(480)]});
  });
  expect(await page.evaluate(()=>window.receiverEvents.filter(item=>item.startsWith('audio:submit:')))).toEqual([]);
  expect(model.frames.some(frame=>frame.$receiver==='prepared')).toBe(false);expect(errors).toEqual([]);
});

test('dedicated receiver automatically recovers an expired lease without resuming old audio',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();
  await connectReceiverPage(page,model);
  model.sockets[0].send(JSON.stringify({$receiver:'prepare',generation:model.latestTicket.generation,permit_id:'lease-permit'}));
  await expect.poll(()=>model.frames.some(frame=>frame.$receiver==='prepared')).toBe(true);
  model.alive=false;
  await page.clock.runFor(6100);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','offline');
  await expect(page.locator('#enable-audio')).toHaveText('Reconnect');
  await expect(page.locator('#receiver-detail')).toContainText('automatically');
  expect(await page.evaluate(()=>window.receiverEvents)).toContain('audio:close');
  expect(model.ticketCount).toBe(1);model.alive=true;await page.clock.runFor(1100);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(2);expect(model.frames.some(frame=>frame.type==='client/command')).toBe(false);
  expect(await page.evaluate(()=>window.receiverEvents.includes('source:start'))).toBe(false);expect(errors).toEqual([]);
});

test('verified idle receiver survives throttled timer gaps and refreshes once after an acknowledged wake',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();await connectReceiverPage(page,model);
  const generation=model.latestTicket.generation;
  await page.evaluate(()=>{
    window.receiverWakeHints=[];window.wakeHintChannel=new BroadcastChannel('english-listening.receiver.lifecycle');
    window.wakeHintChannel.onmessage=event=>window.receiverWakeHints.push(event.data);
  });
  model.alive=false;const before=model.frames.filter(frame=>frame.$receiver==='telemetry').length;
  await page.clock.fastForward(20000);
  await expect.poll(()=>model.frames.filter(frame=>frame.$receiver==='telemetry').length).toBeGreaterThan(before);
  await page.clock.fastForward(20000);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(1);expect(model.sockets).toHaveLength(1);
  expect(await page.evaluate(()=>window.receiverEvents.includes('audio:close'))).toBe(false);
  model.alive=true;const wakeBefore=model.frames.filter(frame=>frame.$receiver==='telemetry').length;
  await wakeReceiver(page);
  await expect.poll(()=>page.evaluate(()=>window.receiverWakeHints.length)).toBe(1);
  expect(model.frames.filter(frame=>frame.$receiver==='telemetry').length).toBe(wakeBefore+1);
  await page.clock.runFor(3500);expect(await page.evaluate(()=>window.receiverWakeHints.length)).toBe(1);
  expect(model.latestTicket.generation).toBe(generation);expect(model.ticketCount).toBe(1);
  expect(model.frames.some(frame=>frame.type==='client/command')).toBe(false);
  expect(await page.evaluate(()=>window.receiverEvents.includes('source:start'))).toBe(false);expect(errors).toEqual([]);
});

test('an active permit fails closed after a throttled timer gap and recovery needs a new generation permit',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await page.clock.install();await connectReceiverPage(page,model);
  const oldGeneration=model.latestTicket.generation;
  model.sockets[0].send(JSON.stringify({$receiver:'prepare',generation:oldGeneration,permit_id:'old-gap-permit'}));
  await expect.poll(()=>model.frames.some(frame=>frame.$receiver==='prepared')).toBe(true);
  await page.evaluate(()=>{
    window.oldGapCore=window.receiverCore;window.receiverCore.onStreamStart({},false);
    window.receiverCore.onAudioData({generation:1,serverTimeUs:0,sampleRate:48000,samples:[new Float32Array(480)]});
  });
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','receiving');
  expect(await page.evaluate(()=>window.receiverEvents.filter(event=>event==='source:start').length)).toBe(1);
  model.alive=false;await page.clock.fastForward(20000);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','offline');
  expect(await page.evaluate(()=>window.receiverEvents.includes('source:stop'))).toBe(true);
  model.alive=true;await page.clock.runFor(1100);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');expect(model.ticketCount).toBe(2);
  expect(model.latestTicket.generation).not.toBe(oldGeneration);
  model.sockets[1].send(JSON.stringify({$receiver:'prepare',generation:oldGeneration,permit_id:'old-gap-permit'}));
  await page.evaluate(()=>{
    window.oldGapCore.onAudioData({generation:1,serverTimeUs:0,sampleRate:48000,samples:[new Float32Array(480)]});
    window.receiverCore.onStreamStart({},false);
    window.receiverCore.onAudioData({generation:1,serverTimeUs:0,sampleRate:48000,samples:[new Float32Array(480)]});
  });
  expect(await page.evaluate(()=>window.receiverEvents.filter(event=>event==='source:start').length)).toBe(1);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.frames.filter(frame=>frame.$receiver==='prepared')).toHaveLength(1);
  expect(model.frames.some(frame=>frame.type==='client/command')).toBe(false);expect(errors).toEqual([]);
});

test('dedicated receiver theme, language and live volume preserve the connection',async({page},testInfo)=>{
  const {model,errors}=await receiverPageFixture(page);await connectReceiverPage(page,model);
  await page.locator('#receiver-volume').evaluate(input=>{input.value='27';input.dispatchEvent(new Event('input',{bubbles:true}));});
  await expect(page.locator('#volume-value')).toHaveText('27%');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('#receiver-status')).toHaveText('已就绪，可接收播放');
  await expect(page.locator('#volume-value')).toHaveText('27%');
  await expect(page.locator('#disconnect-receiver')).toHaveText('断开连接');
  await expect(page.locator('.brand')).toHaveText('布谷铃 · CuckooCue');
  const controls = await page.context().newPage();
  await controls.goto('/');
  await controls.evaluate(() => localStorage.setItem('cuckoocue.theme', 'leaf'));
  await expect(page.locator('html')).toHaveAttribute('data-theme','leaf');
  await expect(page.locator('#brand-mark')).toHaveAttribute('src','/static/icons/cuckoo-leaf.svg');
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  await controls.close();
  expect(model.ticketCount).toBe(1);expect(model.sockets).toHaveLength(1);
  expect(model.frames.some(frame=>frame.type==='client/command')).toBe(false);
  expect(model.requests.every(request=>request.path==='/api/receivers/ticket')).toBe(true);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false);expect(errors).toEqual([]);
  await page.screenshot({path:testInfo.outputPath('receiver-ready.png'),fullPage:true});
});

test('disconnect during ticket creation fences its late response and never starts a transport',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);let release;
  model.holdTicket=()=>new Promise(resolve=>release=resolve);
  await page.goto('/receiver');await page.locator('#enable-audio').click();
  await expect.poll(()=>Boolean(release)).toBe(true);
  await page.locator('#disconnect-receiver').click();release();
  await page.waitForTimeout(200);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','offline');
  expect(model.sockets).toEqual([]);expect(await page.evaluate(()=>window.receiverEvents)).toContain('audio:close');
  expect(errors).toEqual([]);
});

test('receiver authentication expiry uses a fixed local sign-in return and duplicate connection has useful recovery copy',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);model.ticketStatus=401;
  await page.goto('/receiver');await page.locator('#enable-audio').click();
  await page.waitForURL('**/?return_to=receiver');expect(model.sockets).toEqual([]);
  model.ticketStatus=409;await page.goto('/receiver');await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-error')).toContainText('already open');
  await expect(page.locator('#enable-audio')).toBeVisible();expect(errors).toEqual([]);
});

test('receiver rejection recovery distinguishes occupied and duplicate connections without exposing unknown reasons',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);
  await page.goto('/receiver');
  model.rejectReason='ma_already_connected';await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-error')).toHaveText('This receiver still has an existing connection. Close any other receiver page, or wait briefly and reconnect.');
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','offline');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('#receiver-error')).toHaveText('此接收端仍有连接占用。请关闭其他接收页面，或稍后重新连接。');
  model.rejectReason='duplicate_receiver';await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-error')).toHaveText('本机接收端已在另一页面打开，请返回原来的接收页。');
  model.rejectReason='untrusted-private-reason';await page.locator('#enable-audio').click();
  await expect(page.locator('#receiver-error')).toHaveText('接收端连接失败，请检查连接后重试。');
  await expect(page.locator('body')).not.toContainText('Private upstream detail');
  await expect(page.locator('body')).not.toContainText('untrusted-private-reason');
  expect(model.frames.some(frame=>frame.type==='client/command')).toBe(false);
  expect(errors).toEqual([]);
});

test('late permit controls cannot mislabel a newer receiver session or start an unauthorized stream',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await connectReceiverPage(page,model);
  const frame=fields=>JSON.stringify({generation:model.latestTicket.generation,...fields});
  model.sockets[0].send(frame({$receiver:'stream_allowed',permit_id:'obsolete-permit',stream_id:99,allowed:true}));
  await page.waitForTimeout(100);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(await page.evaluate(()=>window.receiverEvents.filter(item=>item.startsWith('audio:submit:')))).toEqual([]);
  model.sockets[0].send(frame({$receiver:'prepare',permit_id:'current-permit'}));
  await expect.poll(()=>model.frames.some(item=>item.$receiver==='prepared' && item.permit_id==='current-permit')).toBe(true);
  await page.evaluate(()=>{
    window.receiverCore.onStreamStart({},false);
    window.receiverCore.onAudioData({generation:1,serverTimeUs:0,sampleRate:48000,samples:[new Float32Array(480)]});
  });
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','receiving');
  model.sockets[0].send(frame({$receiver:'revoke',permit_id:'obsolete-permit'}));
  await page.waitForTimeout(100);
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','receiving');
  model.sockets[0].send(frame({$receiver:'revoke',permit_id:'current-permit'}));
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(errors).toEqual([]);
});


for(const [fragment,focusBehavior] of [['#plan_2','ignored'],['','throws']])test(`Back uses native navigation when opener focus is ${focusBehavior}, retaining its draft and receiver`,async({page})=>{
  const {model,errors}=await receiverPageFixture(page);
  await page.goto('/'+fragment);
  await page.evaluate(behavior=>{
    window.unsavedDraft={plan:'plan_2',output:'local-receiver',name:'Not saved yet'};
    window.focusCalls=0;
    window.focus=()=>{window.focusCalls++;if(behavior==='throws')throw new Error('Browser denied focus');};
    const link=document.createElement('a');link.id='open-receiver';link.href='/receiver';
    link.target='english-listening-local-receiver';link.textContent='Open receiver';document.body.append(link);
  },focusBehavior);
  const popupPromise=page.waitForEvent('popup');await page.locator('#open-receiver').click();
  const receiver=await popupPromise;await receiver.locator('#enable-audio').click();
  await expect(receiver.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  await receiver.evaluate(()=>document.addEventListener('click',event=>{
    if(event.target.id==='back-controls')window.backDefaultPrevented=event.defaultPrevented;
  }));
  const returned=page.waitForEvent('framenavigated',frame=>frame===page.mainFrame());
  await receiver.locator('#back-controls').click();
  await returned;
  await expect.poll(()=>page.evaluate(()=>window.name)).toMatch(/^english-listening-controls:/);
  expect(await page.evaluate(()=>({draft:window.unsavedDraft,focusCalls:window.focusCalls}))).toEqual({
    draft:{plan:'plan_2',output:'local-receiver',name:'Not saved yet'},focusCalls:0});
  expect(await receiver.evaluate(()=>window.backDefaultPrevented)).toBe(false);
  expect(await receiver.locator('#back-controls').getAttribute('target')).toBe(await page.evaluate(()=>window.name));
  expect((await receiver.locator('#back-controls').getAttribute('href')).endsWith(fragment || '#')).toBe(true);
  expect(new URL(page.url()).hash).toBe(fragment);
  expect(page.context().pages()).toHaveLength(2);
  expect(new URL(receiver.url()).pathname).toBe('/receiver');
  await expect(receiver.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(1);expect(model.sockets).toHaveLength(1);
  expect(await receiver.evaluate(()=>window.receiverEvents)).not.toContain('audio:close');
  expect(errors).toEqual([]);
});

test('a receiver opened directly can open Controls without closing its audio tab',async({page})=>{
  const {model,errors}=await receiverPageFixture(page);await connectReceiverPage(page,model);
  expect(await page.evaluate(()=>window.opener)).toBeNull();
  const controlsPromise=page.waitForEvent('popup');await page.locator('#back-controls').click();
  const controls=await controlsPromise;await controls.waitForURL('**/');
  expect(new URL(page.url()).pathname).toBe('/receiver');
  await expect(page.locator('#receiver-card')).toHaveAttribute('data-state','ready');
  expect(model.ticketCount).toBe(1);expect(await page.evaluate(()=>window.receiverEvents)).not.toContain('audio:close');
  expect(errors).toEqual([]);
});

test('iPhone-like frontend uses PCM and explains foreground scope without overflowing a narrow screen',async({page})=>{
  await page.addInitScript(()=>Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'}));
  await page.setViewportSize({width:320,height:844});
  const {model,errors}=await receiverPageFixture(page);await connectReceiverPage(page,model);
  expect(await page.evaluate(()=>window.receiverCore.options.codecs)).toEqual(['pcm']);
  await expect(page.locator('#device-name')).toHaveText('iPhone · Safari');
  await expect(page.locator('#keep-open')).toContainText('Mobile foreground playback is experimental');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('#keep-open')).toContainText('锁屏和后台播放尚未验证');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false);
  expect(errors).toEqual([]);
});
