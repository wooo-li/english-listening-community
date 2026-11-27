import assert from 'node:assert/strict';
import {chromium} from '@playwright/test';
import {readFile,writeFile} from 'node:fs/promises';
process.umask(0o077);
const privateDir=process.argv[2];
const cookie=JSON.parse(await readFile(privateDir+'/state/browser-auth.json','utf8'));
const browser=await chromium.launch({channel:'chrome',headless:true,
 args:['--autoplay-policy=document-user-activation-required','--disable-features=PreloadMediaEngagementData,MediaEngagementBypassAutoplayPolicies'],ignoreDefaultArgs:['--mute-audio']});
const report={checks:[],browser:browser.version()};
const context=await browser.newContext();await context.addCookies([cookie]);
const page=await context.newPage();
const messages=[];page.on('console',msg=>{if(['error','warning'].includes(msg.type()))messages.push({type:msg.type(),text:msg.text()});});
try{
 await page.goto(cookie.url);await page.waitForFunction(()=>typeof window.receiverDiagnostics==='function');
 assert.equal((await page.evaluate(()=>window.receiverDiagnostics())).secureContext,false);
 await page.getByRole('button',{name:'Enable audio and connect',exact:true}).click();
 await page.waitForFunction(()=>document.getElementById('bind').disabled===false,null,{timeout:20000});
 report.checks.push('LAN HTTP identity registration and gesture audio unlock');
 await page.getByRole('button',{name:'Bind verified receiver',exact:true}).click();
 await page.waitForFunction(()=>document.getElementById('play').disabled===false);
 await page.getByRole('button',{name:'Listen now / Resume',exact:true}).click();
 await page.waitForFunction(()=>window.receiverDiagnostics().submittedSamples>44100,null,{timeout:20000});
 await page.waitForTimeout(5000);
 report.audio=await page.evaluate(()=>window.receiverDiagnostics());
 assert.equal(report.audio.audioState,'running');assert(report.audio.peak>0.001);
 assert.equal(report.audio.secureContext,false);assert(report.audio.submittedSamples>44100);
 report.checks.push('Nonsecure-origin FLAC/PCM decoding supplies nonzero PCM to running audio renderer');
 await page.getByRole('button',{name:'Disconnect',exact:true}).click();
 assert.equal((await page.evaluate(()=>window.receiverDiagnostics())).renderAllowed,false);
 report.checks.push('Explicit disconnect closes local rendering');report.pass=true;
 console.log(JSON.stringify({pass:true,checks:report.checks,secureContext:report.audio.secureContext,
   webCodecs:report.audio.webCodecs,streamFormat:report.audio.streamFormat,submittedSamples:report.audio.submittedSamples,peak:report.audio.peak}));
}catch(error){report.pass=false;report.error=String(error.stack||error);console.error(error.message);process.exitCode=1;}
finally{await writeFile(privateDir+'/lan-verification-private.json',JSON.stringify(report,null,2));await writeFile(privateDir+'/console-private.json',JSON.stringify(messages));await browser.close();}
