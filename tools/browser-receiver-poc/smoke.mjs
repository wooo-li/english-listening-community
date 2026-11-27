import {chromium} from '@playwright/test';
import {readFile,writeFile} from 'node:fs/promises';
const privateDir=process.argv[2];
if(!privateDir)throw new Error('Pass a private evidence directory.');
const cookie=JSON.parse(await readFile(privateDir+'/state/browser-auth.json','utf8'));
const browser=await chromium.launch({channel:'chrome',headless:true,
  args:['--autoplay-policy=user-gesture-required'],ignoreDefaultArgs:['--mute-audio']});
const context=await browser.newContext();
await context.addCookies([cookie]);
const page=await context.newPage();
const messages=[];
page.on('console',msg=>messages.push({type:msg.type(),text:msg.text()}));
page.on('pageerror',error=>messages.push({type:'pageerror',text:error.message}));
try{
 await page.goto(cookie.url);
 await page.waitForFunction(()=>typeof window.receiverDiagnostics==='function');
 console.log('initial',await page.evaluate(()=>window.receiverDiagnostics()));
 await page.getByRole('button',{name:'Enable audio and connect',exact:true}).click();
 await page.waitForFunction(()=>document.getElementById('bind').disabled===false,null,{timeout:20000});
 console.log('connected',await page.evaluate(()=>window.receiverDiagnostics()));
 await page.screenshot({path:privateDir+'/receiver-connected.png'});
 await writeFile(privateDir+'/smoke.json',JSON.stringify({pass:true,diagnostics:await page.evaluate(()=>window.receiverDiagnostics())}));
}finally{
 await writeFile(privateDir+'/smoke-final.json',JSON.stringify({diagnostics:await page.evaluate(()=>window.receiverDiagnostics()),status:await page.locator('#status').textContent()}));
 await writeFile(privateDir+'/browser-console.json',JSON.stringify(messages));
 await browser.close();
}
