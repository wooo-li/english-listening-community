import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

async function adapterFixture(page) {
  await page.route('**/static/receiver-identity.js',route=>route.fulfill({contentType:'application/javascript',
    body:readFileSync(new URL('../../listening/static/receiver-identity.js',import.meta.url),'utf8')}));
  await page.route(url=>url.pathname==='/receiver',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><title>Silent receiver fixture</title><button id=enable>Enable audio fixture</button><p>Receiver fixture</p>'}));
  await page.goto('/tests/ui/fixture.html');
  await page.waitForFunction(()=>window.ready);
  await page.evaluate(async()=>{
    const {ReceiverControls}=await import('/listening/static/receiver-controls.js');
    window.ReceiverControls=ReceiverControls;
    window.readyReceiver={player_id:'verified-receiver',name:'This browser',ready:true,connected:true,generation:2};
    window.offlineReceiver={...window.readyReceiver,ready:false,connected:false,generation:null};
    window.currentResponse=(path,receiver)=>({browser_ref:new URL(path,location.origin).searchParams.get('browser_ref'),
      receiver,managed_players:[{...receiver,this_browser:true}]});
    // These tests exercise authenticated response ordering, not real popups/audio.
    window.browserOpen=window.open;
    window.open=()=>null;
  });
}

test('an older offline read cannot disable a newly verified receiver selection',async({page})=>{
  await adapterFixture(page);
  const result=await page.evaluate(async()=>{
    const association={plan_id:'plan_1',edit_nonce:'edit-for-this-plan',selection_epoch:1};
    let release;
    const controls=new window.ReceiverControls({api:async path=>{
      if(path.includes('/current?'))return new Promise(resolve=>release=()=>resolve(window.currentResponse(path,window.offlineReceiver)));
      return {flow:'verified-flow',...association,status:'ready',receiver:window.readyReceiver};
    },post:async()=>({flow:'verified-flow',expires_in:120}),changed(){}});
    const staleRead=controls.refresh();
    await controls.open(association);
    release();await staleRead;
    const receiver=controls.device('verified-receiver');controls.stop();return receiver;
  });
  expect(result.ready).toBe(true);expect(result.generation).toBe(2);
});

test('a later authenticated offline read still disables a verified receiver',async({page})=>{
  await adapterFixture(page);
  const result=await page.evaluate(async()=>{
    const association={plan_id:'plan_1',edit_nonce:'edit-for-this-plan',selection_epoch:1};
    const controls=new window.ReceiverControls({api:async path=>path.includes('/current?')
      ?window.currentResponse(path,window.offlineReceiver)
      :{flow:'verified-flow',...association,status:'ready',receiver:window.readyReceiver},
    post:async()=>({flow:'verified-flow',expires_in:120}),changed(){}});
    await controls.open(association);await controls.refresh();
    const receiver=controls.device('verified-receiver');controls.stop();return receiver;
  });
  expect(result.ready).toBe(false);expect(result.connected).toBe(false);
});

test('out-of-order status reads retain the newest authenticated receiver state',async({page})=>{
  await adapterFixture(page);
  const result=await page.evaluate(async()=>{
    const reads=[];
    const controls=new window.ReceiverControls({api:path=>new Promise(resolve=>reads.push({path,resolve})),changed(){}});
    const first=controls.refresh(),second=controls.refresh();
    reads[1].resolve(window.currentResponse(reads[1].path,window.readyReceiver));await second;
    reads[0].resolve(window.currentResponse(reads[0].path,window.offlineReceiver));await first;
    const receiver=controls.device('verified-receiver');controls.stop();return receiver;
  });
  expect(result.ready).toBe(true);expect(result.generation).toBe(2);
});

test('receiver returns and reopens the same persistent audio document without a popup',async({page})=>{
  await adapterFixture(page);
  await page.evaluate(()=>{
    window.open=()=>{throw new Error('No browser popup is permitted');};
    window.controls=new window.ReceiverControls({api(){},changed(){}});
    window.controls.openWindow();
  });
  const panel=page.locator('[data-local-receiver-panel]');
  const frame=page.frameLocator('[data-local-receiver-frame]');
  await expect(panel).toBeVisible();
  await expect(frame.locator('p')).toHaveText('Receiver fixture');
  await frame.locator('body').evaluate(()=>{window.audioSessionNonce='keep-this-renderer';});
  // This is the actual same-origin message sent by the embedded receiver Back.
  await frame.locator('body').evaluate(()=>parent.postMessage({type:'english-listening:receiver-return'},location.origin));
  await expect(panel).not.toBeVisible();
  expect(await page.locator('[data-local-receiver-frame]').count()).toBe(1);
  await page.evaluate(()=>window.controls.openWindow());
  await expect(panel).toBeVisible();
  expect(await frame.locator('body').evaluate(()=>window.audioSessionNonce)).toBe('keep-this-renderer');
  expect(page.context().pages()).toHaveLength(1);
  await page.evaluate(()=>window.controls.stop());
  await expect(page.locator('[data-local-receiver-frame]')).toHaveCount(0);
});

test('Escape and the panel Back control hide rather than unload its receiver',async({page})=>{
  await adapterFixture(page);
  await page.evaluate(()=>{
    window.controls=new window.ReceiverControls({api(){},changed(){}});
    window.controls.openWindow();
  });
  const panel=page.locator('[data-local-receiver-panel]');
  const frame=page.frameLocator('[data-local-receiver-frame]');
  await expect(frame.locator('p')).toHaveText('Receiver fixture');
  await frame.locator('body').evaluate(()=>{window.audioSessionNonce='keep-on-escape';});
  await page.locator('[data-close-receiver-panel]').focus();await page.keyboard.press('Escape');
  await expect(panel).not.toBeVisible();
  await page.evaluate(()=>window.controls.openWindow());
  await expect(panel).toBeVisible();
  await page.locator('[data-close-receiver-panel]').click();await expect(panel).not.toBeVisible();
  await page.evaluate(()=>window.controls.openWindow());
  expect(await frame.locator('body').evaluate(()=>window.audioSessionNonce)).toBe('keep-on-escape');
  await page.evaluate(()=>window.controls.stop());
});

test('only a return message from this same-origin receiver may hide the panel',async({page})=>{
  await adapterFixture(page);
  await page.evaluate(()=>{
    window.controls=new window.ReceiverControls({api(){},changed(){}});window.controls.openWindow();
  });
  const panel=page.locator('[data-local-receiver-panel]');
  await expect(page.frameLocator('[data-local-receiver-frame]').locator('p')).toHaveText('Receiver fixture');
  await page.evaluate(()=>{
    window.dispatchEvent(new MessageEvent('message',{origin:location.origin,source:window,data:{type:'english-listening:receiver-return'}}));
    window.dispatchEvent(new MessageEvent('message',{origin:'https://other.invalid',source:window.controls.window,data:{type:'english-listening:receiver-return'}}));
  });
  await expect(panel).toBeVisible();
  await page.evaluate(()=>window.controls.onMessage({origin:location.origin,source:window.controls.window,data:{type:'english-listening:receiver-return'}}));
  await expect(panel).not.toBeVisible();
  await page.evaluate(()=>window.controls.stop());
});

test('receiver panel follows locale and restores its launching control focus',async({page})=>{
  await adapterFixture(page);
  await page.evaluate(()=>{
    const trigger=document.createElement('button');trigger.id='receiver-trigger';trigger.textContent='Open receiver';document.body.append(trigger);
    window.controls=new window.ReceiverControls({api(){},changed(){}});trigger.addEventListener('click',()=>window.controls.openWindow());
  });
  await page.locator('#receiver-trigger').click();
  await expect(page.locator('[data-close-receiver-panel]')).toHaveText('Back to controls');
  await page.evaluate(async()=>{const {setLocalePreference}=await import('/listening/static/locale.js');setLocalePreference('zh-Hans');});
  await expect(page.locator('[data-close-receiver-panel]')).toHaveText('返回控制页');
  await expect(page.locator('[data-local-receiver-frame]')).toHaveAttribute('title','本机接收端');
  await page.locator('[data-close-receiver-panel]').click();
  await expect(page.locator('#receiver-trigger')).toBeFocused();
  await page.evaluate(()=>window.controls.stop());
});

test('draft re-verification binds authenticated readiness without opening or navigating a receiver',async({page})=>{
  await adapterFixture(page);
  const result=await page.evaluate(async()=>{
    let opens=0;window.open=()=>{opens++;throw new Error('must not open');};
    const association={plan_id:'plan_2',edit_nonce:'same-edit-after-timeout',selection_epoch:7};
    const controls=new window.ReceiverControls({api:async()=>({flow:'fresh-flow',...association,status:'ready',receiver:window.readyReceiver}),
      post:async()=>({flow:'fresh-flow',expires_in:120}),changed(){}});
    const verified=await controls.verify(association),current=controls.thisBrowserDevice();controls.stop();
    return {opens,verified,current};
  });
  expect(result.opens).toBe(0);expect(result.verified.player_id).toBe('verified-receiver');
  expect(result.current).toMatchObject({player_id:'verified-receiver',ready:true,this_browser:true});
});

test('draft re-verification rejects a mismatched edit association instead of binding its claimed receiver',async({page})=>{
  await adapterFixture(page);
  const result=await page.evaluate(async()=>{
    const association={plan_id:'plan_2',edit_nonce:'same-edit-after-timeout',selection_epoch:7};
    const controls=new window.ReceiverControls({api:async()=>({flow:'fresh-flow',...association,selection_epoch:6,status:'ready',receiver:window.readyReceiver}),
      post:async()=>({flow:'fresh-flow',expires_in:120}),changed(){}});
    let rejected=false;try{await controls.verify(association);}catch(_){rejected=true;}
    const current=controls.thisBrowserDevice();controls.stop();return {rejected,current};
  });
  expect(result).toEqual({rejected:true,current:null});
});

test('cancelled draft re-verification never creates a launch or opens a page',async({page})=>{
  await adapterFixture(page);
  const result=await page.evaluate(async()=>{
    let writes=0,opens=0;window.open=()=>{opens++;};
    const controller=new AbortController();controller.abort();
    const controls=new window.ReceiverControls({api(){throw new Error('must not read');},post(){writes++;},changed(){}});
    let error='';try{await controls.verify({plan_id:'plan_1',edit_nonce:'cancelled-edit',selection_epoch:1,signal:controller.signal});}
    catch(caught){error=caught.name;}controls.stop();return {writes,opens,error};
  });
  expect(result).toEqual({writes:0,opens:0,error:'AbortError'});
});
