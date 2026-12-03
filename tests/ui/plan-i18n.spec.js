import {test,expect} from '@playwright/test';

test.beforeEach(async ({page})=>{
  page._runtimeErrors=[];
  page.on('pageerror',error=>page._runtimeErrors.push(error.message));
  await page.goto('/tests/ui/fixture.html');await page.waitForFunction(()=>window.ready);
});
test.afterEach(async ({page})=>expect(page._runtimeErrors).toEqual([]));
const language=(page,value)=>page.evaluate(value=>{window.hassLanguage=value;window.update();},value);

test('follows HA user language in place and has no separate locale setting',async ({page})=>{
  await language(page,'zh-Hans');
  await expect(page.getByRole('heading',{name:'播放与熏听进度'})).toBeVisible();
  await expect(page.locator('english-listening-plan-card')).toHaveAttribute('lang','zh-Hans');
  await expect(page.locator('[data-title]')).toHaveText('Story time');
  await expect(page.locator('[data-track]')).toHaveText('Story A');
  await expect(page.locator('[data-subtitle]')).toHaveText('Sample stories');
  await expect(page.locator('[data-output-name]')).toContainText('Web (Chrome on Mac)');
  await expect(page.locator('[data-learning-track]')).toHaveText('1 / 3');
  await expect(page.locator('[data-seek]')).toHaveAttribute('aria-label','当前音频进度');
  await expect(page.locator('[name=language],[data-language],select[aria-label=Language]')).toHaveCount(0);
  const baseline=await page.evaluate(()=>JSON.stringify(window.payload));
  await language(page,'en');
  await expect(page.getByRole('heading',{name:'Playback and progress'})).toBeVisible();
  expect(await page.evaluate(()=>JSON.stringify(window.payload))).toBe(baseline);
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
  for (const value of ['zh-CN','zh-TW','zh_Hans']) {await language(page,value);await expect(page.locator('[data-edit]')).toHaveText('编辑计划');}
  await language(page,'fr');await expect(page.locator('[data-edit]')).toHaveText('Edit plan');
});

test('Plan 3 shows remaining time only during playback and pause',async ({page})=>{
  await page.evaluate(()=>{
    const card=document.querySelector('english-listening-plan-card');
    card.setConfig({plan_id:'plan_3',state_entity:'sensor.el_fixture_plan_3_state',topic_prefix:'fixture/listening'});
    window.update({id:'plan_3',playback_state:'Ready',session:null});
  });
  for (const [locale,goal,remaining] of [
    ['en',"Today's listening goal",'0:21 remaining'],['zh-CN','今日熏听目标','剩余 0:21'],
  ]) {
    await language(page,locale);
    await expect(page.getByText(goal,{exact:true})).toBeVisible();
    const block=page.locator('[data-session-block]');
    await expect(block).toBeHidden();
    for (const [playback,status] of [['Playing','playing'],['Paused','paused'],['Session ended','ended']]) {
      await page.evaluate(([playback,status])=>window.update({
        playback_state:playback,
        session:{kind:'scheduled',status,allocated_seconds:30,remaining_seconds:status==='ended'?0:21,config:window.payload.config},
      }),[playback,status]);
      if (status==='ended') await expect(block).toBeHidden();
      else {
        await expect(block).toBeVisible();
        await expect(block.locator('[data-session-time]')).toHaveText(remaining);
      }
    }
  }
});

test('switching language preserves dirty form, select nodes, keyboard focus and confirmation',async ({page})=>{
  await page.locator('[data-edit]').click();
  await page.locator('[name=name]').fill('Unsaved family title');
  await page.locator('[name=track_repeats]').fill('4');
  await page.locator('[name=player_id]').selectOption('bedroom');
  await page.locator('[data-day=mon][data-kind=start]').fill('17:25');
  await page.locator('[name=name]').focus();
  await page.locator('english-listening-plan-card').evaluate(card=>{window.originalName=card.$('[name=name]');window.originalDevice=card.$('[name=player_id]');window.originalOption=card.$('[name=player_id]').selectedOptions[0];});
  await language(page,'zh-Hans');
  await expect(page.locator('[name=name]')).toHaveValue('Unsaved family title');
  await expect(page.locator('[name=name]')).toBeFocused();
  await expect(page.locator('[name=track_repeats]')).toHaveValue('4');
  await expect(page.locator('[name=player_id]')).toHaveValue('bedroom');
  await expect(page.locator('[data-day=mon][data-kind=start]')).toHaveValue('17:25');
  await expect(page.locator('[data-day=mon][data-kind=start]')).toHaveAttribute('aria-label','周一 开始时间（24 小时制 HH:mm）');
  expect(await page.locator('english-listening-plan-card').evaluate(card=>window.originalName===card.$('[name=name]')&&window.originalDevice===card.$('[name=player_id]')&&window.originalOption===card.$('[name=player_id]').selectedOptions[0])).toBe(true);
  await page.locator('[data-advanced] summary').click();await page.locator('[data-reset]').click();await page.locator('[data-save]').click();
  await expect(page.locator('[data-dialog]')).toBeVisible();
  await expect(page.locator('[data-dialog-title]')).toHaveText('保存并重置进度？');
  await expect(page.locator('[data-dialog-text]')).toContainText('此操作无法撤销');
  await page.locator('[data-dialog-cancel]').focus();
  await language(page,'en');
  await expect(page.locator('[data-dialog-title]')).toHaveText('Save and reset progress?');
  await expect(page.locator('[data-dialog-cancel]')).toBeFocused();
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
  await page.locator('[data-dialog-cancel]').click();
  await expect(page.locator('[name=name]')).toHaveValue('Unsaved family title');
});

test('translated state controls still send canonical actions and retain a pending request',async ({page})=>{
  await language(page,'zh-Hans');
  const states=[['Playing',['pause','skip_today'],['暂停','跳过今天']],['Paused',['play','skip_today'],['继续播放','跳过今天']],['Skipped today',['undo_skip'],['取消跳过']],['Session ended',['play'],['立即播放']],['Ready',['play'],['立即播放']],['Completed',[],[]]];
  for (const [state,codes,labels] of states) {
    await page.evaluate(({state,codes})=>window.update({playback_state:state,actions:codes}),{state,codes});
    await expect(page.locator('.playback-main>.actions button:visible')).toHaveText(labels);
  }
  await page.evaluate(()=>window.update({playback_state:'Playing',actions:['pause','skip_today']}));
  await page.locator('[data-pause]').click();
  const request=await page.evaluate(()=>window.requests.at(-1).message);
  expect(request.action).toBe('pause');
  await language(page,'en');
  await expect(page.locator('[data-pause]')).toBeDisabled();
  await expect(page.locator('[data-pause]')).toHaveAttribute('aria-busy','true');
  expect(await page.evaluate(()=>window.requests.at(-1).message.request_id)).toBe(request.request_id);
  await page.evaluate(()=>window.ack({playback_state:'Paused',actions:['play','skip_today']}));
  await expect(page.locator('[data-play]')).toHaveText('Resume');
  await language(page,'zh-Hans');await expect(page.locator('[data-play]')).toHaveText('继续播放');
});

test('in-flight save acknowledgement and translated errors survive locale changes',async ({page})=>{
  await page.locator('[data-edit]').click();await page.locator('[name=name]').fill('Saved across language');await page.locator('[data-save]').click();
  await language(page,'zh-Hans');await expect(page.locator('[data-save]')).toHaveText('正在保存…');
  await expect(page.locator('[name=name]')).toBeDisabled();
  await page.evaluate(()=>window.ack());await expect(page.locator('[data-editor]')).toBeHidden();
  await expect(page.locator('[data-title]')).toHaveText('Saved across language');
  await expect(page.locator('[data-notice]')).toContainText('计划已保存');
  const descriptor={code:'player_unavailable',params:{},fallback:'The player is unavailable.',translations:{'zh-Hans':'播放设备不可用。'}};
  await page.evaluate(descriptor=>window.update({error:'The player is unavailable.',error_message:descriptor,message:descriptor}),descriptor);
  await expect(page.locator('[data-error]')).toHaveText('播放设备不可用。');
  await expect(page.locator('[data-operation]')).toHaveText('播放设备不可用。');
  await language(page,'en');await expect(page.locator('[data-error]')).toHaveText('The player is unavailable.');
  await page.evaluate(()=>window.update({error:'External detail <script>test</script>',error_message:{code:'external',params:{},fallback:'External detail <script>test</script>',translations:{}}}));
  await language(page,'zh-Hans');await expect(page.locator('[data-error]')).toHaveText('External detail <script>test</script>');
});

test('locale changes preserve a seek preview and timezone/24-hour schedule',async ({page})=>{
  await page.evaluate(()=>{window.hassTimezone='Asia/Singapore';const card=document.querySelector('english-listening-plan-card');const config={...card._config};delete config.timezone;card.setConfig(config);window.update({config:{...window.payload.config,enabled:true},next_run:'2026-11-11T10:00:00+00:00',playback_state:'Paused',actions:['play','skip_today']});});
  const seek=page.locator('[data-seek]');
  await seek.evaluate(el=>{el.value='8';el.dispatchEvent(new Event('input',{bubbles:true}));});
  await seek.focus();await language(page,'zh-Hans');
  await expect(seek).toHaveValue('8');await expect(seek).toBeFocused();
  await expect(page.locator('[data-next]')).toContainText('18:00');
  await expect(page.locator('[data-week-note]')).toHaveText('24 小时制');
  expect(await page.evaluate(()=>window.requests.length)).toBe(0);
});

test('localized Library entry opens with HA locale and rejects unregistered bridge sources',async ({page})=>{
  await page.evaluate(()=>{
    window.openCalls=[];window.localeMessages=[];
    window.fakeLibrary={closed:false,postMessage:(message,origin)=>window.localeMessages.push({message,origin})};
    window.open=(url,name)=>{window.openCalls.push({url,name});return window.fakeLibrary;};
    const card=document.createElement('english-listening-library-card');
    card.setConfig({content_url:'https://library.example.test/'});card.hass={language:'zh-Hans'};document.querySelector('main').replaceChildren(card);
    window.libraryCard=card;
  });
  await expect(page.getByRole('heading',{name:'音频库'})).toBeVisible();
  await page.getByRole('button',{name:'浏览播放列表 / 添加音频'}).click();
  expect(await page.evaluate(()=>new URL(window.openCalls[0].url).searchParams.get('language'))).toBe('zh-Hans');
  await page.evaluate(()=>{window.localeMessages=[];window.libraryCard.hass={language:'en'};});
  expect(await page.evaluate(()=>window.localeMessages)).toEqual([{message:{type:'english-listening:locale',language:'en'},origin:'https://library.example.test'}]);
  await expect(page.getByRole('heading',{name:'Library'})).toBeVisible();
  await page.evaluate(()=>{
    window.localeMessages=[];
    window.dispatchEvent(new MessageEvent('message',{source:window,origin:'https://library.example.test',data:{type:'english-listening:locale-request'}}));
  });
  expect(await page.evaluate(()=>window.localeMessages)).toEqual([]);
});

test('real Library window receives locale changes across origins without reloading its draft',async ({page,context})=>{
  const haOrigin=new URL(page.url()).origin;
  const libraryUrl=new URL('/listening/static/import.html',page.url());libraryUrl.hostname='localhost';
  await context.route('**/api/context',route=>route.fulfill({json:{ha_url:haOrigin,public_url:libraryUrl.origin}}));
  await context.route('**/api/plans',route=>route.fulfill({json:[{id:'plan_1',config:{name:'Story time'}}]}));
  await context.route('**/api/playlists',route=>route.fulfill({json:[]}));
  await page.evaluate(content_url=>{
    const card=document.createElement('english-listening-library-card');card.setConfig({content_url});card.hass={language:'zh-Hans'};document.querySelector('main').replaceChildren(card);window.libraryCard=card;
  },libraryUrl.href);
  const popupPromise=page.waitForEvent('popup');
  await page.getByRole('button',{name:'浏览播放列表 / 添加音频'}).click();
  const library=await popupPromise;
  library.on('pageerror',error=>page._runtimeErrors.push(error.message));
  await expect(library.locator('#target-plan')).toHaveValue('plan_1');
  await expect(library).toHaveTitle('熏听音频库');
  await library.locator('#upload-title').fill('Cross-origin draft');
  await library.locator('#audio-files').setInputFiles({name:'kept.mp3',mimeType:'audio/mpeg',buffer:Buffer.from('sample')});
  await page.evaluate(()=>window.libraryCard.hass={language:'en'});
  await expect(library).toHaveTitle('Listening library');
  await expect(library.locator('#upload-title')).toHaveValue('Cross-origin draft');
  expect(await library.locator('#audio-files').evaluate(el=>el.files[0].name)).toBe('kept.mp3');
  await page.evaluate(()=>window.libraryCard.hass={language:'zh-CN'});
  await expect(library).toHaveTitle('熏听音频库');
});

test('Chinese overview and edit controls fit a narrow screen',async ({page},testInfo)=>{
  await page.setViewportSize({width:320,height:1000});await language(page,'zh-Hans');
  for (const editing of [false,true]) {
    if (editing) await page.locator('[data-edit]').click();
    const overflow=await page.locator('english-listening-plan-card').evaluate(card=>{
      const width=document.documentElement.clientWidth;
      return [...card.shadowRoot.querySelectorAll('button,input,select,h1,h2,dt,dd,.heading-actions')].filter(el=>el.getClientRects().length).filter(el=>{const r=el.getBoundingClientRect();return r.right>width+1||r.left<0;}).map(el=>el.outerHTML);
    });
    expect(overflow).toEqual([]);
    await page.screenshot({path:testInfo.outputPath(editing?'zh-edit.png':'zh-overview.png'),fullPage:true});
  }
});

test('Plan 3 saves voice language independently of the display language', async ({page})=>{
  await page.evaluate(()=>{
    const card = document.querySelector('english-listening-plan-card');
    card.setConfig({plan_id:'plan_3',state_entity:'sensor.el_fixture_plan_3_state',topic_prefix:'fixture/listening'});
    window.update({id:'plan_3'});
  });
  await language(page,'zh-Hans');
  await page.locator('[data-edit]').click();
  await expect(page.getByRole('switch',{name:'语音提示'})).toBeChecked();
  const voice = page.locator('[name=announcement_language]');
  await expect(voice).toHaveValue('page');
  const toggleBox=await page.getByRole('switch',{name:'语音提示'}).boundingBox();
  const languageBox=await voice.boundingBox();
  const nameBox=await page.locator('[name=name]').boundingBox();
  expect(Math.abs(toggleBox.x-nameBox.x)).toBeLessThan(2);
  expect(languageBox.x+languageBox.width).toBeLessThanOrEqual(nameBox.x+nameBox.width+1);
  expect(toggleBox.x+toggleBox.width).toBeLessThanOrEqual(languageBox.x);
  expect(Math.abs(toggleBox.y+toggleBox.height/2-languageBox.y-languageBox.height/2)).toBeLessThan(3);
  await expect(voice.locator('option:checked')).toHaveText('跟随页面语言');
  await page.locator('[data-save]').click();
  expect(await page.evaluate(()=>window.requests.at(-1).message.config)).toMatchObject({
    announcements:true, announcement_language:'page', page_language:'zh'
  });
  await page.evaluate(()=>window.ack());
  await language(page,'en');
  await page.locator('[data-edit]').click();
  await voice.selectOption('en');
  await page.getByRole('switch',{name:'Voice announcements'}).uncheck();
  await expect(voice).toBeDisabled();
  await expect(voice).toBeHidden();
  await page.locator('[data-save]').click();
  expect(await page.evaluate(()=>window.requests.at(-1).message.config)).toMatchObject({
    announcements:false, announcement_language:'en'
  });
});
