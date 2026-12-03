import {test, expect} from '@playwright/test';
import {writeFileSync} from 'node:fs';

// Actual pinned SDK and native Web Audio scheduling, with a controlled clock
// filter and synthetic PCM input. No MA/socket connection is made. In addition
// to Chromium's mute flag, the scheduler's gain node is disconnected before any
// source is submitted, so this test cannot send sound to a physical output.
test.use({launchOptions:async({browserName},use)=>{
  await use({...(browserName==='chromium' && process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
    ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH} : {}),args:['--mute-audio']});
}});

for(const endBeforeApproval of [false,true]){
test('pinned SDK preserves held PCM first and final samples '+(endBeforeApproval?'when end precedes authorization and time sync':'after delayed authorization and time sync'),async({page},testInfo)=>{
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto('/tests/ui/fixture.html');
  await page.evaluate(async()=>{
    const {ReceiverAudio}=await import('/listening/static/receiver-audio.js');
    window.nativeReceiverEvidence={sources:[],ended:0,losses:[],streamChecks:[],transportWrites:0};
    const button=document.createElement('button');button.id='start-native-receiver';button.textContent='Start silent SDK fixture';
    document.body.append(button);
    button.addEventListener('click',()=>{
      const evidence=window.nativeReceiverEvidence;
      const adapter=new ReceiverAudio({transport:{readyState:WebSocket.OPEN,
        send(){evidence.transportWrites++;throw new Error('No protocol connection is allowed in this fixture');},close(){}},
        name:'Silent SDK fixture',marker:'fixture',onState(){},
        onLost:reason=>evidence.losses.push(reason),onStream:(stream,permit)=>evidence.streamChecks.push({stream,permit})});
      adapter.scheduler.gainNode.disconnect();
      adapter.scheduler.gainNode.gain.value=0;
      const context=adapter.context,create=context.createBufferSource.bind(context);
      context.createBufferSource=(...args)=>{
        const source=create(...args),start=source.start.bind(source);
        source.start=(when=0,offset=0,...rest)=>{
          const data=source.buffer.getChannelData(0);
          evidence.sources.push({when,offset,at:context.currentTime,length:data.length,
            first:data[0],last:data.at(-1),duration:source.buffer.duration});
          source.addEventListener('ended',()=>evidence.ended++);
          return start(when,offset,...rest);
        };
        return source;
      };
      window.nativeReceiver=adapter;
    },{once:true});
  });
  await page.locator('#start-native-receiver').click();
  await page.waitForFunction(()=>window.nativeReceiver?.context.state==='running');
  const pending=await page.evaluate(async endBeforeApproval=>{
    const adapter=window.nativeReceiver,core=adapter.core,evidence=window.nativeReceiverEvidence;
    const serverOffset=4_000_000_000_000;
    const timestamp=Math.floor(performance.now()*1000)+serverOffset-2_000_000;
    adapter.prepare('fixture-permit');
    const format={codec:'pcm',sample_rate:48000,channels:1,bit_depth:16};
    core._stateManager.currentStreamFormat=format;
    core.handleStreamStart(format,false);
    const frame=(at,first,last)=>{
      const frames=9600,buffer=new ArrayBuffer(13+frames*2),view=new DataView(buffer);
      view.setUint8(0,4);view.setBigInt64(1,BigInt(at),false);
      view.setInt16(13,first,true);view.setInt16(13+(frames-1)*2,last,true);
      return buffer;
    };
    core.handleBinaryMessage(frame(timestamp,12288,4096));
    core.handleBinaryMessage(frame(timestamp+200_000,8192,-8192));
    await new Promise(resolve=>setTimeout(resolve,0));
    const beforeApproval={pending:adapter.pending.length,submitted:adapter.submitted,sources:evidence.sources.length};
    const ownedStream=evidence.streamChecks.at(-1).stream;evidence.logicalStream=ownedStream;
    if(endBeforeApproval)core.handleStreamEnd();
    adapter.allowStream(ownedStream,'fixture-permit',true);
    const beforeSync={pending:adapter.pending.length,submitted:adapter.submitted,offset:adapter.streamOffsetUs,synced:core.timeSyncInfo.synced};
    // Use the pinned filter's actual update API. No time, network or MA state is
    // borrowed from the household; this deliberately models a late clock proof.
    core._timeFilter.update(serverOffset,1000,Math.floor(performance.now()*1000));
    adapter.telemetry();
    evidence.offset=adapter.streamOffsetUs;
    evidence.synced=core.timeSyncInfo.synced;
    evidence.permit=adapter.permit;
    return {beforeApproval,beforeSync,submitted:adapter.submitted};
  },endBeforeApproval);
  expect(pending.beforeApproval).toEqual({pending:2,submitted:0,sources:0});
  expect(pending.beforeSync).toEqual({pending:2,submitted:0,offset:null,synced:false});
  expect(pending.submitted).toBe(2);
  await expect.poll(()=>page.evaluate(()=>window.nativeReceiverEvidence.sources.length)).toBe(2);
  // stream/end must leave already-scheduled final samples free to drain.
  const endProof=await page.evaluate(endBeforeApproval=>{
    const adapter=window.nativeReceiver;if(!endBeforeApproval)adapter.core.handleStreamEnd();
    const drained=adapter.telemetry().stream_drained;window.nativeReceiverEvidence.drainedAtStreamEnd=drained;
    window.nativeReceiverEvidence.coreGenerationAtEnd=adapter.core._stateManager.streamGeneration;
    window.nativeReceiverEvidence.rendererGenerationAtEnd=adapter.scheduler.stateManager.streamGeneration;
    return drained;
  },endBeforeApproval);
  expect(endProof).toBe(false);
  await expect.poll(()=>page.evaluate(()=>window.nativeReceiverEvidence.ended)).toBe(2);
  await expect.poll(()=>page.evaluate(()=>window.nativeReceiver.telemetry().stream_drained)).toBe(true);
  const evidence=await page.evaluate(()=>{
    const adapter=window.nativeReceiver,evidence=window.nativeReceiverEvidence;
    const telemetry=adapter.telemetry();
    evidence.renderedSeconds=telemetry.rendered_seconds;evidence.streamDrained=telemetry.stream_drained;
    adapter.prepare('replacement-permit');evidence.drainedAfterPrepare=adapter.telemetry().stream_drained;
    adapter.close();return evidence;
  });
  expect(evidence.synced).toBe(true);expect(evidence.offset).toBeGreaterThan(2_000_000);
  expect(evidence.drainedAtStreamEnd).toBe(false);expect(evidence.streamDrained).toBe(true);expect(evidence.drainedAfterPrepare).toBe(false);
  expect(evidence.coreGenerationAtEnd).toBeGreaterThan(evidence.logicalStream);
  expect(evidence.rendererGenerationAtEnd).toBe(evidence.logicalStream);
  expect(evidence.transportWrites).toBe(0);expect(evidence.losses).toEqual([]);
  expect(evidence.sources.map(source=>source.first)).toEqual([.375,.25]);
  expect(evidence.sources.map(source=>source.last)).toEqual([.125,-.25]);
  for(const source of evidence.sources){
    expect(source.offset).toBe(0);expect(source.length).toBe(9600);
    expect(source.duration).toBeCloseTo(.2,6);expect(source.when).toBeGreaterThanOrEqual(source.at);
  }
  expect(evidence.sources[1].when-evidence.sources[0].when).toBeCloseTo(.2,3);
  expect(evidence.renderedSeconds).toBeGreaterThan(.35);expect(evidence.renderedSeconds).toBeLessThanOrEqual(.4001);
  expect(errors).toEqual([]);
  writeFileSync(testInfo.outputPath('receiver-sdk-evidence.json'),JSON.stringify(evidence,null,2));
});
}

test('a local voice cue decodes on the receiver outside its learning clock',async ({page})=>{
  await page.route('**/static/announcements/*.mp3',route=>{
    const filename=new URL(route.request().url()).pathname.split('/').pop();
    return route.fulfill({path:`listening/static/announcements/${filename}`,contentType:'audio/mpeg'});
  });
  await page.goto('/tests/ui/fixture.html');
  await page.evaluate(()=>{
    const button=document.createElement('button');button.id='validate-cue';document.body.append(button);
    button.onclick=async()=>{
      const context=new AudioContext();
      try {
        await context.resume();
        const {ReceiverAudio}=await import('/listening/static/receiver-audio.js');
        const audio=Object.create(ReceiverAudio.prototype);
        Object.assign(audio,{context,core:{volume:0,muted:true},permit:null,submitted:0});
        window.cueResult={played:await audio.announce('test','zh','start'),submitted:audio.submitted,permit:audio.permit};
      } finally {await context.close();}
    };
  });
  await page.locator('#validate-cue').evaluate(button=>{button.textContent='Test cue';});
  await page.locator('#validate-cue').click();
  await expect.poll(()=>page.evaluate(()=>window.cueResult),{timeout:10000})
    .toEqual({played:true,submitted:0,permit:null});
});
