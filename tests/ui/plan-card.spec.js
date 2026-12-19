import {test, expect} from '@playwright/test';
import {PNG} from 'pngjs';

const actions = {
  Playing: ['Pause','Skip today'], Paused: ['Resume','Skip today'],
  'Skipped today': ['Undo skip'], 'Session ended': ['Listen now'],
  Ready: ['Listen now'], Completed: [],
};
const actionCodes = {Playing:['pause','skip_today'],Paused:['play','skip_today'],
  'Skipped today':['undo_skip'],'Session ended':['play'],Ready:['play'],Completed:[]};

test.beforeEach(async ({page}) => {
  page._runtimeErrors=[];
  page.on('pageerror', error=>page._runtimeErrors.push(error.message));
  await page.goto('/tests/ui/fixture.html');
  await page.waitForFunction(() => window.ready);
});

test.afterEach(async ({page}) => {
  expect(page._runtimeErrors).toEqual([]);
});

for (const [state, labels] of Object.entries(actions)) {
  test(`${state} exposes exactly its allowed actions`, async ({page}) => {
    await page.evaluate(({state, codes}) => window.update({playback_state:state,actions:codes}), {state,codes:actionCodes[state]});
    const buttons = page.locator('[aria-label="Playback actions"] button:visible');
    await expect(buttons).toHaveText(labels);
    if (state==='Skipped today') {
      await buttons.first().click();
      expect(await page.evaluate(() => window.requests[0].message.action)).toBe('undo_skip');
    }
  });
}

test('editing stays local and saves the expected revision once', async ({page}) => {
  await expect(page.locator('[data-editor]')).toBeHidden();
  await page.locator('[data-edit]').click();
  await page.locator('[name="name"]').fill('Evening stories');
  expect(await page.evaluate(() => window.requests.length)).toBe(0);
  await page.locator('[data-save]').click();
  const request=await page.evaluate(() => window.requests[0]);
  expect(request.topic).toBe('fixture/listening/plan_1/action');
  expect(request.message).toMatchObject({action:'save',expected_revision:5,config:{name:'Evening stories'}});
  await expect(page.locator('[data-save]')).toBeDisabled();
  await page.evaluate(() => window.ack({config:window.requests[0].message.config,revision:6}));
  await expect(page.locator('[data-editor]')).toBeHidden();
  await expect(page.locator('[data-title]')).toHaveText('Evening stories');
});

test('another device revision preserves local edits and exposes conflict', async ({page}) => {
  await page.locator('[data-edit]').click();
  await page.locator('[name="name"]').fill('Local unsaved name');
  await page.evaluate(() => window.update({revision:6,config:{...window.payload.config,name:'Remote saved name'}}));
  await expect(page.locator('[data-conflict]')).toBeVisible();
  await expect(page.locator('[name="name"]')).toHaveValue('Local unsaved name');
  expect(await page.evaluate(() => window.requests.length)).toBe(0);
});

test('pause pending feedback does not move panels', async ({page}) => {
  await page.evaluate(() => window.update({playback_state:'Playing',actions:['pause','skip_today']}));
  const panels=page.locator('ha-card');
  const before=await panels.evaluateAll(items=>items.map(item=>{const r=item.getBoundingClientRect();return {y:r.y,height:r.height};}));
  await page.locator('[data-pause]').click();
  await page.waitForTimeout(350);
  await expect(page.locator('[data-pause]')).toHaveAttribute('aria-busy','true');
  await expect(page.locator('[data-notice]')).toBeHidden();
  const waiting=await panels.evaluateAll(items=>items.map(item=>{const r=item.getBoundingClientRect();return {y:r.y,height:r.height};}));
  for(let i=0;i<before.length;i++)for(const key of ['y','height'])expect(waiting[i][key]).toBeCloseTo(before[i][key],2);
  await page.evaluate(() => window.ack({playback_state:'Paused',actions:['play','skip_today']}));
  await expect(page.locator('[data-play]')).toHaveText('Resume');
  const after=await panels.evaluateAll(items=>items.map(item=>{const r=item.getBoundingClientRect();return {y:r.y,height:r.height};}));
  for(let i=0;i<before.length;i++)for(const key of ['y','height'])expect(after[i][key]).toBeCloseTo(before[i][key],2);
});

test('paused seeking submits one occurrence-bound request', async ({page}) => {
  await page.evaluate(() => window.update({playback_state:'Paused',actions:['play','skip_today']}));
  const range=page.locator('[data-seek]');
  await expect(range).toBeEnabled();
  await range.evaluate(input=>{input.value='7';input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));input.dispatchEvent(new Event('pointerup',{bubbles:true}));});
  const requests=await page.evaluate(()=>window.requests);
  expect(requests).toHaveLength(1);
  expect(requests[0].message).toMatchObject({action:'seek',position_seconds:7,track_token:'fixture-occurrence'});
  await expect(range).toBeDisabled();
  await expect(page.locator('[data-pause]')).toBeHidden();
});

test('native range pixels never extend the fill beyond the thumb', async ({page}) => {
  await page.evaluate(() => window.update({playback_state:'Paused',actions:['play','skip_today']}));
  for (const position of [0,6.7,8.8,10]) {
    await page.evaluate(position=>window.update({progress:{...window.payload.progress,position}}),position);
    const range=page.locator('[data-seek]');
    await range.scrollIntoViewIfNeeded();
    const image=PNG.sync.read(await range.screenshot());
    const y=Math.floor(image.height/2);
    const blueAt=(x,row)=>{
      const i=(row*image.width+x)*4;
      return image.data[i]<15 && image.data[i+1]>140 && image.data[i+1]<170 && image.data[i+2]>180 && image.data[i+2]<215;
    };
    const thumbRow=[];const centerRow=[];
    for(let x=0;x<image.width;x++) {
      if(blueAt(x,y+5)) thumbRow.push(x);
      if(blueAt(x,y)) centerRow.push(x);
    }
    expect(thumbRow.length).toBeGreaterThan(0);
    const center=(thumbRow[0]+thumbRow.at(-1))/2;
    const size=await range.evaluate(input=>Number.parseFloat(getComputedStyle(input).getPropertyValue('--range-thumb-size')));
    expect(centerRow.at(-1)).toBeLessThanOrEqual(center+size/2+2);
  }
});

test('header keeps only the edit control while weekly schedule owns its status', async ({page}) => {
  await expect(page.locator('.heading-actions [data-edit]')).toBeVisible();
  await expect(page.locator('.heading-actions [data-editing]')).toBeHidden();
  await expect(page.locator('[data-plan-enabled],[data-heading-next],.schedule-caption')).toHaveCount(0);
  await expect(page.locator('[data-schedule-banner]')).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false);
  await page.locator('[data-edit]').click();
  await expect(page.locator('.heading-actions [data-editing]')).toBeVisible();
  await page.locator('[data-cancel]').click();
  await expect(page.locator('.heading-actions [data-edit]')).toBeVisible();
});

test('next session uses the Home Assistant timezone when the card omits one', async ({page}) => {
  await page.evaluate(()=>{
    const card=document.querySelector('english-listening-plan-card');
    card.setConfig({plan_id:'plan_1',state_entity:'sensor.el_fixture_plan_1_state',topic_prefix:'fixture/listening'});
    window.hassTimezone='America/New_York';
    window.update({config:{...window.payload.config,enabled:true},next_run:'2026-01-15T18:00:00+00:00'});
  });
  await expect(page.locator('[data-next]')).toContainText('13:00');
});

test('output device stays in Plan settings and uses the same label position while editing', async ({page}) => {
  const settings=page.locator('ha-card[aria-label="Plan settings"]');
  await expect(settings.locator('[data-output-name]')).toHaveText('Web (Chrome on Mac) · Sendspin');
  await expect(page.locator('ha-card[aria-label="Playback and progress"] [data-output-name]')).toHaveCount(0);
  await expect(page.locator('[name="player_id"]')).toBeHidden();
  await expect(page.locator('[data-refresh-players]')).toBeHidden();
  const before=await page.locator('[data-output-label]').evaluate(el=>{const r=el.getBoundingClientRect(),panel=el.closest('ha-card').getBoundingClientRect();return {x:r.x-panel.x,y:r.y-panel.y};});
  await page.locator('[data-edit]').click();
  await expect(page.locator('[name="player_id"]')).toHaveValue('chrome');
  await expect(page.locator('[data-output-summary]')).toBeHidden();
  const after=await page.locator('label[for="el-output-device"]').evaluate(el=>{const r=el.getBoundingClientRect(),panel=el.closest('ha-card').getBoundingClientRect();return {x:r.x-panel.x,y:r.y-panel.y};});
  // Gecko can round the same layout position by a tiny fraction of a CSS pixel.
  expect(after.x).toBeCloseTo(before.x,2);
  expect(after.y).toBeCloseTo(before.y,2);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false);
});

test('device list loads once per connection and is never periodically refreshed', async ({page}) => {
  expect(await page.evaluate(()=>window.deviceRequests.length)).toBe(1);
  await page.clock.install();
  await page.clock.fastForward(35000);
  await page.evaluate(()=>{for(let i=0;i<4;i++) window.update();});
  expect(await page.evaluate(()=>window.deviceRequests.length)).toBe(1);
  await page.locator('[data-edit]').click();
  expect(await page.evaluate(()=>window.deviceRequests.length)).toBe(1);
  await page.evaluate(()=>{const card=document.querySelector('english-listening-plan-card');card.remove();document.querySelector('main').append(card);});
  expect(await page.evaluate(()=>window.deviceRequests.length)).toBe(2);
});

test('manual device refresh preserves a missing draft selection and does not move fields', async ({page}) => {
  await page.locator('[data-edit]').click();
  await page.locator('[name="player_id"]').selectOption('zeppelin');
  await page.locator('[name="name"]').fill('Unsaved stories');
  const before=await page.locator('[name="name"]').evaluate(el=>el.getBoundingClientRect().y+scrollY);
  await page.evaluate(()=>{window.autoAckPlayers=false;});
  await page.locator('[data-refresh-players]').click();
  await expect(page.locator('[data-refresh-players]')).toHaveAttribute('aria-busy','true');
  await expect(page.locator('[data-refresh-players]')).toBeDisabled();
  await expect(page.locator('[name="player_id"]')).toHaveValue('zeppelin');
  expect(await page.locator('[name="name"]').evaluate(el=>el.getBoundingClientRect().y+scrollY)).toBeCloseTo(before,2);
  await page.evaluate(()=>window.refreshResult({options:window.playerOptions.filter(p=>p.player_id!=='zeppelin')}));
  await expect(page.locator('[name="player_id"]')).toHaveValue('zeppelin');
  await expect(page.locator('[name="player_id"] option[value="zeppelin"]')).toBeDisabled();
  await expect(page.locator('[name="name"]')).toHaveValue('Unsaved stories');
  expect(await page.locator('[name="name"]').evaluate(el=>el.getBoundingClientRect().y+scrollY)).toBeCloseTo(before,2);
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
});

test('saving a new output retargets a paused session immediately without starting it or copying volume', async ({page}) => {
  await page.evaluate(()=>window.update({playback_state:'Paused',actions:['play','skip_today']}));
  const before=await page.evaluate(()=>({progress:window.payload.progress,remaining:window.payload.session.remaining_seconds}));
  await page.locator('[data-edit]').click();
  await page.locator('[name="player_id"]').selectOption('zeppelin');
  await expect(page.locator('#el-output-help')).toContainText('Save switches output now');
  await page.locator('[name="track_repeats"]').fill('3');
  await expect(page.locator('[data-save]')).toHaveText('Save plan');
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
  await page.locator('[data-save]').click();
  const request=await page.evaluate(()=>window.requests[0]);
  expect(request.message).toMatchObject({action:'save',expected_revision:5,reset_progress:false,config:{player_id:'zeppelin'}});
  await page.evaluate(()=>window.ack({config:window.requests[0].message.config,revision:6}));
  await expect(page.locator('[data-output-name]')).toHaveText('Zeppelin · AirPlay');
  await expect(page.locator('[data-output-session]')).toBeHidden();
  await expect(page.locator('[data-volume-value]')).toHaveText('18%');
  await expect(page.locator('[data-play-state]')).toHaveText('Paused');
  await expect(page.locator('[data-play]')).toHaveText('Resume');
  expect(await page.evaluate(()=>({progress:window.payload.progress,remaining:window.payload.session.remaining_seconds}))).toEqual(before);
  expect(await page.evaluate(()=>window.payload.session.config)).toMatchObject({player_id:'zeppelin',track_repeats:2});
  expect(await page.evaluate(()=>window.payload.config.track_repeats)).toBe(3);
  expect(await page.evaluate(()=>window.requests.map(r=>r.message.action))).toEqual(['save']);
  await expect(page.locator('[data-notice]')).toContainText('Output switched');
  await page.locator('[data-play]').click();
  expect(await page.evaluate(()=>window.requests.at(-1).message.action)).toBe('play');
  expect(await page.evaluate(()=>window.requests.filter(r=>r.message.action==='volume'))).toEqual([]);
});

test('saving a new output while playing keeps playback state and position without extra client commands', async ({page}) => {
  await page.evaluate(()=>window.update({playback_state:'Playing',actions:['pause','skip_today'],session:{...window.payload.session,status:'playing'}}));
  const before=await page.evaluate(()=>({progress:window.payload.progress,remaining:window.payload.session.remaining_seconds}));
  await page.locator('[data-edit]').click();
  await page.locator('[name="player_id"]').selectOption('zeppelin');
  await page.locator('[data-save]').click();
  await expect(page.locator('[data-pause]')).toBeDisabled();
  await expect(page.locator('[data-volume]')).toBeDisabled();
  await expect(page.locator('[data-seek]')).toBeDisabled();
  await page.evaluate(()=>window.ack());
  await expect(page.locator('[data-editor]')).toBeHidden();
  await expect(page.locator('[data-play-state]')).toHaveText('Playing');
  await expect(page.locator('[data-pause]')).toBeEnabled();
  await expect(page.locator('[data-volume-value]')).toHaveText('18%');
  await expect(page.locator('[data-output-name]')).toHaveText('Zeppelin · AirPlay');
  expect(await page.evaluate(()=>({progress:window.payload.progress,remaining:window.payload.session.remaining_seconds}))).toEqual(before);
  expect(await page.evaluate(()=>window.payload.session.config.player_id)).toBe('zeppelin');
  expect(await page.evaluate(()=>window.requests.map(r=>r.message.action))).toEqual(['save']);
});

test('a failed output save leaves the editor open and never reports a completed switch', async ({page}) => {
  await page.evaluate(()=>window.update({playback_state:'Playing',actions:['pause','skip_today'],session:{...window.payload.session,status:'playing'}}));
  await page.locator('[data-edit]').click();
  await page.locator('[name="player_id"]').selectOption('zeppelin');
  await page.locator('[data-save]').click();
  await page.evaluate(()=>window.update({last_result:{request_id:window.requests.at(-1).message.request_id,ok:false,error:'The selected output device became unavailable. The plan was not changed.'}}));
  await expect(page.locator('[data-editor]')).toBeVisible();
  await expect(page.locator('[data-error]')).toContainText('The plan was not changed');
  await expect(page.locator('[data-notice]')).toBeHidden();
  await expect(page.locator('[name="player_id"]')).toHaveValue('zeppelin');
  await expect(page.locator('[data-volume-value]')).toHaveText('26%');
  expect(await page.evaluate(()=>window.payload.config.player_id)).toBe('chrome');
  expect(await page.evaluate(()=>window.requests.map(r=>r.message.action))).toEqual(['save']);
});

test('a saved plan with a failed playback switch shows partial-save error without false success', async ({page}) => {
  await page.evaluate(()=>window.update({playback_state:'Playing',actions:['pause','skip_today'],session:{...window.payload.session,status:'playing'}}));
  const before=await page.evaluate(()=>({progress:window.payload.progress,remaining:window.payload.session.remaining_seconds}));
  await page.locator('[data-edit]').click();
  await page.locator('[name="player_id"]').selectOption('zeppelin');
  await page.locator('[data-save]').click();
  await page.evaluate(()=>{
    const config=window.requests.at(-1).message.config;
    window.update({config,draft:structuredClone(config),revision:6,playback_state:'Paused',actions:['play','skip_today'],
      session:{...window.payload.session,status:'paused',config:{...window.payload.session.config,player_id:'zeppelin'}},
      player:{player_id:'zeppelin',available:true,volume_level:18,muted:false},
      last_result:{request_id:window.requests.at(-1).message.request_id,ok:false,error:'Plan saved, playback switch failed. Playback is paused; check the new device before resuming.'}});
  });
  await expect(page.locator('[data-editor]')).toBeVisible();
  await expect(page.locator('[data-error]')).toContainText('Plan saved, playback switch failed');
  await expect(page.locator('[data-notice]')).toBeHidden();
  await expect(page.locator('[data-conflict]')).toBeVisible();
  await expect(page.locator('[data-play-state]')).toHaveText('Paused');
  await expect(page.locator('[data-volume-value]')).toHaveText('18%');
  expect(await page.evaluate(()=>({progress:window.payload.progress,remaining:window.payload.session.remaining_seconds}))).toEqual(before);
  expect(await page.evaluate(()=>window.requests.map(r=>r.message.action))).toEqual(['save']);
});

test('ordinary saved edits retain their next-session message without claiming an output switch', async ({page}) => {
  await page.locator('[data-edit]').click();
  await page.locator('[name="track_repeats"]').fill('3');
  await page.locator('[data-save]').click();
  await page.evaluate(()=>window.ack());
  await expect(page.locator('[data-notice]')).toHaveText('Plan saved. Playback settings apply to the next new session.');
  await expect(page.locator('[data-output-name]')).toHaveText('Web (Chrome on Mac) · Sendspin');
  expect(await page.evaluate(()=>window.payload.session.config.track_repeats)).toBe(2);
  expect(await page.evaluate(()=>window.requests.map(r=>r.message.action))).toEqual(['save']);
});

test('a legacy session output mismatch can be switched by Save without inventing unsaved edits', async ({page}) => {
  await page.evaluate(()=>window.update({config:{...window.payload.config,player_id:'zeppelin'},
    playback_state:'Paused',actions:['play','skip_today']}));
  await expect(page.locator('[data-output-session]')).toContainText('Save this plan to switch its output');
  await page.locator('[data-edit]').click();
  await expect(page.locator('[name="player_id"]')).toHaveValue('zeppelin');
  await expect(page.locator('[data-dirty]')).toHaveText('Output switch pending');
  await expect(page.locator('[data-save]')).toBeEnabled();
  expect(await page.evaluate(()=>document.querySelector('english-listening-plan-card')._dirty())).toBe(false);
  await page.locator('[data-save]').click();
  await page.evaluate(()=>window.ack());
  await expect(page.locator('[data-editor]')).toBeHidden();
  await expect(page.locator('[data-output-session]')).toBeHidden();
  await expect(page.locator('[data-volume-value]')).toHaveText('18%');
  await expect(page.locator('[data-play-state]')).toHaveText('Paused');
  expect(await page.evaluate(()=>window.payload.session.config.player_id)).toBe('zeppelin');
  expect(await page.evaluate(()=>window.requests.map(r=>r.message.action))).toEqual(['save']);
});

test('cancelled device edits do not replace the saved output', async ({page}) => {
  await page.locator('[data-edit]').click();
  await page.locator('[name="player_id"]').selectOption('zeppelin');
  await page.locator('[data-cancel]').click();
  await expect(page.locator('[data-output-name]')).toContainText('Web (Chrome on Mac)');
  await page.locator('[data-edit]').click();
  await expect(page.locator('[name="player_id"]')).toHaveValue('chrome');
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
});

test('other offline outputs expand on demand while the plan selection stays visible', async ({page}) => {
  await page.evaluate(()=>window.update({player:{...window.payload.player,available:false}}));
  for (const entry of ['[data-change-device]', '[data-edit]']) {
    await page.locator(entry).click();
    const filter=page.getByLabel('Show offline devices');
    const select=page.locator('[name="player_id"]');
    await expect(select).toHaveValue('chrome');
    await expect(select.locator('[value="chrome"]')).toContainText('Offline');
    await expect(filter).not.toBeChecked();
    await expect(select.locator('[value="kitchen"]')).toHaveCount(0);
    await filter.check();
    await expect(select.locator('[value="kitchen"]')).toBeDisabled();
    await select.selectOption('zeppelin');
    await filter.uncheck();
    await expect(select).toHaveValue('zeppelin');
    await expect(select.locator('[value="chrome"]')).toBeDisabled();
    await expect(select.locator('[value="kitchen"]')).toHaveCount(0);
    await filter.check();
    await page.locator('[data-cancel]').click();
  }
});

test('an offline saved output remains selected and refresh failures keep the list and draft', async ({page}) => {
  await page.evaluate(()=>window.update({config:{...window.payload.config,player_id:'kitchen'}}));
  await expect(page.locator('[data-output-name]')).toHaveText('Kitchen speaker · Google Cast');
  await expect(page.locator('[data-output-availability]')).toHaveText('Offline');
  await page.locator('[data-edit]').click();
  await expect(page.locator('[name="player_id"]')).toHaveValue('kitchen');
  await expect(page.locator('[name="player_id"] option[value="kitchen"]')).toBeDisabled();
  await page.evaluate(()=>{window.autoAckPlayers=false;});
  await page.locator('[data-refresh-players]').click();
  await page.evaluate(()=>window.refreshResult({ok:false}));
  await expect(page.locator('[data-output-feedback]')).toContainText('Could not refresh devices');
  await expect(page.locator('[name="player_id"]')).toHaveValue('kitchen');
  await expect(page.locator('[name="player_id"] option[value="zeppelin"]')).toBeEnabled();
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
});

test('each plan keeps its own saved and unsaved output selection', async ({page}) => {
  await page.locator('[data-edit]').click();
  await page.locator('[name="player_id"]').selectOption('zeppelin');
  await page.evaluate(()=>{
    window.firstPlan=structuredClone(window.payload);
    const card=document.querySelector('english-listening-plan-card');
    card.setConfig({plan_id:'plan_2',state_entity:'sensor.el_fixture_plan_2_state',topic_prefix:'fixture/listening'});
    window.update({id:'plan_2',config:{...window.payload.config,name:'Second plan',player_id:'bedroom'},draft:null,session:null,player:{player_id:'bedroom',available:true,volume_level:18,muted:false}});
  });
  await expect(page.locator('[data-output-name]')).toHaveText('Bedroom speaker · Google Cast');
  await page.locator('[data-edit]').click();
  await expect(page.locator('[name="player_id"]')).toHaveValue('bedroom');
  await page.locator('[data-cancel]').click();
  await page.evaluate(()=>{
    const card=document.querySelector('english-listening-plan-card');
    card.setConfig({plan_id:'plan_1',state_entity:'sensor.el_fixture_plan_1_state',topic_prefix:'fixture/listening'});
    window.update(window.firstPlan);
  });
  await expect(page.locator('[data-output-name]')).toContainText('Web (Chrome on Mac)');
  await page.locator('[data-edit]').click();
  await expect(page.locator('[name="player_id"]')).toHaveValue('zeppelin');
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
});

test('a different actual output displays its own volume without copying the previous slider value', async ({page}) => {
  const volume=page.locator('[data-volume]');
  await volume.focus();
  await volume.evaluate(input=>{input.value='80';input.dispatchEvent(new Event('input',{bubbles:true}));});
  await expect(page.locator('[data-volume-value]')).toHaveText('80%');
  await page.evaluate(()=>window.update({session:null,config:{...window.payload.config,player_id:'zeppelin'},player:{player_id:'zeppelin',available:true,volume_level:18,muted:false}}));
  await expect(page.locator('[data-volume-value]')).toHaveText('18%');
  await expect(volume).toHaveValue('18');
  expect(await page.evaluate(()=>window.requests.filter(r=>r.message.action==='volume'))).toEqual([]);
});

test('live output availability updates the cached device without refreshing its list or draft', async ({page}) => {
  await expect(page.locator('[data-output-availability]')).toHaveText('Online');
  expect(await page.evaluate(()=>window.deviceRequests.length)).toBe(1);
  await page.evaluate(()=>window.update({player:{...window.payload.player,available:false}}));
  await expect(page.locator('[data-output-name]')).toHaveText('Web (Chrome on Mac) · Sendspin');
  await expect(page.locator('[data-output-availability]')).toHaveText('Offline');
  await page.locator('[data-edit]').click();
  await expect(page.locator('[name="player_id"]')).toHaveValue('chrome');
  await expect(page.locator('[name="player_id"] option[value="chrome"]')).toBeDisabled();
  await page.locator('[name="player_id"]').selectOption('zeppelin');
  await page.evaluate(()=>window.update({player:{...window.payload.player,available:true}}));
  await expect(page.locator('[name="player_id"] option[value="chrome"]')).toBeEnabled();
  await expect(page.locator('[name="player_id"]')).toHaveValue('zeppelin');
  expect(await page.evaluate(()=>window.deviceRequests.length)).toBe(1);
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
});

test('volume requests bind to the actual device and discard an old optimistic value on output change', async ({page}) => {
  await page.evaluate(()=>window.update({config:{...window.payload.config,player_id:'zeppelin'}}));
  const volume=page.locator('[data-volume]');
  await volume.evaluate(input=>{input.value='80';input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));});
  expect(await page.evaluate(()=>window.requests.at(-1).message)).toMatchObject({action:'volume',value:80,expected_player_id:'chrome'});
  await page.evaluate(()=>window.ack({player:{...window.payload.player,volume_level:80}}));
  await volume.focus();
  await volume.evaluate(input=>{input.value='90';input.dispatchEvent(new Event('input',{bubbles:true}));});
  await page.evaluate(()=>window.update({session:null,player:{player_id:'zeppelin',available:true,volume_level:18,muted:false}}));
  await expect(volume).toHaveValue('18');
  await volume.evaluate(input=>input.dispatchEvent(new Event('change',{bubbles:true})));
  const volumeRequests=await page.evaluate(()=>window.requests.filter(r=>r.message.action==='volume').map(r=>r.message));
  expect(volumeRequests).toHaveLength(2);
  expect(volumeRequests[1]).toMatchObject({action:'volume',value:18,expected_player_id:'zeppelin'});
});

test('volume cannot be sent without the actual device identity', async ({page}) => {
  await page.evaluate(()=>window.update({player:{available:true,volume_level:26,muted:false}}));
  const volume=page.locator('[data-volume]');
  await expect(volume).toBeDisabled();
  await volume.evaluate(input=>{input.value='80';input.dispatchEvent(new Event('change',{bubbles:true}));});
  await expect(page.locator('[data-error]')).toContainText('Refresh this page before changing volume');
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
});

test('weekly start times accept a single hour digit and save padded times even before blur', async ({page}) => {
  await page.locator('[data-edit]').click();
  const start = day => page.locator(`[data-day=${day}][data-kind=start]`);
  await start('mon').fill('7:30');
  await expect(start('mon')).toHaveValue('7:30');
  await start('tue').fill('7:60');
  await expect(start('mon')).toHaveValue('07:30');
  const save = page.locator('[data-save]');
  await save.click();
  await expect(page.locator('#el-field-error')).toContainText('Tuesday · Enter a start time');
  await expect(start('tue')).toHaveValue('7:60');
  await start('tue').fill('0:05');
  await expect(page.locator('#el-field-error')).toHaveCount(0);
  await expect(start('tue')).toBeFocused();
  await save.evaluate(button => button.click());
  const days = await page.evaluate(() => window.requests.at(-1).message.config.days);
  expect(days.mon.start).toBe('07:30');
  expect(days.tue.start).toBe('00:05');
  expect(days.wed.start).toBe('18:00');
});

test('save highlights all invalid settings and clears only the corrected ones', async ({page}) => {
  await page.evaluate(() => { window.hassLanguage='zh-Hans'; window.update(); });
  await page.locator('[data-edit]').click();
  const name=page.locator('[name=name]'), time=page.locator('[data-day=thu][data-kind=start]');
  const minutes=page.locator('[data-day=thu][data-kind=minutes]');
  const invalid=page.locator('[aria-invalid=true]');
  await name.fill(' ');
  await time.fill('25:00');
  await minutes.fill('121');
  await page.locator('[data-save]').click();
  await expect(invalid).toHaveCount(3);
  await expect(time).toBeFocused();
  await expect(time).toBeInViewport();
  await expect(name).toHaveAccessibleDescription(/请输入计划名称/);
  await expect(time).toHaveAccessibleDescription(/周四.*请输入 24 小时制/);
  await expect(minutes).toHaveAccessibleDescription(/1 到 120/);
  await time.fill('7:30');
  await expect(time).not.toHaveAttribute('aria-invalid');
  await expect(time).not.toHaveAttribute('aria-describedby');
  await expect(minutes).toHaveAccessibleDescription(/周四.*1 到 120/);
  await expect(invalid).toHaveCount(2);
  await name.fill('Afternoon stories');
  await expect(invalid).toHaveCount(1);
  await page.locator('[data-save]').click();
  await expect(minutes).toBeFocused();
  await minutes.fill('45');
  await expect(page.locator('.field-error')).toHaveCount(0);
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
  await page.locator('[data-save]').click();
  expect(await page.evaluate(()=>window.requests.at(-1).message.config.days.thu)).toMatchObject({start:'07:30',minutes:45});
});

test('save rejection appears in its section or by Save and polling does not scroll again', async ({page})=>{
  await page.locator('[data-edit]').click();
  await page.locator('[name=name]').fill('My draft');
  const warning=page.locator('#el-field-error');
  for (const [code,text,selector] of [
    ['plan.online_output','Choose an online device','[name=player_id]'],
    ['plan.empty_playlist','Add audio to your playlist','[name=playlist_uri]'],
    ['request.failed','Try saving again','.edit-footer'],
  ]) {
    await page.locator('[data-save]').click();
    await page.evaluate(({code,text})=>window.update({last_result:{
      request_id:window.requests.at(-1).message.request_id,ok:false,error_message:{code,fallback:text}
    }}),{code,text});
    await expect(warning).toHaveText(text);
    await expect(warning).toBeInViewport();
    await expect(page.locator(selector)).toHaveAttribute('aria-describedby',/el-field-error/);
    await page.evaluate(()=>{window.scrollTo(0,0); window.update();});
    expect(await page.evaluate(()=>window.scrollY)).toBe(0);
    await expect(page.locator('[name=name]')).toHaveValue('My draft');
  }
});

test('volume slider ignores a late 25 percent report after 30 percent was accepted',async({page})=>{
  const states=await page.evaluate(()=>{
    const input=document.querySelector('english-listening-plan-card').shadowRoot.querySelector('[data-volume]');
    const level=value=>({player:{...window.payload.player,volume_level:value}});
    window.update(level(25));
    input.value='30';
    for(const name of ['input','change'])input.dispatchEvent(new Event(name,{bubbles:true}));
    const read=()=>[input.value,input.getAttribute('aria-valuetext'),input.getRootNode().querySelector('[data-volume-value]').textContent];
    const observed=[read()];
    window.ack(level(30));observed.push(read());
    window.update(level(25));observed.push(read());
    window.update(level(30));observed.push(read());
    input.focus();window.update(level(42));observed.push(read());
    return observed;
  });
  expect(states).toEqual([30,30,30,30,42].map(n=>[String(n),n+'%',n+'%']));
});

test('position slider keeps the new bookmark through a delayed old report',async({page})=>{
  const states=await page.evaluate(()=>{
    const input=document.querySelector('english-listening-plan-card').shadowRoot.querySelector('[data-seek]');
    const position=value=>({progress:{...window.payload.progress,position:value}});
    window.update({playback_state:'Playing',...position(2)});
    input.value='7';
    for(const name of ['input','change'])input.dispatchEvent(new Event(name,{bubbles:true}));
    window.ack(position(7));
    const result=[input.value];
    window.update(position(2));result.push(input.value);
    window.update(position(8));result.push(input.value);
    window.update({...position(2),seek:{...window.payload.seek,track_token:'different'}});result.push(input.value);
    return result;
  });
  expect(states).toEqual(['7','7','8','2']);
});

test('slider guard expires and a failed command returns to the reported value',async({page})=>{
  await page.clock.install();
  await page.evaluate(()=>{
    const volume=document.querySelector('english-listening-plan-card').shadowRoot.querySelector('[data-volume]');
    volume.value='30';
    for(const event of ['input','change'])volume.dispatchEvent(new Event(event));
    window.ack();
  });
  const volume=page.locator('[data-volume]');
  expect(await volume.inputValue()).toBe('30');
  await page.clock.fastForward(3100);
  await expect(volume).toHaveValue('26');
  await page.evaluate(()=>{
    const volume=document.querySelector('english-listening-plan-card').shadowRoot.querySelector('[data-volume]');
    volume.value='35';
    for(const event of ['input','change'])volume.dispatchEvent(new Event(event));
    window.update({last_result:{request_id:window.requests.at(-1).message.request_id,ok:false,error:'Test rejection'}});
  });
  expect(await volume.inputValue()).toBe('26');
  await expect(page.locator('[data-error]')).toContainText('Test rejection');
});

test('slider guard follows a second adjustment and clears on output change',async({page})=>{
  const observed=await page.evaluate(()=>{
    const volume=document.querySelector('english-listening-plan-card').shadowRoot.querySelector('[data-volume]');
    const player=value=>({player:{...window.payload.player,volume_level:value}});
    for(const target of [30,35]){
      volume.value=String(target);
      for(const event of ['input','change'])volume.dispatchEvent(new Event(event));
      window.ack(player(target));
    }
    const results=[];
    for(const stale of [26,30]){
      window.update(player(stale));
      results.push(volume.value);
    }
    window.update({player:{...window.payload.player,player_id:'zeppelin',volume_level:26}});
    results.push(volume.value);
    return results;
  });
  expect(observed).toEqual(['35','35','26']);
});
