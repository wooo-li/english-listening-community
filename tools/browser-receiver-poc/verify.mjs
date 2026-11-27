import assert from 'node:assert/strict';
import {chromium} from '@playwright/test';
import {readFile,writeFile} from 'node:fs/promises';
process.umask(0o077);
const privateDir=process.argv[2];
if(!privateDir)throw new Error('Pass a private evidence directory.');
const cookie=JSON.parse(await readFile(privateDir+'/state/browser-auth.json','utf8'));
const report={checks:[],snapshots:[],browser:null};
const record=(name,details={})=>{report.checks.push({name,pass:true,...details});console.log('PASS',name);};
const browser=await chromium.launch({channel:'chrome',headless:true,
 args:['--autoplay-policy=document-user-activation-required',
       '--disable-features=PreloadMediaEngagementData,MediaEngagementBypassAutoplayPolicies'],
 ignoreDefaultArgs:['--mute-audio']});
report.browser=browser.version();
const context=await browser.newContext();await context.addCookies([cookie]);
const baselineMutationCount=(await (await context.request.get(cookie.url+'/api/state')).json()).mutation_count;
const messages=[];
async function open(ctx){
 const page=await ctx.newPage();
 page.on('pageerror',e=>messages.push({type:'pageerror',text:e.message}));
 page.on('console',msg=>{if(msg.type()==='error'||msg.type()==='warning')messages.push({type:msg.type(),text:msg.text()});});
 await page.goto(cookie.url);await page.waitForFunction(()=>typeof window.receiverDiagnostics==='function');return page;
}
async function connect(page){
 await page.getByRole('button',{name:'Enable audio and connect',exact:true}).click();
 await page.waitForFunction(()=>document.getElementById('bind').disabled===false,null,{timeout:20000});
 return await page.evaluate(()=>window.receiverDiagnostics());
}
async function state(diag){
 const response=await context.request.get(cookie.url+'/api/state?receiver_id='+encodeURIComponent(diag.receiverId)+'&connection_marker='+encodeURIComponent(diag.connectionMarker));
 assert.equal(response.status(),200);return await response.json();
}
async function until(read,predicate,ms=15000){
 const end=Date.now()+ms;
 do{const value=await read();if(predicate(value))return value;await new Promise(resolve=>setTimeout(resolve,200));}while(Date.now()<end);
 throw new Error('Expected state not observed before timeout');
}
const snapshot=(label,value)=>{report.snapshots.push({label,...value});};
try{
 // Navigation-time script is not a trusted user activation. Exercise the real
 // browser policy without autoplay-bypass flags or a previously engaged profile.
 await context.addInitScript(()=>{
   const ctx=new AudioContext();window.initialAudioState=ctx.state;
   window.preGestureResume=false;ctx.resume().then(()=>window.preGestureResume=true);
   window.permissionProbe=ctx;
 });
 let page=await open(context);
 await page.waitForTimeout(300);
 const before=await page.evaluate(()=>({initial:window.initialAudioState,resumed:window.preGestureResume,diag:window.receiverDiagnostics()}));
 assert.equal(before.initial,'suspended');assert.equal(before.resumed,false);
 assert.equal(before.diag.renderedFrames,0);record('Fresh profile blocks audio before user interaction');
 await page.evaluate(()=>window.permissionProbe.close());
 const first=await connect(page);assert.equal(first.audioState,'running');assert.equal(first.renderAllowed,false);
 const initial=await state(first);assert.equal(initial.player_id,first.receiverId);assert.equal(initial.mutation_count,baselineMutationCount);
 snapshot('first_identity',first);record('Gesture unlocks audio; verified MA ID matches SDK identity without playing');

 const contextB=await browser.newContext();await contextB.addCookies([cookie]);
 const other=await open(contextB);const second=await connect(other);
 assert.notEqual(first.receiverId,second.receiverId);assert.equal((await state(second)).name,initial.name);
 record('Two same-name browser receivers bind to distinct exact IDs');
 await contextB.close();

 const duplicate=await open(context);await duplicate.getByRole('button',{name:'Enable audio and connect',exact:true}).click();
 await duplicate.waitForTimeout(700);assert.equal((await duplicate.evaluate(()=>window.receiverDiagnostics())).renderAllowed,false);
 assert.equal((await state(first)).generation,first.generation);await duplicate.close();
 assert.equal((await state(first)).verified,true);record('Duplicate tab cannot replace or disconnect the active receiver');

 const wrongTicket=await context.request.post(cookie.url+'/api/ticket',{data:{},headers:{'Origin':'https://untrusted.example','X-Requested-With':'EnglishListening'}});
 assert.equal(wrongTicket.status(),403);record('Wrong Origin cannot obtain a receiver ticket');
 const noAuth=await browser.newContext();const noAuthResponse=await noAuth.request.get(cookie.url+'/api/state');
 assert.equal(noAuthResponse.status(),401);await noAuth.close();record('Unauthenticated receiver API is rejected');

 await page.getByRole('button',{name:'Bind verified receiver',exact:true}).click();
 await page.waitForFunction(()=>document.getElementById('play').disabled===false);
 const bound=await state(first);assert.equal(bound.plan.config.player_id,first.receiverId);assert.equal(bound.plan.config.enabled,false);
 record('Explicit binding saves only the isolated plan and leaves scheduling disabled');
 await page.getByRole('button',{name:'Listen now / Resume',exact:true}).click();
 await until(()=>page.evaluate(()=>window.receiverDiagnostics()),d=>d.renderedFrames>=3,20000);
 await page.waitForTimeout(6000);
 const playing=await state(first);assert.equal(playing.plan.playback_state,'Playing');
 assert(playing.plan.session.remaining_seconds<playing.plan.session.allocated_seconds);
 snapshot('playing',{state:playing,diag:await page.evaluate(()=>window.receiverDiagnostics())});
 record('Live MA stream decodes and reaches the SDK audio renderer');
 const oldSession=playing.plan.session.id;
 await page.close();
 const closed=await until(()=>state(first),s=>s.plan.session?.status==='paused');
 await new Promise(resolve=>setTimeout(resolve,6000));const stillClosed=await state(first);
 assert.equal(stillClosed.plan.session.remaining_seconds,closed.plan.session.remaining_seconds);
 assert.equal(stillClosed.plan.progress.position,closed.plan.progress.position);
 snapshot('closed',{state:stillClosed});record('Closing the receiver pauses and freezes checkpoint/budget');

 page=await open(context);const reopened=await connect(page);assert.equal(reopened.receiverId,first.receiverId);
 assert.notEqual(reopened.generation,first.generation);await page.waitForTimeout(3000);
 const waiting=await state(reopened);const waitingDiag=await page.evaluate(()=>window.receiverDiagnostics());
 assert.equal(waiting.plan.session.id,oldSession);assert.equal(waiting.plan.session.status,'paused');
 assert.equal(waitingDiag.renderedFrames,0);assert.equal(waitingDiag.renderAllowed,false);
 assert.equal(waiting.plan.session.remaining_seconds,closed.plan.session.remaining_seconds);
 record('Reopen preserves identity/session and emits no audio before explicit Resume');

 const stale=await context.request.post(cookie.url+'/api/disconnect',{data:{receiver_id:first.receiverId,generation:first.generation,connection_marker:first.connectionMarker},headers:{'Origin':cookie.url,'X-Requested-With':'EnglishListening'}});
 assert.equal(stale.status(),400);assert.equal((await state(reopened)).verified,true);
 record('Stale page generation/connection marker cannot disconnect its successor');
 await page.getByRole('button',{name:'Listen now / Resume',exact:true}).click();
 await until(()=>page.evaluate(()=>window.receiverDiagnostics()),d=>d.renderedFrames>=3,20000);
 assert.equal((await state(reopened)).plan.session.id,oldSession);record('Explicit Resume continues the same listening session');
 await page.waitForTimeout(2500);await page.evaluate(()=>window.receiverSuspendAudio());
 const suspended=await until(()=>state(reopened),s=>s.plan.session.status==='paused');
 await page.waitForTimeout(2500);const afterSuspend=await state(reopened);
 assert.equal(afterSuspend.plan.session.remaining_seconds,suspended.plan.session.remaining_seconds);
 assert.equal(afterSuspend.plan.progress.position,suspended.plan.progress.position);
 record('Suspended AudioContext invalidates admission and freezes listening time');
 snapshot('suspended',{state:afterSuspend,diag:await page.evaluate(()=>window.receiverDiagnostics())});
 await page.screenshot({path:privateDir+'/receiver-final.png'});
 report.pass=true;
}catch(error){report.pass=false;report.error=String(error.stack||error);console.error(error.message);process.exitCode=1;}
finally{
 await writeFile(privateDir+'/verification-private.json',JSON.stringify(report,null,2));
 await writeFile(privateDir+'/verification-console-private.json',JSON.stringify(messages,null,2));
 await browser.close();
}
