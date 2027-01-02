import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

// Every request is fulfilled locally. These tests never contact MA, HA or a
// household output device, including when run alongside the existing UI suite.
const asset=path=>readFileSync(new URL('../../'+path,import.meta.url),'utf8');
const days=Object.fromEntries(['mon','tue','wed','thu','fri','sat','sun'].map(day=>[day,{enabled:true,start:'18:00',minutes:30}]));
function plan(id){
  const config={name:id==='plan_1'?'Family stories':id==='plan_2'?'Reading time':'Music time',enabled:false,
    playlist_uri:'library://playlist/stories',player_id:'test-web',track_repeats:2,group_rounds:2,
    resume:'position',manual_time_mode:'separate',days:structuredClone(days)};
  return {id,config,draft:structuredClone(config),revision:1,dirty:false,status:'Playback paused; progress kept.',error:'',
    can_select_track:true,playback_state:'Paused',actions:['play','skip_today'],
    progress:{track_name:'Story A',track_count:3,track_index:0,repeat_index:0,round_index:0,position:6,track_duration:30,completed:false},
    daily:{target_seconds:1800,played_seconds:0,remaining_seconds:1800},
    player:{player_id:'test-web',available:true,volume_level:26,muted:false},
    seek:{available:true,track_token:id+'-occurrence',duration_seconds:30},
    session:{kind:'manual',shared:false,allocated_seconds:1800,remaining_seconds:1794,status:'paused',config:structuredClone(config)},
    next_run:null};
}

async function fixture(page,{authenticated=true,configured=true,webReceiver=false,planManagement=false}={}){
  const model={authenticated,configured,requests:[],plans:['plan_1','plan_2','plan_3'].map(plan),playerRequests:0,polls:0,receiverChecks:0,receiverLaunches:[],receiverManaged:[],receiverReady:null,receiverPageLoads:0};
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.context().route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname;
    const reply=(json,status=200)=>route.fulfill({status,json});
    if(path==='/health')return reply({status:'ok',version:model.version ?? '2.2.0'});
    if(path==='/auth/status')return reply({configured:model.configured,authenticated:model.authenticated,setup_available:true,...(model.authenticated?{username:'family'}:{})});
    if(['/auth/setup','/auth/login','/auth/logout'].includes(path)){
      model.requests.push({path,method:request.method(),headers:request.headers(),body:request.postDataJSON()});
      model.authenticated=path!=='/auth/logout';if(path==='/auth/setup')model.configured=true;
      return reply({authenticated:model.authenticated,username:'family'},path==='/auth/setup'?201:200);
    }
    if(path.startsWith('/api/')){
      if(!model.authenticated)return reply({error:'Authentication required',login_url:'/'},401);
      if(path==='/api/upgrade'){
        if(request.method()==='POST'){
          model.upgrade.job={id:'fixture-job',version:request.postDataJSON().version,phase:'queued'};
        }
        return reply(model.upgrade || {available:false,job:null});
      }
      if(path==='/api/releases/latest')return reply(model.release || {status:'current',latest:'2.2.0'});
      if(path==='/api/library/cover')return route.fulfill({status:204});
      if(path==='/api/context')return reply({auth_mode:'local',control_url:'/',library_url:'/library',timezone:'Asia/Singapore',web_receiver_enabled:webReceiver,...(planManagement?{plan_defaults:plan("plan_3").config}:{})});
      if(path==='/api/fixture-receiver-enable'){model.receiverReady={...verifiedReceiver};return reply({ready:true});}
      if(path==='/api/receivers/current'){
        model.receiverChecks++;
        return reply({browser_ref:url.searchParams.get('browser_ref'),receiver:model.receiverReady,managed_players:model.receiverManaged});
      }
      if(path==='/api/receivers/launch'){
        const body=request.postDataJSON(),flow='fixture-flow-'+model.receiverLaunches.length;
        model.receiverLaunches.push({flow,...body,headers:request.headers()});
        if(model.holdLaunch){const hold=model.holdLaunch;model.holdLaunch=null;await hold();}
        return reply({flow,expires_in:model.receiverExpires ?? 120});
      }
      if(path.startsWith('/api/receivers/launch/')){
        const association=model.receiverLaunches.find(item=>item.flow===decodeURIComponent(path.split('/').at(-1)));
        return reply({...association,status:model.receiverReady?.ready?'ready':'pending',receiver:model.receiverReady});
      }
      if(path==='/api/playlists')return reply([{uri:'library://playlist/stories',name:'Everyday English',created_by_listening:false},{uri:'library://playlist/new',name:'New stories',created_by_listening:true},{uri:'library://playlist/other',name:'Other tracks',created_by_listening:false}]);
      if(path==='/api/playlist-tracks')return reply([{name:'Story A',duration:30},{name:'Story B',duration:30}]);
      if(path==='/api/plans'){
        model.polls++;const snapshot=structuredClone(model.plans);
        if(model.holdPlans){const hold=model.holdPlans;model.holdPlans=null;await hold();}
        return reply(snapshot);
      }
      if(path==='/api/player')return reply(model.plans.find(item=>item.id===url.searchParams.get('plan_id'))?.player || model.plans[0].player);
      if(path==='/api/players'){model.playerRequests++;return reply({players:[...(model.extraPlayers || []),{player_id:'test-web',name:'Test web receiver',protocol:'Sendspin',available:true,enabled:true}]});}
      if(path==='/api/diagnostics/export'){
        model.requests.push({path,method:request.method(),headers:request.headers(),body:request.postDataJSON()});
        if(model.diagnosticsFail)return reply({error:'Fixture export failed'},503);
        return route.fulfill({status:200,contentType:'application/zip',body:Buffer.from('UEsFBgAAAAAAAAAAAAAAAAAAAAAAAA==','base64')});
      }
      if(path==='/api/plans/plan_3/tracks'){
        const third=model.plans[2];
        return reply({track_token:'pinned-order',current:third.progress.track_index,tracks:[
          {name:'Story A',duration:30},{name:'Story B',duration:48},
          ...Array.from({length:10},(_,i)=>({name:'Chapter '+(i+3),duration:100+i}))]});
      }
      const match=/^\/api\/plans\/(plan_[123])\/(save|command|draft|schedule)$/.exec(path);
      if(match){
        const body=request.postDataJSON(),state=model.plans.find(item=>item.id===match[1]);
        model.requests.push({path,method:request.method(),headers:request.headers(),body});
        if(match[2]==='schedule'){
          if(body.expected_revision!==state.revision)return reply({error:'Conflict'},400);
          state.config.enabled=state.draft.enabled=body.enabled;
          state.resume_on=body.resume_on;
          state.revision++;
          return reply(structuredClone(state));
        }
        if(match[2]==='save'){
          if('player_id' in body){
            state.config.player_id=body.player_id;state.draft.player_id=body.player_id;
            state.session.config.player_id=body.player_id;
            state.player={...state.player,player_id:body.player_id,available:true};
            state.revision++;return reply(structuredClone(state));
          }
          state.config=structuredClone(body.config);state.draft=structuredClone(body.config);state.revision++;state.dirty=false;
        }else if(match[2]==='draft'){
          state.draft[body.path]=body.value;state.dirty=true;
        }else if(body.action==='volume'){
          state.player.volume_level=body.value;return reply(state.player);
        }else if(body.action==='seek')state.progress.position=body.position_seconds;
        else if(body.action==='select_track'){
          Object.assign(state.progress,{track_name:'Chapter '+(body.track_index+1),track_index:body.track_index,
            track_duration:100+body.track_index-2,repeat_index:0,position:0});
          state.seek.track_token='new-occurrence';
          state.seek.duration_seconds=state.progress.track_duration;
        }
        else if(body.action==='skip_track'){
          Object.assign(state.progress,{track_name:'Story B',track_index:1,repeat_index:0,position:0});
          state.seek.track_token='next-occurrence';
          state.actions=state.actions.filter(action=>action!=='skip_track');
        }
        else if(body.action==='play' && !state.player.available){
          const fallback='The selected output device is unavailable. Check the device before resuming.';
          return reply({error:fallback,error_message:{code:'player.selected_unavailable',fallback}},400);
        }else if(body.action==='play'){state.playback_state='Playing';state.actions=['pause','skip_today'];state.session.status='playing';}
        else if(body.action==='pause'){state.playback_state='Paused';state.actions=['play','skip_today'];state.session.status='paused';}
        else if(body.action==='skip_today'){state.playback_state='Skipped today';state.actions=['undo_skip'];}
        else if(body.action==='undo_skip'){state.playback_state='Ready';state.actions=['play'];}
        return reply(structuredClone(state));
      }
      return reply({error:'Unknown fixture API'},404);
    }
    if(path==='/receiver'){model.receiverPageLoads++;return route.fulfill({contentType:'text/html',body:`<!doctype html><title>Fixture receiver</title><p id="fixture-state">Audio not enabled</p><button id="fixture-enable">Enable audio</button><button id="fixture-back">Back to listening controls</button><script>window.receiverNonce=Math.random();document.querySelector('#fixture-enable').onclick=async()=>{await fetch('/api/fixture-receiver-enable');document.querySelector('#fixture-state').textContent='Ready to receive';document.querySelector('#fixture-enable').hidden=true;parent.postMessage({type:'english-listening:receiver-changed'},location.origin);};document.querySelector('#fixture-back').onclick=()=>parent.postMessage({type:'english-listening:receiver-return'},location.origin);</script>`});}
    if (/^\/static\/plan-covers\/(?:[1-9]|[12]\d|3[0-2])\.jpg$/.test(path))
      return route.fulfill({contentType:'image/jpeg',body:readFileSync(new URL('../../listening'+path,import.meta.url))});
    if(/^\/static\/icons\/(apple-touch-icon|icon-192)\.png$/.test(path))
      return route.fulfill({contentType:'image/png',body:readFileSync(new URL('../../listening'+path,import.meta.url))});
    const files={'/static/home-screen.js':'listening/static/home-screen.js','/static/home-screen.css':'listening/static/home-screen.css',
      '/':'listening/static/control.html','/library':'listening/static/import.html',
      '/static/receiver-controls.js':'listening/static/receiver-controls.js','/static/receiver-identity.js':'listening/static/receiver-identity.js',
      '/static/listening-history.js':'listening/static/listening-history.js',
      '/static/theme.js':'listening/static/theme.js','/static/cuckoocue.css':'listening/static/cuckoocue.css',
      '/static/plan-covers.js':'listening/static/plan-covers.js',
      '/static/plan-directory.js':'listening/static/plan-directory.js',
      '/static/standalone.js':'listening/static/standalone.js','/static/locale.js':'listening/static/locale.js','/static/plan-card.js':'home-assistant/www/english-listening-plan-card.js'};
    if (/^\/static\/icons\/cuckoo-(terra|leaf|marigold)\.svg$/.test(path))
      return route.fulfill({contentType:'image/svg+xml',body:asset('listening'+path)});
    if(files[path])return route.fulfill({contentType:path.endsWith('.js')?'application/javascript':path.endsWith('.css')?'text/css':'text/html',body:asset(files[path])});
    return route.fulfill({status:404,body:'Fixture path not found'});
  });
  return {model,errors};
}

test('successful seeks refresh content progress without waiting for polling', async ({page}) => {
  const {model} = await fixture(page);
  await page.route('**/api/plans/plan_1/estimate', route => {
    const done = model.plans[0].progress.position;
    return route.fulfill({json:{total:30, done, remaining:30-done, days:0, date:'2026-11-23'}});
  });
  await page.goto('/');
  const card = page.locator('english-listening-plan-card');
  await expect(card.locator('[data-estimate-done]')).toHaveText('6s · 20%');
  for (const target of [15, 3]) {
    await card.locator('[data-seek]').evaluate((input, value) => {
      input.value = value;
      input.dispatchEvent(new Event('input', {bubbles:true}));
      input.dispatchEvent(new Event('change', {bubbles:true}));
    }, String(target));
    await expect(card.locator('[data-estimate-done]')).toHaveText(
      target === 15 ? '15s · 50%' : '3s · 10%', {timeout:3000});
    await expect(card.locator('[data-estimate-left]')).toHaveText((30-target)+'s');
  }
});

test('weekly estimate previews plan edits and ignores late results for an old draft', async ({page}) => {
  const {model} = await fixture(page);
  let release;
  let delayed;
  await page.route('**/api/plans/plan_1/estimate', async route => {
    const draft = route.request().postDataJSON();
    if (draft.track_repeats === 3) {
      delayed = true;
      await new Promise(resolve => { release = resolve; });
    }
    const total = draft.track_repeats * draft.group_rounds * 60;
    await route.fulfill({json:{total, done:30, remaining:total-30, days:2, date:'2026-11-25'}});
  });
  await page.goto('/');
  const card = page.locator('english-listening-plan-card');
  await expect(card.locator('[data-estimate-total]')).toHaveText('4m 0s');
  await card.locator('[data-edit]').click();
  await card.locator('[name=track_repeats]').fill('3');
  await expect.poll(() => delayed).toBe(true);
  await card.locator('[name=track_repeats]').fill('4');
  await expect(card.locator('[data-estimate-total]')).toHaveText('8m 0s');
  release();
  await card.locator('[data-cancel]').click();
  await expect(card.locator('[data-estimate-total]')).toHaveText('4m 0s');
  expect(model.requests.filter(r => r.path?.endsWith('/save'))).toHaveLength(0);
});

test('plan playlist filter preserves external selections and resets on edit', async ({page}) => {
  const {errors} = await fixture(page);
  await page.goto('/');
  const card = page.locator('english-listening-plan-card');
  const list = card.getByLabel('Playlist', {exact:true});
  const all = card.getByLabel('Show all playlists');
  await card.locator('[data-edit]').click();
  await expect(all).not.toBeChecked();
  await expect(list.locator('option')).toHaveText(['Choose a playlist','New stories','Everyday English']);
  await expect(list).toHaveValue('library://playlist/stories');
  await all.check();
  await expect(list.locator('optgroup')).toHaveCount(2);
  await expect(card.locator('[data-save]')).toBeDisabled();
  await list.selectOption('library://playlist/other');
  await all.uncheck();
  await expect(list).toHaveValue('library://playlist/other');
  await expect(list.locator('option')).toHaveText(['Choose a playlist','New stories','Other tracks']);
  await card.locator('[data-cancel]').click();
  await card.locator('[data-edit]').click();
  await expect(all).not.toBeChecked();
  await expect(list).toHaveValue('library://playlist/stories');
  expect(errors).toEqual([]);
});

test('standalone setup and logout keep credentials in the request body and return to local sign-in',async({page})=>{
  const {model,errors}=await fixture(page,{authenticated:false,configured:false});
  await page.goto('/');
  await expect(page.locator('#auth-title')).toHaveText('Set up CuckooCue');
  await expect(page.locator('#home-theme')).toBeVisible();
  await expect(page.getByRole('navigation')).toHaveCount(0);
  await expect(page.locator('#auth-form input:visible')).toHaveCount(3);
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('#auth-submit')).toHaveText('创建账号');
  await page.locator('#language-select').selectOption('auto');
  expect(model.polls).toBe(0);expect(model.playerRequests).toBe(0);
  await page.locator('#auth-username').fill('family');
  await page.locator('#auth-password').fill('a household passphrase');
  await page.locator('#auth-confirm').fill('a household passphrase');

  await page.locator('#auth-submit').click();
  await expect(page.locator('#workspace')).toBeVisible();
  const request=model.requests.find(item=>item.path==='/auth/setup');
  expect(request.body).toEqual({username:'family',password:'a household passphrase'});
  expect(request.headers['x-requested-with']).toBe('EnglishListening');
  expect(request.headers['x-bootstrap-token']).toBeUndefined();
  expect(await page.evaluate(()=>Object.keys(localStorage))).toEqual([]);
  await page.locator('#logout').click();
  await expect(page.locator('#auth-title')).toHaveText('Welcome back');
  await expect(page.locator('#auth-form input:visible')).toHaveCount(2);
  expect(model.requests.at(-1).path).toBe('/auth/logout');
  await page.locator('#auth-username').fill('family');
  await page.locator('#auth-password').fill('a household passphrase');
  await page.locator('#auth-submit').click();
  await expect(page.locator('#workspace')).toBeVisible();
  expect(model.requests.at(-1).path).toBe('/auth/login');expect(errors).toEqual([]);
});

test('a slow speaker lookup cannot block Plan 3 progress or pile up requests',async({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const third=model.plans[2];
  third.playback_state='Playing';third.session.status='playing';
  let release,requests=0;
  const gate=new Promise(resolve=>{release=resolve;});
  await page.route('**/api/player?plan_id=plan_3',async route=>{
    requests++;
    await gate;
    await route.fulfill({json:third.player});
  });
  try{
    await page.goto('/#plan_3');
    await expect.poll(()=>requests).toBe(1);
    const position=page.locator('[data-position]');
    await expect(position).toContainText('0:06 / 0:30');
    third.progress.position=7;
    await expect(position).toContainText('0:07 / 0:30');
    third.progress.position=8;
    await expect(position).toContainText('0:08 / 0:30');
    expect(requests).toBe(1);
  }finally{release();}
  await expect.poll(()=>requests).toBeGreaterThan(1);
  expect(errors).toEqual([]);
});

test('skip track during playback keeps fractional time and never marks today skipped',async({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const third=model.plans[2];
  third.playback_state='Playing';
  third.actions=['pause','skip_track','skip_today'];
  Object.assign(third.session,{status:'playing',shared:true,remaining_seconds:1795.2});
  Object.assign(third.daily,{played_seconds:4.8,remaining_seconds:1795.2});
  await page.goto('/#plan_3');
  const daily=page.locator('[data-daily-time]');
  await expect(daily).toHaveText('0:04 of 30:00 · 29:56 remaining');
  await page.getByRole('button',{name:'Skip track',exact:true}).click();
  await expect(page.locator('[data-track]')).toHaveText('Story B');
  await expect(page.locator('[data-play-state]')).toHaveText('Playing');
  await expect(daily).toHaveText('0:04 of 30:00 · 29:56 remaining');
  await expect(page.locator('[data-skip]')).toHaveText('Skip today');
  expect(errors).toEqual([]);
});

test('choose a track in the current round without resuming or changing the budget',async({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  model.plans[2].progress.track_count=12;
  await page.goto('/#plan_3');
  const picker=page.locator('[data-choose-track]'), list=page.locator('[data-track-dialog]');
  await expect(picker).toHaveText('Tracks');
  await picker.click();
  await expect(list).toBeVisible();
  await expect(list.getByRole('heading')).toHaveText('Choose track');
  await expect(list.locator('[aria-current]')).toContainText('Story A');
  await expect(list.locator('[aria-current]')).toBeDisabled();
  await expect(list.locator('[data-track-index]')).toHaveCount(12);
  await page.keyboard.press('Escape');
  await expect(list).toBeHidden();
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(picker).toHaveText('选集');
  const remaining=await page.locator('[data-session-time]').textContent();
  await picker.click();
  await expect(list.getByRole('heading')).toHaveText('选集');
  await list.getByRole('searchbox').fill('not found');
  await expect(list.getByRole('status')).toContainText('没有找到');
  await list.getByRole('searchbox').fill('12');
  await expect(list.locator('[data-track-index]:visible')).toHaveCount(1);
  expect(await list.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await list.locator('[data-track-index="11"]').click();
  await expect(list).toBeHidden();
  await expect(page.locator('[data-track]')).toHaveText('Chapter 12');
  await expect(page.locator('[data-position]')).toContainText('0:00 / 1:49');
  await expect(page.locator('[data-play]')).toHaveText('继续播放');
  await expect(page.locator('[data-session-time]')).toHaveText(remaining);
  expect(model.requests.filter(r=>r.body?.action).map(r=>r.body)).toEqual([
    expect.objectContaining({action:'select_track',track_token:'pinned-order',track_index:11})]);
  expect(errors).toEqual([]);
});

test('choosing a different track while playing updates the estimate and keeps playing',async({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const current=model.plans[2];
  current.playback_state='Playing';current.actions=['pause','skip_today'];current.session.status='playing';
  await page.route('**/api/plans/plan_3/estimate', route=>{
    const done=current.progress.track_index===0?6:156;
    return route.fulfill({json:{total:300,done,remaining:300-done,days:0,date:'2026-11-23'}});
  });
  await page.goto('/#plan_3');
  await expect(page.locator('[data-estimate-done]')).toContainText('2%');
  await page.locator('[data-choose-track]').click();
  await page.locator('[data-track-index="2"]').click();
  await expect(page.locator('[data-track]')).toHaveText('Chapter 3');
  await expect(page.locator('[data-estimate-done]')).toContainText('52%');
  await expect(page.locator('[data-pause]')).toBeEnabled();
  expect(errors).toEqual([]);
});

test('open track list cannot jump after playback changes on another device',async({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const current=model.plans[2];
  current.playback_state='Playing';current.actions=['pause','skip_today'];current.session.status='playing';
  await page.goto('/#plan_3');
  await page.locator('[data-choose-track]').click();
  await expect(page.locator('[data-list-hint]')).toContainText('beginning');
  await expect(page.locator('[data-track-index="1"]')).toBeVisible();
  current.seek.track_token='changed-elsewhere';
  await expect(page.locator('[data-track-dialog]')).toBeHidden();
  await expect(page.locator('[data-error]')).toContainText('Reopen the track list');
  expect(model.requests.filter(r=>r.body?.action==='select_track')).toEqual([]);
  expect(errors).toEqual([]);
});

test('skip track uses the visible occurrence and keeps paused time on desktop and mobile',async({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const third=model.plans[2];
  third.actions.splice(1,0,'skip_track');
  await page.goto('/#plan_3');
  const next=page.locator('[data-skip-track]');
  await expect(next).toHaveText('Skip track');
  await expect(next).toBeVisible();
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(next).toHaveText('跳过本集');
  await expect(page.locator('[data-skip]')).toHaveText('跳过今天');
  const remaining=await page.locator('[data-session-time]').textContent();
  await next.click();
  await expect(page.locator('[data-track]')).toHaveText('Story B');
  await expect(next).toBeHidden();
  await expect(page.locator('[data-position]')).toContainText('0:00 / 0:30');
  await expect(page.locator('[data-play]')).toHaveText('继续播放');
  await expect(page.locator('[data-session-time]')).toHaveText(remaining);
  expect(model.requests.filter(item=>item.body?.action).map(item=>item.body)).toEqual([
    expect.objectContaining({action:'skip_track',track_token:'plan_3-occurrence'})]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});

test('progress polling preserves a plan draft, slider preview and manual device refresh semantics',async({page})=>{
  const {model,errors}=await fixture(page);
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await expect(card.locator('[data-title]')).toHaveText('Family stories');
  await expect.poll(()=>model.playerRequests).toBe(1);
  await card.locator('[data-edit]').click();
  await card.locator('[name=name]').fill('An unsaved family title');
  await card.locator('[name=name]').focus();
  const before=model.polls;
  await expect.poll(()=>model.polls).toBeGreaterThan(before);
  await expect(card.locator('[name=name]')).toHaveValue('An unsaved family title');
  await expect(card.locator('[name=name]')).toBeFocused();
  expect(model.playerRequests).toBe(1);
  await page.getByRole('tab',{name:'Reading time',exact:true}).click();
  await page.getByRole('tab',{name:'Family stories',exact:true}).click();
  await card.locator('[data-edit]').click();
  await expect(card.locator('[name=name]')).toHaveValue('An unsaved family title');
  await card.locator('[data-refresh-players]').click();
  await expect.poll(()=>model.playerRequests).toBe(2);
  await card.locator('[data-cancel]').click();
  const seek=card.locator('[data-seek]');
  await seek.evaluate(element=>{element.value='15';element.dispatchEvent(new Event('input',{bubbles:true}));});
  const during=model.polls;
  await expect.poll(()=>model.polls).toBeGreaterThan(during);
  await expect(seek).toHaveValue('15');
  await seek.evaluate(element=>element.dispatchEvent(new Event('change',{bubbles:true})));
  await expect.poll(()=>model.requests.some(item=>item.body?.action==='seek')).toBe(true);
  expect(model.requests.find(item=>item.body?.action==='seek').body).toMatchObject({position_seconds:15,track_token:'plan_1-occurrence'});
  await card.locator('[data-play]').click();
  await expect(card.locator('[data-play-state]')).toHaveText('Playing');
  await card.locator('[data-pause]').click();
  await expect(card.locator('[data-play-state]')).toHaveText('Paused');
  expect(errors).toEqual([]);
});

test('saving and live volume use the HTTP plan API and consume matching acknowledgements',async({page})=>{
  const {model,errors}=await fixture(page);
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await expect(card.locator('[data-title]')).toHaveText('Family stories');
  await card.locator('[data-edit]').click();
  expect(await card.evaluate(el=>Boolean(el._hass || el._topic || el._entity))).toBe(false);
  await card.locator('[name=name]').fill('Bedtime stories');
  await card.locator('[data-save]').click();
  await expect(card.locator('[data-title]')).toHaveText('Bedtime stories');
  await expect(card.locator('[data-editor]')).toBeHidden();
  const saved=model.requests.find(item=>item.path.endsWith('/save'));
  expect(saved.body.expected_revision).toBe(1);expect(saved.body.config.name).toBe('Bedtime stories');
  expect(saved.headers['x-requested-with']).toBe('EnglishListening');
  expect(saved.headers['x-request-id']).toBeTruthy();
  await card.locator('[data-volume]').evaluate(element=>{element.value='18';element.dispatchEvent(new Event('input',{bubbles:true}));element.dispatchEvent(new Event('change',{bubbles:true}));});
  await expect.poll(()=>model.requests.some(item=>item.body?.action==='volume')).toBe(true);
  expect(model.requests.find(item=>item.body?.action==='volume').body).toMatchObject({value:18,expected_player_id:'test-web'});
  await expect(card.locator('[data-volume-value]')).toHaveText('18%');
  expect(errors).toEqual([]);
});

test('diagnostics download stays authenticated, translated and preserves the active draft',async({page})=>{
  const {model,errors}=await fixture(page);
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();
  await card.locator('[name=name]').fill('Unsaved listening name');
  const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#export-diagnostics').click()]);
  expect(download.suggestedFilename()).toBe('english-listening-diagnostics.zip');
  await expect(page.locator('#diagnostics-status')).toHaveText('Diagnostics ready.');
  await expect(card.locator('[name=name]')).toHaveValue('Unsaved listening name');
  await expect(card.locator('[data-editor]')).toBeVisible();
  const request=model.requests.find(item=>item.path==='/api/diagnostics/export');
  expect(request.method).toBe('POST');expect(request.headers['x-requested-with']).toBe('EnglishListening');
  expect(request.headers['x-request-id']).toBeTruthy();expect(request.body).toEqual({});
  expect(model.requests).toHaveLength(1);
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('#export-diagnostics')).toHaveText('导出诊断');
  await expect(page.locator('#diagnostics-status')).toHaveText('诊断文件已生成。');
  expect(errors).toEqual([]);
});

test('diagnostics failure leaves playback and editing available for retry',async({page})=>{
  const {model,errors}=await fixture(page);model.diagnosticsFail=true;
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();await card.locator('[name=name]').fill('Draft stays');
  await page.locator('#export-diagnostics').click();
  await expect(page.locator('#diagnostics-status')).toHaveText('Could not export diagnostics. Please try again.');
  await expect(page.locator('#export-diagnostics')).toBeEnabled();
  await expect(card.locator('[name=name]')).toHaveValue('Draft stays');
  expect(model.requests.every(item=>item.path==='/api/diagnostics/export')).toBe(true);
  expect(errors).toEqual([]);
});

test('schedule enable and disable remain local drafts until the plan is saved',async({page})=>{
  const {model,errors}=await fixture(page);
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await expect(card.locator('[data-schedule-banner]')).toHaveAttribute('data-state','off');
  await card.locator('[data-edit]').click();
  const toggle=card.locator('[data-schedule-toggle]');
  const enabled=card.locator('[name=enabled]');
  await expect(toggle).toBeEnabled();await expect(enabled).not.toBeChecked();
  await toggle.click();
  await expect(card.locator('[data-dirty]')).toHaveText('Unsaved changes');
  await expect(card.locator('[data-schedule-banner]')).toHaveAttribute('data-state','pending-on');
  expect(model.plans[0].config.enabled).toBe(false);expect(model.requests).toEqual([]);
  const before=model.polls;await expect.poll(()=>model.polls).toBeGreaterThan(before);
  await expect(toggle).toBeEnabled();await expect(enabled).toBeChecked();
  await card.locator('[data-save]').click();
  await expect(card.locator('[data-editor]')).toBeHidden();
  await expect(card.locator('[data-schedule-banner]')).toHaveAttribute('data-state','on');
  expect(model.requests.filter(item=>item.path.endsWith('/save')).map(item=>item.body.config.enabled)).toEqual([true]);
  await card.locator('[data-edit]').click();await toggle.click();
  await expect(card.locator('[data-schedule-banner]')).toHaveAttribute('data-state','pending-off');
  expect(model.plans[0].config.enabled).toBe(true);
  await card.locator('[data-save]').click();
  await expect(card.locator('[data-schedule-banner]')).toHaveAttribute('data-state','off');
  expect(model.requests.filter(item=>item.path.endsWith('/save')).map(item=>item.body.config.enabled)).toEqual([true,false]);
  expect(errors).toEqual([]);
});

test('a delayed progress response cannot overwrite a newer confirmed save',async({page})=>{
  const {model,errors}=await fixture(page);
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await expect(card.locator('[data-title]')).toHaveText('Family stories');
  await expect.poll(()=>model.playerRequests).toBe(1);
  let release,entered=false;
  const held=new Promise(resolve=>release=resolve);
  model.holdPlans=async()=>{entered=true;await held;};
  await expect.poll(()=>entered).toBe(true);
  await card.locator('[data-edit]').click();
  await card.locator('[name=name]').fill('Saved after a delayed poll');
  await card.locator('[data-save]').click();
  await expect(card.locator('[data-title]')).toHaveText('Saved after a delayed poll');
  release();
  const before=model.polls;await expect.poll(()=>model.polls).toBeGreaterThan(before);
  await expect(card.locator('[data-title]')).toHaveText('Saved after a delayed poll');
  expect(errors).toEqual([]);
});

test('a failed playback request clears busy state and shows a neutral service error',async({page})=>{
  const {errors}=await fixture(page);
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await expect(card.locator('[data-play-state]')).toHaveText('Paused');
  await page.route('**/api/plans/plan_1/command',route=>route.abort('failed'));
  await card.locator('[data-play]').click();
  await expect(card.locator('[data-error]')).toHaveText('Could not connect to the listening service. Check the connection and try again.');
  await expect(card.locator('[data-play]')).toBeEnabled();
  await expect(card.locator('[data-play-state]')).toHaveText('Paused');
  await expect(card.locator('[data-error]')).not.toContainText('Home Assistant');
  expect(errors).toEqual([]);
});

test('local Library selects a playlist draft and returns to the corresponding plan without HA',async({page})=>{
  const {model,errors}=await fixture(page);
  await page.goto('/library');
  await expect(page.locator('#ha-link')).toHaveText('Back to listening');
  await expect(page.locator('#signed-in-label')).toHaveText('Signed in to your household account');
  await page.locator('#tab-existing').click();
  await page.getByRole('button',{name:'New stories',exact:true}).click();
  await page.locator('#target-plan').selectOption('plan_2');
  await page.locator('#assign-button').click();
  await expect(page.locator('#assign-message')).toHaveText('Playlist selected. Review the plan and save your changes.');
  await expect(page.locator('#review-link')).toHaveText('Review and save plan');
  await expect(page.locator('#review-link')).toHaveAttribute('href',/\/(?:\?language=en)?#plan_2$/);
  expect(model.requests.at(-1).body).toEqual({path:'playlist_uri',value:'library://playlist/new'});
  expect(model.plans[1].config.playlist_uri).toBe('library://playlist/stories');
  await page.locator('#review-link').click();
  const card=page.locator('english-listening-plan-card');
  await expect(card.locator('[data-title]')).toHaveText('Reading time');
  await card.locator('[data-edit]').click();
  await expect(card.locator('[name=playlist_uri]')).toHaveValue('library://playlist/new');
  expect(errors).toEqual([]);
});

test('local Library expiry redirects to local sign-in even before context loads',async({page})=>{
  const {errors}=await fixture(page,{authenticated:false});
  await page.goto('/library');
  await expect(page.locator('#auth-view')).toBeVisible();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.locator('#auth-title')).toHaveText('Welcome back');
  expect(errors).toEqual([]);
});

test.describe('Chinese browser locale',()=>{
  test.use({locale:'zh-CN'});
  test('local UI and Library follow the browser while user content names stay unchanged',async({page})=>{
    const {errors}=await fixture(page);
    await page.goto('/');
    await expect(page.locator('html')).toHaveAttribute('lang','zh-Hans');
    const card=page.locator('english-listening-plan-card');
    await expect(card.locator('[data-title]')).toHaveText('Family stories');
    await expect(card.locator('[data-edit]')).toHaveText('编辑计划');
    await page.goto('/library?language=en');
    await expect(page.locator('html')).toHaveAttribute('lang','zh-Hans');
    await expect(page.locator('#ha-link')).toHaveText('返回熏听');
    await expect(page.locator('#signed-in-label')).toHaveText('已登录家庭账号');
    await expect(page.locator('#target-plan')).toContainText('Family stories');
    await expect(page.locator('body')).not.toContainText('Home Assistant');
    expect(errors).toEqual([]);
  });
});

test('manual language switching preserves first-run fields and persists only the locale',async({page})=>{
  const {model,errors}=await fixture(page,{authenticated:false,configured:false});
  await page.goto('/');
  await page.locator('#auth-username').fill('Family owner');
  await page.locator('#auth-password').fill('keep this private password');
  await page.locator('#auth-confirm').fill('keep this private password');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('#auth-title')).toHaveText('设置布谷铃');
  await expect(page.locator('#auth-submit')).toHaveText('创建账号');
  await expect(page.locator('#auth-username')).toHaveValue('Family owner');
  await expect(page.locator('#auth-password')).toHaveValue('keep this private password');
  expect(await page.evaluate(()=>Object.fromEntries(Object.entries(localStorage)))).toEqual({'english-listening.locale':'zh-Hans'});
  expect(model.requests).toEqual([]);
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('lang','zh-Hans');
  await expect(page.locator('#language-select')).toHaveValue('zh-Hans');
  await page.locator('#language-select').selectOption('auto');
  await expect(page.locator('html')).toHaveAttribute('lang','en');
  expect(await page.evaluate(()=>localStorage.getItem('english-listening.locale'))).toBeNull();
  expect(errors).toEqual([]);
});

test('live switching keeps plan drafts without sending settings or playback',async({page})=>{
  const {model,errors}=await fixture(page);
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();
  await card.locator('[name=name]').fill('My English title');
  await card.locator('[name=track_repeats]').fill('3');
  await card.locator('[data-schedule-toggle]').click();
  const requests=model.requests.length;
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(card.locator('[name=name]')).toHaveValue('My English title');
  await expect(card.locator('[name=track_repeats]')).toHaveValue('3');
  await expect(card.locator('[data-save]')).toHaveText('保存计划');
  await expect(card.locator('[data-schedule-toggle]')).toBeEnabled();
  await expect(card.locator('[name=enabled]')).toBeChecked();
  expect(model.requests.length).toBe(requests);
  await expect(page.locator('[data-plan=plan_1]')).toHaveText('Family stories');
  await page.locator('#language-select').selectOption('en');
  await expect(card.locator('[data-save]')).toHaveText('Save plan');
  await expect(card.locator('[name=name]')).toHaveValue('My English title');
  await expect(card.locator('[data-schedule-toggle]')).toBeEnabled();
  await expect(card.locator('[name=enabled]')).toBeChecked();
  expect(model.requests.length).toBe(requests);expect(errors).toEqual([]);
});

test('language preference synchronizes between tabs without losing active draft focus',async({page,context})=>{
  const {model,errors}=await fixture(page);
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();
  await card.locator('[name=name]').fill('Still typing');
  await card.locator('[name=name]').focus();
  const other=await context.newPage();await fixture(other);await other.goto('/');
  await other.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('html')).toHaveAttribute('lang','zh-Hans');
  await expect(card.locator('[name=name]')).toHaveValue('Still typing');
  await expect(card.locator('[name=name]')).toBeFocused();
  expect(model.requests).toEqual([]);expect(errors).toEqual([]);
});

test('automatic follows browser changes while an explicit choice stays fixed',async({page})=>{
  const {errors}=await fixture(page,{authenticated:false});await page.goto('/');
  await page.evaluate(()=>{Object.defineProperty(navigator,'language',{configurable:true,value:'zh-CN'});window.dispatchEvent(new Event('languagechange'));});
  await expect(page.locator('html')).toHaveAttribute('lang','zh-Hans');
  await page.locator('#language-select').selectOption('en');
  await page.evaluate(()=>window.dispatchEvent(new Event('languagechange')));
  await expect(page.locator('html')).toHaveAttribute('lang','en');
  await page.locator('#language-select').selectOption('auto');
  await expect(page.locator('html')).toHaveAttribute('lang','zh-Hans');expect(errors).toEqual([]);
});

test('language choice still works when browser storage is blocked',async({page})=>{
  await page.addInitScript(()=>{Storage.prototype.getItem=function(){throw new DOMException('Blocked','SecurityError');};Storage.prototype.setItem=function(){throw new DOMException('Blocked','SecurityError');};Storage.prototype.removeItem=function(){throw new DOMException('Blocked','SecurityError');};});
  const {errors}=await fixture(page,{authenticated:false});await page.goto('/');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('#auth-title')).toHaveText('欢迎回来');
  await expect(page.locator('#language-select')).toHaveValue('zh-Hans');expect(errors).toEqual([]);
});

test('changing language while a playback acknowledgement is pending does not duplicate the command',async({page})=>{
  const {errors}=await fixture(page);await page.goto('/');
  let release;const held=new Promise(resolve=>{release=resolve;});let sent=0;
  await page.route('**/api/plans/plan_1/command',async route=>{
    sent++;await held;
    await route.fulfill({status:400,json:{error:'The selected output device is unavailable. Check the device before resuming.',error_message:{fallback:'The selected output device is unavailable. Check the device before resuming.',translations:{'zh-Hans':'所选播放设备暂不可用，请检查设备后再继续。'}}}});
  });
  const card=page.locator('english-listening-plan-card');
  await card.locator('[data-play]').click();await expect.poll(()=>sent).toBe(1);
  await page.locator('#language-select').selectOption('zh-Hans');release();
  await expect(card.locator('[data-error]')).toHaveText('所选播放设备暂不可用，请检查设备后再继续。');
  await expect(card.locator('[data-play]')).toBeEnabled();
  expect(sent).toBe(1);expect(errors).toEqual([]);
});

test('unknown technical diagnostics remain exact when switching either way',async({page})=>{
  const {errors}=await fixture(page);await page.goto('/');
  const diagnostic='SendspinTransportError X9: peer closed.';
  await page.route('**/api/plans/plan_1/command',route=>route.fulfill({status:400,json:{error:diagnostic,error_message:{fallback:diagnostic,translations:{}}}}));
  const card=page.locator('english-listening-plan-card');await card.locator('[data-play]').click();
  await expect(card.locator('[data-error]')).toHaveText(diagnostic);
  await page.locator('#language-select').selectOption('zh-Hans');await expect(card.locator('[data-error]')).toHaveText(diagnostic);
  await page.locator('#language-select').selectOption('en');await expect(card.locator('[data-error]')).toHaveText(diagnostic);
  expect(errors).toEqual([]);
});

test('password accepts exactly eight characters and rejects seven before submitting',async({page})=>{
  const {model,errors}=await fixture(page,{authenticated:false,configured:false});await page.goto('/');
  await expect(page.locator('#auth-password')).toHaveAttribute('minlength','8');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('#password-help')).toHaveText('请至少使用 8 个字符。');
  await page.locator('#auth-username').fill('family');
  await page.locator('#auth-password').fill('1234567');await page.locator('#auth-confirm').fill('1234567');
  await page.locator('#auth-submit').click();
  expect(await page.locator('#auth-password').evaluate(input=>input.validity.tooShort)).toBe(true);
  expect(model.requests).toEqual([]);
  await page.locator('#auth-password').fill('12345678');await page.locator('#auth-confirm').fill('12345678');
  await page.locator('#auth-submit').click();await expect(page.locator('#workspace')).toBeVisible();
  expect(model.requests.filter(item=>item.path==='/auth/setup')).toHaveLength(1);
  expect(model.requests.find(item=>item.path==='/auth/setup').body.password).toBe('12345678');
  await page.locator('#logout').click();await expect(page.locator('#auth-password')).toHaveAttribute('minlength','8');
  await page.locator('#auth-username').fill('family');await page.locator('#auth-password').fill('12345678');
  await page.locator('#auth-submit').click();await expect(page.locator('#workspace')).toBeVisible();expect(errors).toEqual([]);
});


async function hideReceiverPanel(page){const panel=page.locator('[data-local-receiver-panel]');if(await panel.isVisible())await page.locator('[data-close-receiver-panel]').click();}

const verifiedReceiver={player_id:'verified-local-output',name:'This device · Browser',ready:true,connected:true,generation:1};

for(const alreadySaved of [false,true]){
test('exact local receiver Enable → Back → reopen workflow retains audio and allows Save '+(alreadySaved?'without unrelated edits to an already-saved output':'for a new output'),async({page,context})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});
  model.plans[0].session=null;
  if(alreadySaved){
    model.plans[0].config.player_id=verifiedReceiver.player_id;
    model.plans[0].draft.player_id=verifiedReceiver.player_id;
    model.plans[0].player.player_id=verifiedReceiver.player_id;
  }
  await page.goto('/');const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();
  await card.locator('[name=player_id]').selectOption('__local_receiver__');
  const receiver=page.frameLocator('[data-local-receiver-frame]');
  await receiver.locator('#fixture-enable').click();
  const nonce=await receiver.locator('body').evaluate(()=>window.receiverNonce);
  await receiver.locator('#fixture-back').click();
  await expect(page.locator('[data-local-receiver-panel]')).not.toBeVisible();
  await expect(card.locator('[data-save]')).toBeEnabled();
  if(alreadySaved){
    expect(await card.evaluate(el=>el._dirty())).toBe(false);
    expect(await card.evaluate(el=>el._outputNeedsSwitch())).toBe(false);
  }
  await card.locator('[data-open-receiver-edit]').click();
  await expect(receiver.locator('#fixture-state')).toHaveText('Ready to receive');
  expect(await receiver.locator('body').evaluate(()=>window.receiverNonce)).toBe(nonce);
  expect(model.receiverPageLoads).toBe(1);expect(context.pages()).toHaveLength(1);
  await receiver.locator('#fixture-back').click();
  await expect(card.locator('[data-save]')).toBeEnabled();
  await card.locator('[data-save]').click();
  await expect(card.locator('[data-editor]')).toBeHidden();
  expect(model.requests.filter(item=>item.path.endsWith('/save'))).toHaveLength(1);
  expect(model.requests[0].body.config.player_id).toBe(verifiedReceiver.player_id);
  expect(model.requests[0].body.config.name).toBe('Family stories');
  expect(model.requests.some(item=>item.body?.action==='play')).toBe(false);expect(errors).toEqual([]);
});
}

test('fresh receiver readiness enables Save despite an older offline playback snapshot',async({page})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});
  model.plans[0].config.player_id=verifiedReceiver.player_id;
  model.plans[0].draft.player_id=verifiedReceiver.player_id;
  model.plans[0].player={...model.plans[0].player,player_id:verifiedReceiver.player_id,available:false};
  await page.goto('/');const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();await card.locator('[name=name]').fill('Keep this draft');
  await card.locator('[name=player_id]').selectOption('__local_receiver__');await hideReceiverPanel(page);
  await expect(card.locator('[data-receiver-edit-status]')).toContainText('Enable audio');
  await expect(card.locator('[data-save]')).toBeDisabled();
  model.receiverReady={...verifiedReceiver};
  await expect(card.locator('[data-receiver-edit-status]')).toHaveText('Connected · not saved');
  await expect(card.locator('[data-save]')).toBeEnabled();
  await card.locator('[data-save]').click();
  await expect.poll(()=>model.requests.some(item=>item.path.endsWith('/save'))).toBe(true);
  expect(model.requests.find(item=>item.path.endsWith('/save')).body.config).toMatchObject({player_id:verifiedReceiver.player_id,name:'Keep this draft'});
  expect(model.requests.some(item=>item.body?.action==='play')).toBe(false);expect(errors).toEqual([]);
});

test('enabling audio after launch expiry recovers Save without reopening the receiver or losing the draft',async({page})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});model.receiverExpires=1;
  await page.goto('/');const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();await card.locator('[name=name]').fill('Still editing');
  await card.locator('[name=player_id]').selectOption('__local_receiver__');await hideReceiverPanel(page);
  await expect(card.locator('[data-receiver-edit-status]')).toContainText('Connection timed out');
  await expect(card.locator('[data-save]')).toBeDisabled();
  await expect.poll(()=>model.receiverPageLoads).toBe(1);
  model.receiverReady={...verifiedReceiver};
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await expect(card.locator('[data-receiver-edit-status]')).toHaveText('Connected · not saved');
  await expect(card.locator('[data-save]')).toBeEnabled();
  await expect(card.locator('[name=name]')).toHaveValue('Still editing');
  expect(model.receiverLaunches).toHaveLength(2);expect(model.receiverPageLoads).toBe(1);
  expect(model.requests).toEqual([]);expect(errors).toEqual([]);
});

test('local receiver verifies only the output draft, keeps unrelated edits/language and binds only on Save',async({page})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});
  model.plans[0].config.enabled=true;
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await expect(card.locator('[data-schedule-title]')).toHaveText('Scheduled playback is enabled');
  await card.locator('[data-edit]').click();
  await card.locator('[name=player_id]').selectOption('__local_receiver__');await hideReceiverPanel(page);
  await expect(card.locator('[data-open-receiver-edit]')).toBeVisible();
  await expect(card.locator('[data-save]')).toBeDisabled();
  await card.locator('[name=name]').fill('Unsaved family name');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(card.locator('[data-open-receiver-edit]')).toContainText('打开本机接收端');
  expect(model.requests).toEqual([]);
  await expect.poll(()=>model.receiverLaunches.length).toBe(1);
  model.receiverReady={...verifiedReceiver};
  await expect(card.locator('[data-receiver-edit-status]')).toHaveText('已连接 · 尚未保存');
  await expect(card.locator('[name=name]')).toHaveValue('Unsaved family name');
  await expect(card.locator('[data-save]')).toBeEnabled();
  expect(model.plans[0].config.player_id).toBe('test-web');
  expect(model.requests).toEqual([]);
  await card.locator('[data-save]').click();
  await expect.poll(()=>model.requests.some(item=>item.path.endsWith('/save'))).toBe(true);
  const saved=model.requests.find(item=>item.path.endsWith('/save'));
  expect(saved.body.config.player_id).toBe('verified-local-output');
  expect(saved.body.config.name).toBe('Unsaved family name');
  expect(saved.body.config.enabled).toBe(true);
  expect(JSON.stringify(model.requests)).not.toContain('__local_receiver__');
  await expect(card.locator('[data-schedule-title]')).toHaveText('熏听已启用');
  await expect(card.locator('[data-editor]')).toBeHidden();
  expect(model.receiverLaunches[0].headers['x-requested-with']).toBe('EnglishListening');
  expect(model.receiverLaunches[0].browser_ref).toMatch(/^[a-f0-9]{32}$/);
  expect(model.requests.some(item=>item.body?.action==='play')).toBe(false);
  expect(errors).toEqual([]);
});

test('late receiver completion cannot overwrite another output or a cancelled or switched plan',async({page})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});
  await page.goto('/');const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();
  let release;model.holdLaunch=()=>new Promise(resolve=>release=resolve);
  await card.locator('[name=player_id]').selectOption('__local_receiver__');await hideReceiverPanel(page);
  await expect.poll(()=>Boolean(release)).toBe(true);
  await card.locator('[name=player_id]').selectOption('test-web');
  model.receiverReady={...verifiedReceiver};release();
  await page.waitForTimeout(1200);
  await expect(card.locator('[name=player_id]')).toHaveValue('test-web');
  await expect(card.locator('[data-receiver-edit]')).toBeHidden();
  await expect(card.locator('[data-save]')).toBeDisabled();
  model.receiverReady=null;release=null;model.holdLaunch=()=>new Promise(resolve=>release=resolve);
  await card.locator('[name=player_id]').selectOption('__local_receiver__');await hideReceiverPanel(page);
  await expect.poll(()=>Boolean(release)).toBe(true);
  await card.locator('[data-cancel]').click();model.receiverReady={...verifiedReceiver};release();
  await page.waitForTimeout(1100);
  await card.locator('[data-edit]').click();
  await expect(card.locator('[name=player_id]')).toHaveValue('test-web');
  await expect(card.locator('[data-save]')).toBeDisabled();
  model.receiverReady=null;release=null;model.holdLaunch=()=>new Promise(resolve=>release=resolve);
  await card.locator('[name=player_id]').selectOption('__local_receiver__');await hideReceiverPanel(page);
  await expect.poll(()=>Boolean(release)).toBe(true);
  await page.getByRole('tab',{name:'Reading time',exact:true}).click();
  model.receiverReady={...verifiedReceiver};release();await page.waitForTimeout(1100);
  await card.locator('[data-edit]').click();
  await expect(card.locator('[name=player_id]')).toHaveValue('test-web');
  expect(model.requests).toEqual([]);expect(errors).toEqual([]);
});

test('local receiver works when the browser blocks all popup windows',async({page,context})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});
  await page.addInitScript(()=>{window.open=()=>{throw new Error('Popup windows must not be used');};});
  await page.goto('/');const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();
  await card.locator('[name=player_id]').selectOption('__local_receiver__');
  const receiver=page.frameLocator('[data-local-receiver-frame]');
  await receiver.locator('#fixture-enable').click();
  await receiver.locator('#fixture-back').click();
  await expect(page.locator('[data-local-receiver-panel]')).not.toBeVisible();
  await expect(card.locator('[data-save]')).toBeEnabled();
  expect(context.pages()).toHaveLength(1);expect(model.requests).toEqual([]);expect(errors).toEqual([]);
});

test('only this browser offline receiver has the overview launch shortcut; foreign receivers stay explicit',async({page})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});
  const local={...verifiedReceiver,ready:false,connected:false,this_browser:true};
  const remote={player_id:'study-pc',name:'Study PC',ready:false,connected:false,this_browser:false};
  model.receiverManaged=[local,remote];
  model.plans[0].config.player_id=local.player_id;model.plans[1].config.player_id=remote.player_id;
  await page.goto('/');const card=page.locator('english-listening-plan-card');
  await expect(card.locator('[data-open-receiver-read]')).toBeVisible();
  await expect(card.locator('[data-receiver-read-status]')).toHaveText('Open the receiver to reconnect this device.');
  await page.getByRole('tab',{name:'Reading time',exact:true}).click();
  await expect(card.locator('[data-open-receiver-read]')).toBeHidden();
  await expect(card.locator('[data-receiver-read-status]')).toHaveText('Open the receiver on Study PC.');
  await card.locator('[data-edit]').click();
  await expect(card.locator('[data-open-receiver-edit]')).toBeHidden();
  expect(model.receiverLaunches).toEqual([]);expect(model.requests).toEqual([]);expect(errors).toEqual([]);
});

test('receiver identity and readiness survive manual refresh without timed catalog checks or popup reload',async({page})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});
  await page.goto('/');const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();
  await card.locator('[name=player_id]').selectOption('__local_receiver__');await hideReceiverPanel(page);
  model.receiverReady={...verifiedReceiver};
  await expect(card.locator('[data-receiver-edit-status]')).toHaveText('Connected · not saved');
  await expect.poll(()=>model.receiverPageLoads).toBe(1);
  const reference=model.receiverLaunches[0].browser_ref;
  await card.locator('[data-open-receiver-edit]').click();await hideReceiverPanel(page);
  await expect.poll(()=>model.receiverLaunches.length).toBe(2);
  await expect(card.locator('[data-receiver-edit-status]')).toHaveText('Connected · not saved');
  expect(model.receiverPageLoads).toBe(1);
  expect(model.receiverLaunches[1].browser_ref).toBe(reference);
  const current=model.receiverChecks,players=model.playerRequests;
  await page.waitForTimeout(2200);
  expect(model.receiverChecks).toBe(current);expect(model.playerRequests).toBe(players);
  await card.locator('[data-refresh-players]').click();
  await expect.poll(()=>model.receiverChecks).toBeGreaterThan(current);
  await expect(card.locator('[name=player_id]')).toHaveValue('__local_receiver__');
  expect(model.requests).toEqual([]);expect(errors).toEqual([]);
});

test('post-login receiver return is fixed and allowlisted',async({page})=>{
  const {model,errors}=await fixture(page);
  await page.goto('/?return_to=receiver');await page.waitForURL('**/receiver');
  expect(model.receiverPageLoads).toBe(1);expect(model.requests).toEqual([]);
  await page.goto('/?return_to=https%3A%2F%2Fexample.invalid%2F');
  await expect(page.locator('#workspace')).toBeVisible();
  expect(new URL(page.url()).pathname).toBe('/');expect(errors).toEqual([]);
});

test('home, Library and playlist detail support two Back and two Forward steps', async ({page, context}) => {
  const {errors} = await fixture(page);
  const playlist = {uri:'library://playlist/stories', name:'Family stories', source:'builtin',
    editable:true, used_by:[], tracks:[]};
  await page.route(url => url.pathname === '/library', route =>
    route.fulfill({contentType:'text/html', body:asset('listening/static/library.html')}));
  await page.route('**/static/library.js', route =>
    route.fulfill({contentType:'application/javascript', body:asset('listening/static/library.js')}));
  await page.route('**/api/library/playlists', route => route.fulfill({json:[playlist]}));
  await page.route('**/api/library/playlist?*', route => route.fulfill({json:playlist}));

  await page.goto('/');
  const homeURL = page.url();
  const link = page.locator('#library-link');
  const tile = page.getByRole('button', {name:/Family stories/});
  const heading = page.getByRole('heading', {name:playlist.name, exact:true});
  await link.click();
  await expect(tile).toBeVisible();
  const listURL = page.url();
  await tile.click();
  await expect(heading).toBeVisible();
  const detailURL = page.url();
  expect(new URL(detailURL).searchParams.get('playlist')).toBe(playlist.uri);

  await page.goBack();
  await expect(page).toHaveURL(listURL);
  await expect(tile).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(homeURL);
  await expect(link).toBeVisible();
  await page.goForward();
  await expect(page).toHaveURL(listURL);
  await expect(tile).toBeVisible();
  await page.goForward();
  await expect(page).toHaveURL(detailURL);
  await expect(heading).toBeVisible();
  expect(context.pages()).toHaveLength(1);
  expect(errors).toEqual([]);
});

test('offline manual playback waits for an explicit retry after the speaker reconnects',async({page})=>{
  const {model,errors}=await fixture(page);
  const player=model.plans[0].player;
  player.available=false;
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  const warning=card.locator('[data-play-warning]'), play=card.locator('[data-play]');
  await expect(warning).toContainText('Offline');
  await play.click();
  await expect(warning).toContainText('Playback did not start');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(play).toHaveText('重试播放');
  player.available=true;
  await expect(warning).toContainText('已上线');
  expect(model.requests.filter(r=>r.body.action==='play')).toHaveLength(1);
  await expect(card.locator('[data-play-state]')).toHaveText('已暂停');
  await play.click();
  await expect(card.locator('[data-play-state]')).toHaveText('正在播放');
  await expect(warning).toBeHidden();
  expect(model.requests.filter(r=>r.body.action==='play')).toHaveLength(2);
  expect(errors).toEqual([]);
});

test('opening an offline local receiver offers retry without sending play',async({page})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});
  const plan=model.plans[0];
  model.receiverManaged=[{...verifiedReceiver,ready:false,this_browser:true}];
  plan.config.player_id=verifiedReceiver.player_id;
  plan.player={...plan.player,player_id:verifiedReceiver.player_id,available:false};
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await card.locator('[data-play]').click();
  await card.locator('[data-play-receiver]').click();
  await page.frameLocator('[data-local-receiver-frame]').locator('#fixture-enable').click();
  plan.player.available=true;
  await page.locator('[data-close-receiver-panel]').click();
  await expect(card.locator('[data-play-warning]')).toContainText('Ready to retry');
  expect(model.requests.filter(r=>r.body.action==='play')).toHaveLength(1);
  await card.locator('[data-play]').click();
  await expect(card.locator('[data-play-state]')).toHaveText('Playing');
  expect(errors).toEqual([]);
});

test('change device inline preserves drafts, confirms only the output and cancels locally',async({page})=>{
  const {model,errors}=await fixture(page);
  model.extraPlayers=[{player_id:'zeppelin',name:'Zeppelin',available:true,enabled:true}];
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();
  await card.locator('[name=name]').fill('Draft title');
  await page.getByRole('tab',{name:'Reading time'}).click();
  await page.getByRole('tab',{name:'Family stories'}).click();
  await page.locator('#language-select').selectOption('zh-Hans');
  const change=card.getByRole('button',{name:'更换设备'});
  const picker=card.locator('[name=player_id]');
  await change.click();
  await expect(picker).toBeFocused();
  await expect(card.locator('[data-summary]')).toBeVisible();
  await expect(card.locator('[data-week-editor]')).toBeHidden();
  await expect(card.locator('[name=name]')).toBeHidden();
  await expect(card.locator('[data-save]')).toBeDisabled();
  await picker.selectOption('zeppelin');
  await card.locator('[data-refresh-players]').click();
  await expect(picker).toHaveValue('zeppelin');
  await card.locator('[data-cancel]').click();
  await expect(change).toBeFocused();
  expect(model.requests).toHaveLength(0);
  await change.click();await expect(picker).toHaveValue('test-web');
  await picker.selectOption('zeppelin');await card.getByRole('button',{name:'保存',exact:true}).click();
  await expect(card.locator('[data-output-name]')).toContainText('Zeppelin');
  expect(model.requests.map(r=>r.body)).toEqual([{player_id:'zeppelin',expected_revision:1}]);
  await card.locator('[data-edit]').click();await expect(card.locator('[name=name]')).toHaveValue('Draft title');
  await expect(picker).toHaveValue('zeppelin');await expect(card.locator('[data-conflict]')).toBeHidden();
  expect(errors).toEqual([]);
});

test('device shortcut waits for verified local receiver and preserves manual retry',async({page})=>{
  const {model,errors}=await fixture(page,{webReceiver:true});
  model.plans[0].player.available=false;
  await page.goto('/');
  const card=page.locator('english-listening-plan-card');
  await card.locator('[data-play]').click();
  await expect(card.locator('[data-play-warning]')).toContainText('Playback did not start');
  await card.locator('[data-change-device]').click();
  await card.locator('[name=player_id]').selectOption('__local_receiver__');
  await expect(card.locator('[data-save]')).toBeDisabled();
  await page.frameLocator('[data-local-receiver-frame]').locator('#fixture-enable').click();
  await hideReceiverPanel(page);await card.locator('[data-save]').click();
  await expect(card.locator('[data-output-name]')).toContainText(verifiedReceiver.name);
  await expect(card.locator('[data-play]')).toHaveText('Retry playback');
  expect(model.requests.map(r=>r.body)).toEqual([{action:'play'},{player_id:verifiedReceiver.player_id,expected_revision:1}]);
  expect(errors).toEqual([]);
});

test('plan directory keeps the original controls and separates scheduling from playback', async ({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  model.plans=[plan('plan_3')];
  await page.goto('/');
  const row=page.locator('.plan-tile');
  await expect(row).toContainText('Plan paused');
  await expect(page.getByRole('button',{name:'Edit plan'})).toHaveCount(0);
  await row.getByRole('button',{name:'Resume',exact:true}).click();
  await expect(row.getByRole('button',{name:'Pause playback'})).toBeVisible();
  await expect(row).toContainText('Plan paused');
  await row.getByRole('link',{name:'Details'}).click();
  const card=page.locator('english-listening-plan-card');
  await card.locator('[data-edit]').click();
  await expect(card.locator('[data-day][type=checkbox]')).toHaveCount(7);
  await expect(card.locator('[data-schedule-toggle]')).toBeHidden();
  const voice=card.locator('[name=announcements]');
  await voice.uncheck();
  await expect(card.locator('[name=announcement_language]')).toBeHidden();
  await voice.check();
  await expect(card.locator('[name=announcement_language]')).toBeVisible();
  await card.locator('[data-day=thu][data-kind=start]').fill('17:00');
  await card.locator('[data-day=thu][data-kind=minutes]').fill('45');
  await card.locator('[data-save]').click();
  await expect(card.locator('[data-editor]')).toBeHidden();
  expect(model.plans[0].config.days).toEqual({...days,thu:{enabled:true,start:'17:00',minutes:45}});
  expect(errors).toEqual([]);
});

test('pause and resume are detail-only and preserve both weekday choices and playback',async({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const third=plan('plan_3');
  third.config.enabled=third.draft.enabled=true;
  model.plans=[third];
  await page.goto('/');
  const row=page.locator('.plan-tile');
  await expect(row.locator('button')).toHaveCount(1);
  await row.getByRole('link',{name:'Details'}).click();
  const pause=page.locator('[data-plan-control=pause]'), resume=page.locator('[data-plan-control=resume]');
  const dialog=page.locator('#plan-pause-dialog');
  await pause.click();
  await dialog.locator('input[type=date]').fill('2000-01-01');
  await dialog.locator('[data-confirm]').click();
  await expect(dialog.getByRole('alert')).toContainText('tomorrow');
  await dialog.locator('[data-dismiss]').click();
  expect(model.requests).toHaveLength(0);
  await pause.click();
  await dialog.locator('input[type=date]').fill('2098-02-16');
  await dialog.locator('[data-confirm]').click();
  await expect(resume).toBeVisible();
  await expect(page.locator('#detail-schedule')).toContainText('Feb 16, 2098');
  const heading=page.locator('english-listening-plan-card .heading');
  const pausedBackground=await heading.evaluate(el=>getComputedStyle(el).backgroundColor);
  await expect(heading.locator('[data-detail-cover]')).toHaveCSS('filter',/grayscale/);
  await page.locator('#plans-link').click();
  await expect(row).toHaveClass(/plan-paused/);
  await expect(row).toHaveCSS('background-color',pausedBackground);
  await expect(row.locator('cq-plan-cover')).toHaveCSS('filter',/grayscale/);
  await expect(row.locator('[data-plan-action=play]')).toBeEnabled();
  await expect(row.locator('[data-plan-action=play]')).toHaveCSS('background-color','rgba(0, 0, 0, 0)');
  await expect(row.locator('button')).toHaveCount(1);
  await expect(row).toContainText('Resumes Feb 16, 2098');
  await row.getByRole('link',{name:'Details'}).click();
  await page.locator('#language-select').selectOption('zh-Hans');
  await pause.click();
  await dialog.getByLabel('直到我手动恢复').check();
  await dialog.locator('[data-confirm]').click();
  await expect(page.locator('#detail-schedule')).toContainText('等待手动恢复');
  await resume.click();
  await dialog.locator('[data-confirm]').click();
  await expect(pause).toHaveText('暂停计划');
  await expect(heading.locator('[data-detail-cover]')).toHaveCSS('filter','none');
  await page.locator('#plans-link').click();
  await expect(row).not.toHaveClass(/plan-paused/);
  await expect(row.locator('[data-plan-action=play]')).not.toHaveCSS('background-color','rgba(0, 0, 0, 0)');
  expect(third.config.days).toEqual(days);
  expect(third.playback_state).toBe('Paused');
  expect(model.requests.map(r=>r.body)).toEqual([
    {enabled:false,resume_on:'2098-02-16',expected_revision:1},
    {enabled:false,resume_on:null,expected_revision:2},
    {enabled:true,resume_on:null,expected_revision:3}
  ]);
  expect(errors).toEqual([]);
});

test('fresh plans start on demand and have no master schedule switch',async({page})=>{
  const {errors}=await fixture(page,{planManagement:true});
  await page.goto('/#new');
  await expect(page.locator('[data-week-editor]')).toBeVisible();
  await expect(page.locator('[data-schedule-toggle]')).toBeHidden();
  await expect(page.locator('[data-plan-control]:visible')).toHaveCount(0);
  await expect(page.locator('[data-day][type=checkbox]:checked')).toHaveCount(0);
  await page.locator('[data-day=mon][type=checkbox]').check({force:true});
  expect(await page.locator('english-listening-plan-card').evaluate(el=>el._draft.enabled)).toBe(true);
  expect(errors).toEqual([]);
});

test('weekly errors stay red after blur and regroup by row on resize', async ({page})=>{
  const {model}=await fixture(page,{planManagement:true});
  await page.goto('/#plan_3');
  await page.locator('#language-select').selectOption('en');
  await page.locator('[data-edit]').click();
  const start=day=>page.locator(`[data-day=${day}][data-kind=start]`);
  const messages=page.locator('[data-week-editor] .field-error');
  const compact=page.viewportSize().width<700;
  const colors=field=>field.evaluate(el=>{
    const style=getComputedStyle(el);
    return [style.borderTopColor,style.backgroundColor];
  });
  const normal=await colors(start('tue'));
  for (const day of ['mon','tue','wed','thu','fri']) await start(day).fill('25:00');
  await page.locator('[data-save]').click();
  await expect(start('mon')).toBeFocused();
  await expect(start('mon')).toBeInViewport();
  await expect(page.locator('[aria-invalid=true]')).toHaveCount(5);
  await expect(messages).toHaveCount(compact?5:1);
  const [border,background]=await colors(start('tue'));
  expect(border).toBe(await messages.first().evaluate(el=>getComputedStyle(el).color));
  expect(border).not.toBe(normal[0]);
  expect(background).not.toBe(normal[1]);
  await start('tue').fill('7:30');
  expect(await colors(start('tue'))).toEqual(normal);
  await expect(messages.filter({hasText:'Tuesday'})).toHaveCount(0);
  await expect(start('mon')).toHaveAccessibleDescription(/Monday.*24-hour/);
  await page.setViewportSize({width:compact?1280:390,height:844});
  await expect(messages).toHaveCount(compact?1:4);
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(start('fri')).toHaveAccessibleDescription(/周五.*24 小时制/);
  await expect(page.locator('[aria-invalid=true]')).toHaveCount(4);
  await page.locator('[data-cancel]').click();
  await expect(page.locator('.field-error')).toHaveCount(0);
  await expect(page.locator('[aria-invalid=true]')).toHaveCount(0);
  expect(model.plans[2].revision).toBe(1);
});

test('saving a manual cover without a device reveals a localized error and keeps the draft', async ({page})=>{
  const {model}=await fixture(page,{planManagement:true});
  const second=plan('plan_2');
  second.config.player_id='';
  second.draft=structuredClone(second.config);
  model.plans=[second];
  await page.goto('/#plan_2');
  await page.locator('#language-select').selectOption('zh-Hans');
  await page.locator('[data-edit]').click();
  const picker=page.locator('cq-cover-picker');
  await picker.getByRole('radio',{name:'手动选择插画'}).check();
  const cover=picker.getByRole('button',{name:'翻页'});
  await cover.click();
  await page.locator('[data-save]').click();
  const device=page.locator('[name=player_id]');
  const error=page.locator('#el-field-error');
  await expect(error).toHaveText('请选择播放设备，然后保存计划。');
  await expect(error).toBeInViewport();
  await expect(device).toBeFocused();
  await expect(device).toHaveAttribute('aria-invalid','true');
  await expect(device).toHaveCSS('border-top-color',await error.evaluate(el=>getComputedStyle(el).color));
  await expect(cover).toHaveAttribute('aria-pressed','true');
  expect(second.revision).toBe(1);
  await page.locator('#language-select').selectOption('en');
  await expect(error).toHaveText('Choose an output device, then save the plan.');
  await device.selectOption('test-web');
  await expect(error).toBeHidden();
  await expect(device).toHaveAttribute('aria-describedby','el-output-help el-output-feedback');
  await page.locator('[data-save]').click();
  await expect(page.locator('[data-editor]')).toBeHidden();
  expect(second.config.cover_illustration).toBe(30);
  expect(second.config.player_id).toBe('test-web');
});

test('Plan 3 keeps its fallback when a manual cover is saved and switched back', async ({page})=>{
  const {model}=await fixture(page,{planManagement:true});
  const third=plan('plan_3');
  third.fallback_cover=18;
  model.plans=[third];
  await page.goto('/');
  const home=page.locator('.plan-tile cq-plan-cover img');
  await expect(home).toHaveAttribute('src','/static/plan-covers/18.jpg');
  await page.getByRole('link',{name:'Details',exact:true}).click();
  const picker=page.locator('cq-cover-picker');
  await page.locator('[data-edit]').click();
  await picker.getByRole('radio',{name:'Choose an illustration'}).check();
  await expect(picker.getByRole('combobox')).toHaveCount(0);
  for (const [name, count] of [['Minimal landscapes',8],['Picture book',16],['Apple-inspired',8]]) {
    await expect(picker.getByRole('region',{name}).getByRole('button')).toHaveCount(count);
  }
  await page.locator('#language-select').selectOption('zh-Hans');
  await picker.getByRole('region',{name:'苹果风'}).getByRole('button',{name:'翻页'}).click();
  await page.locator('#language-select').selectOption('en');
  await expect(picker.getByRole('button',{name:'Turning pages'})).toHaveAttribute('aria-pressed','true');
  await page.locator('[data-save]').click();
  const detail=page.locator('[data-detail-cover] img');
  await expect(detail).toHaveAttribute('src','/static/plan-covers/30.jpg');
  await page.reload();
  await expect(detail).toHaveAttribute('src','/static/plan-covers/30.jpg');
  await page.locator('[data-edit]').click();
  await picker.getByRole('radio',{name:'Use playlist cover'}).check();
  await page.locator('[data-save]').click();
  await expect(detail).toHaveAttribute('src','/static/plan-covers/18.jpg');
  await page.locator('#plans-link').click();
  await expect(home).toHaveAttribute('src','/static/plan-covers/18.jpg');
});

test('track art changes with the current track and leaves the plan cover alone', async ({page})=>{
  const {model}=await fixture(page,{planManagement:true});
  const third=model.plans[2];
  third.config.cover_illustration=9;
  third.progress.track_name='';
  const uri='library://track/7';
  await page.route('**/api/library/track-cover?*',route=>{
    const requested=new URL(route.request().url()).searchParams.get('uri');
    if(requested!==uri)return route.fulfill({status:204});
    return route.fulfill({contentType:'image/jpeg',
      body:readFileSync(new URL('../../listening/static/plan-covers/16.jpg',import.meta.url))});
  });
  await page.goto('/#plan_3');
  const tile=page.locator('[data-track-art]');
  const header=page.locator('[data-detail-cover] img');
  await expect(header).toHaveAttribute('src','/static/plan-covers/9.jpg');
  await expect(tile).toBeHidden();
  Object.assign(third.progress,{track_name:'With artwork',track_uri:uri});
  await expect(tile.locator('img')).toBeVisible({timeout:12000});
  Object.assign(third.progress,{track_name:'Without artwork',track_uri:'library://track/8'});
  await expect(tile.locator('span')).toBeVisible({timeout:12000});
  await expect(tile.locator('img')).toBeHidden();
  await page.locator('#home-theme').selectOption('leaf');
  const green=await tile.evaluate(el=>getComputedStyle(el).backgroundColor);
  await page.locator('#home-theme').selectOption('marigold');
  await expect.poll(()=>tile.evaluate(el=>getComputedStyle(el).backgroundColor)).not.toBe(green);
  await expect(header).toHaveAttribute('src','/static/plan-covers/9.jpg');
});

test('home playback on an offline output opens the existing explicit retry controls', async ({page})=>{
  const {model}=await fixture(page,{planManagement:true});
  const third=plan('plan_3');third.player.available=false;model.plans=[third];
  await page.goto('/');
  await page.locator('.plan-tile').getByRole('button',{name:'Resume',exact:true}).click();
  await expect(page).toHaveURL(/#plan_3$/);
  const card=page.locator('english-listening-plan-card');
  await expect(card.locator('[data-play]')).toHaveText('Retry playback');
  third.player.available=true;
  await expect(card.locator('[data-play-warning]')).toContainText('online');
  expect(model.requests.filter(r=>r.body?.action==='play')).toHaveLength(1);
});

test('listening history keeps hover separate from the selected day and preserves the breakdown on refresh', async ({page}) => {
  const {model,errors}=await fixture(page, {planManagement:true});
  model.plans[0].config.cover_illustration=4;
  model.plans[1].archived={reason:'completed'};
  const days = Array.from({length:12}, (_, i) => ({
    date:'2026-10-' + String(i + 1).padStart(2, '0'),
    scheduled:i === 0 ? null : 900, manual:i === 0 ? null : 37
  }));
  const by_plan = Object.fromEntries(days.slice(1).map(day=>[day.date,[
    {plan_id:'plan_1',scheduled:900,manual:0},{plan_id:'plan_2',scheduled:0,manual:37}
  ]]));
  await page.route('**/api/history*', route => route.fulfill({json:{
    today:days.at(-1).date, recording_since:'2026-10-02T09:00:00Z', days, by_plan
  }}));
  await page.clock.install();
  await page.goto('/?language=en#history');
  const panel = page.locator('#history-panel');
  await expect(page).toHaveTitle('Listening history · CuckooCue');
  await page.locator('#home-theme').selectOption('leaf');
  await expect(page.locator('#home-mark')).toHaveAttribute('src','/static/icons/cuckoo-leaf.svg');
  const daily = panel.getByRole('tab',{name:'Daily totals'});
  const details = panel.getByRole('tab',{name:'Plan breakdown'});
  const table = panel.getByRole('table');
  const tip = panel.getByRole('tooltip');
  const columns = panel.locator('.history-column');
  await expect(daily).toHaveAttribute('aria-selected','true');
  await expect(table.locator('tbody tr')).toHaveCount(12);
  await columns.first().hover();
  await expect(tip).toContainText('Not recorded');
  await expect(daily).toHaveAttribute('aria-selected','true');
  expect((await tip.boundingBox()).x).toBeGreaterThan(await columns.first().evaluate(el => el.getBoundingClientRect().right));
  await columns.last().click();
  await expect(tip).toContainText('15 min');
  await expect(tip).toContainText('37 sec');
  expect(await tip.evaluate(el => el.getBoundingClientRect().right)).toBeLessThan((await columns.last().boundingBox()).x);
  await expect(details).toHaveAttribute('aria-selected','true');
  await expect(table.locator('tbody tr')).toHaveCount(2);
  await expect(table).toContainText('Family stories');
  await expect(table).toContainText('Reading time');
  await expect(table.locator('cq-plan-cover img').first()).toHaveAttribute('src','/static/plan-covers/4.jpg');
  await expect(table.locator('tfoot')).toContainText('15 min 37 sec');
  await columns.nth(8).hover();
  await expect(tip).toContainText('Oct 9');
  await expect(panel.locator('.history-clear')).toContainText('Oct 12');
  days.at(-1).manual=38;
  by_plan['2026-10-12'][1].manual=38;
  const refreshed = page.waitForResponse(response => response.url().endsWith('/api/history'));
  await page.clock.fastForward(15000);
  await refreshed;
  await expect(tip).toContainText('37 sec');
  await expect(table.locator('tfoot')).toContainText('15 min 38 sec');
  await page.keyboard.press('Escape');
  await expect(tip).toBeHidden();
  await columns.last().click();
  await expect(daily).toHaveAttribute('aria-selected','true');
  await expect(tip).toBeHidden();
  await expect(panel.locator('[aria-pressed=true]')).toHaveCount(0);
  await expect(table.locator('tfoot')).toHaveCount(0);
  await columns.first().click();
  await expect(table).toContainText('Not recorded');
  await columns.nth(1).click();
  await expect(panel.locator('.history-clear')).toContainText('Oct 2');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(panel.getByRole('tab',{name:'计划明细'})).toHaveAttribute('aria-selected','true');
  await panel.locator('.history-clear').click();
  await expect(panel.getByRole('tab',{name:'每日汇总'})).toHaveAttribute('aria-selected','true');
  await panel.getByRole('tab',{name:'每日汇总'}).press('ArrowRight');
  await expect(panel.locator('.history-clear')).toContainText('10月2日');
  await page.keyboard.press('ArrowLeft');
  await table.locator('tbody tr').first().click();
  await expect(panel.locator('.history-clear')).toContainText('10月12日');
  expect(errors).toEqual([]);
});

test.describe('listening history on touch screens',()=>{
  test.use({hasTouch:true,locale:'zh-CN'});
  test('tap to inspect, switch days, or return to daily totals without a period breakdown',async ({page})=>{
    const {model,errors}=await fixture(page,{planManagement:true});
    model.plans[0].config.name='<img onerror=alert(1)> VeryLongPlanNameWithoutSpaces1234567890';
    const days=Array.from({length:12},(_,i)=>({date:'2026-12-'+(20+i),scheduled:0,manual:0}));
    Object.assign(days[9],{scheduled:3723,manual:8});
    const by_plan={'2026-12-29':[{plan_id:'plan_1',scheduled:3723,manual:0},{plan_id:'retired',scheduled:0,manual:8}]};
    await page.route('**/api/history*',route=>route.fulfill({json:{
      today:'2026-12-31', recording_since:'2026-10-01T00:00:00Z', days, by_plan
    }}));
    await page.goto('/#history');
    const panel=page.locator('#history-panel'),columns=panel.locator('.history-column');
    await panel.getByRole('tab',{name:'计划明细'}).tap();
    await expect(panel.locator('.history-clear')).toContainText('12月31日');
    await expect(panel.getByRole('table')).toContainText('当天没有熏听记录');
    await columns.nth(9).tap();
    await expect(panel.getByRole('tooltip')).toContainText('12月29日');
    await expect(panel.getByRole('table')).toContainText('未知计划');
    await expect(panel.getByRole('table')).toContainText('<img onerror=alert(1)>');
    await expect(panel.locator('.history-plan img[onerror]')).toHaveCount(0);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await columns.nth(9).tap();
    await expect(panel.getByRole('tooltip')).toBeHidden();
    await expect(panel.getByRole('tab',{name:'每日汇总'})).toHaveAttribute('aria-selected','true');
    await expect(panel.getByRole('table').locator('tbody tr')).toHaveCount(12);
    await expect(panel).not.toContainText('12天合计');
    expect(errors).toEqual([]);
  });
});

test('CuckooCue home uses the earliest enabled schedule and remembers its theme', async ({page}) => {
  const {model,errors} = await fixture(page,{planManagement:true});
  await page.clock.setFixedTime(new Date('2026-12-06T14:30:00Z'));
  const [later,earlier,paused] = model.plans;
  later.config.enabled = earlier.config.enabled = true;
  earlier.next_run = '2026-12-07T07:30:00+08:00';
  later.next_run = '2026-12-07T11:00:00+08:00';
  paused.next_run = '2026-12-07T06:00:00+08:00';
  await page.goto('/?language=en#plans');
  const hero = page.locator('.next-session'), picker = page.locator('#home-theme');
  await expect(hero).toHaveAttribute('href','#plan_2');
  await expect(hero).toContainText('07:30');
  await expect(hero).toContainText('30 min');
  await expect(picker).toHaveValue('terra');
  for (const theme of ['leaf','marigold']) {
    await picker.selectOption(theme);
    await expect(page.locator('#home-mark')).toHaveAttribute('src',`/static/icons/cuckoo-${theme}.svg`);
    await expect.poll(()=>page.locator('.clock-art img').evaluate(img=>img.naturalWidth)).toBeGreaterThan(0);
  }
  await page.reload();
  await expect(picker).toHaveValue('marigold');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(hero).toContainText('下次定时熏听');
  await expect(hero).toContainText('30 分钟');
  await expect(page.locator('.home-grid')).toHaveCSS('grid-template-columns',page.viewportSize().width<681 ? /^[\d.]+px$/ : /^[\d.]+px [\d.]+px$/);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await hero.click();
  await expect(page).toHaveURL(/#plan_2$/);
  await expect(picker).toBeVisible();
  await expect(picker).toHaveValue('marigold');
  await expect(page.getByRole('heading',{name:'熏听进度',exact:true})).toBeVisible();
  const panels=page.locator('[data-playback-panel]');
  await expect(panels).toHaveCSS('grid-template-columns',page.viewportSize().width<700 ? /^[\d.]+px$/ : /^[\d.]+px [\d.]+px$/);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  later.config.enabled = earlier.config.enabled = false;
  await page.goto('/#plans');
  await expect(page.locator('.plan-tile')).toHaveCount(3);
  await expect(hero).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('pausing Plan 3 from its detail view keeps its weekly schedule enabled', async ({page})=>{
  const {model}=await fixture(page,{planManagement:true});
  const third=model.plans[2];
  third.config.enabled=true;
  await page.goto('/#plan_3');
  await page.locator('[data-play]').click();
  await page.locator('[data-pause]').click();
  await expect(page.locator('[data-play-state]')).toHaveText('Paused');
  await expect(page.locator('#detail-schedule')).toContainText('Schedule enabled');
  expect(model.requests.map(r=>r.body.action)).toEqual(['play','pause']);
  expect(third.config.enabled).toBe(true);
});

test('past plans use household end dates in the list and detail, including migrated dates', async ({page})=>{
  const {model}=await fixture(page,{planManagement:true});
  const ends=['2026-12-03T23:00:00+09:00','2026-12-03T15:00:00Z','2026-11-24'];
  model.plans.forEach((p,i)=>{p.archived={at:ends[i],reason:i===1?'cancelled':'completed',playlist:'Stories'};});
  await page.goto('/#plans');
  await page.locator('#home-theme').selectOption('leaf');
  await page.locator('#past-link').click();
  const cards=page.locator('.past-plan');
  await expect(cards.locator('h3')).toHaveText(['Reading time','Family stories','Music time']);
  await expect(cards.last().locator('time')).toHaveAttribute('datetime','2026-11-24');
  await expect(cards.first()).toContainText('Cancelled on December 3, 2026');
  await page.locator('#language-select').selectOption('zh-Hans');
  await cards.first().getByRole('link',{name:'详细信息'}).click();
  await expect(page.locator('.archive-summary')).toContainText('取消于 2026年12月3日');
  await page.locator('.archive-summary a').click();
  await expect(page.locator('#past-link')).toHaveAttribute('aria-current','page');
  await expect(page.locator('#home-theme')).toHaveValue('leaf');
  await expect(page.locator('[name=name]')).toHaveValue('Reading time · 再听一遍');
});

test('the version panel checks on demand, retries offline and updates both languages', async ({page}) => {
  const {model}=await fixture(page);
  model.release={status:'current',latest:'2.2.0'};
  model.upgrade={available:true,job:null};
  await page.goto('/');
  await page.selectOption('#language-select','en');
  const trigger=page.locator('#build-version');
  await expect(trigger).toBeVisible();
  await expect(page.locator('#update-badge')).toBeHidden();
  await trigger.click();
  const check=page.getByRole('button',{name:'Check for updates now'});
  await expect(page.locator('#release-status')).toHaveText('Up to date');
  model.release={status:'offline',latest:null};
  const manual=page.waitForRequest(r=>new URL(r.url()).pathname==='/api/releases/latest' && r.method()==='POST');
  await check.click();
  await manual;
  await expect(page.locator('#release-status')).toHaveText('Couldn’t check GitHub');
  await expect(page.locator('#latest-value')).toHaveText('Unknown');
  model.release={status:'new',latest:'3.0.5'};
  await check.click();
  await expect(page.locator('#update-badge')).toContainText('Update available');
  await page.selectOption('#language-select','zh-Hans');
  await expect(page.locator('#update-badge')).toContainText('有新版');
  await expect(page.getByRole('button',{name:'立即检查更新'})).toBeEnabled();
  await expect(page.locator('#upgrade-start')).toHaveText('升级到 v3.0.5');
  expect(model.upgrade.job).toBeNull();
  await expect(page.locator('#latest-value')).toHaveText('v3.0.5');
  await expect(page.locator('#upgrade-guide')).toHaveAttribute('href',/installation\.zh-CN\.md#/);
  await page.locator('#version-close').press('Escape');
  await expect(trigger).toBeFocused();
  await expect(page.locator('#version-panel')).toBeHidden();
});

test('the version panel hides a migrated success and distinguishes a prerelease from a missing kit', async ({page})=>{
  const {model}=await fixture(page);
  model.version='5.0.0';
  model.release={status:'prerelease',latest:null};
  model.upgrade={available:true,job:{id:'previous',phase:'done',version:'3.0.13'}};
  await page.goto('/');
  await page.selectOption('#language-select','en');
  const progress=page.locator('#upgrade-progress'), status=page.locator('#release-status');
  const health=page.waitForResponse(r=>new URL(r.url()).pathname==='/health');
  await page.locator('#build-version').click();
  await health;
  await expect(page.locator('#installed-value')).toHaveText('v5.0.0');
  await expect(progress).toBeHidden();
  await expect(status).toHaveText('You’re using a prerelease');
  await expect(page.locator('#latest-value')).toHaveText('Not released yet');
  await expect(page.locator('#upgrade-start')).toBeHidden();
  await expect(page.locator('#release-notes')).toBeHidden();
  await expect(page.locator('#update-badge')).toBeHidden();
  await page.selectOption('#language-select','zh-Hans');
  await expect(progress).toBeHidden();
  await expect(status).toHaveText('当前使用预发布版本');
  await expect(page.locator('#latest-value')).toHaveText('尚未发布');
  model.release={status:'unpublished',latest:null};
  await page.locator('#check-updates').click();
  await expect(status).toHaveText('安装包尚未就绪');
  await expect(page.locator('#latest-value')).toHaveText('暂时未知');
  model.release={status:'current',latest:model.version};
  await page.locator('#check-updates').click();
  await expect(status).toHaveText('已是最新版');
  await expect(progress).toBeHidden();
  await page.locator('#version-close').click();
  model.upgrade.job={id:'matching',phase:'done',version:model.version};
  await page.locator('#build-version').click();
  await expect(progress).toBeVisible();
  await expect(progress).toHaveText('已升级到 v5.0.0。');
  await page.selectOption('#language-select','en');
  await expect(progress).toHaveText('Updated to v5.0.0.');
});

test('web upgrades require a worker and show the active job after reopening', async ({page}) => {
  const {model}=await fixture(page);
  model.release={status:'new',latest:'3.0.6'};
  await page.goto('/');
  await page.selectOption('#language-select','en');
  await page.locator('#build-version').click();
  await expect(page.locator('#upgrade-start')).toBeHidden();
  await page.locator('#version-close').click();
  model.upgrade={available:true,job:null};
  await page.locator('#build-version').click();
  await page.getByRole('button',{name:'Upgrade to v3.0.6'}).click();
  await expect(page.locator('#upgrade-progress')).toContainText('Update requested');
  await expect(page.locator('#upgrade-start')).toBeHidden();
  await page.locator('#version-close').click();
  model.upgrade.job.phase='rolled_back';
  await page.selectOption('#language-select','zh-Hans');
  await page.locator('#build-version').click();
  await expect(page.locator('#upgrade-progress')).toContainText('已恢复运行原版本');
  await expect(page.locator('#upgrade-start')).toHaveText('升级到 v3.0.6');
});

test('5.x upgrades open the matching recovery guide in both languages', async ({page}) => {
  const {model}=await fixture(page);
  model.release={status:'new',latest:'5.0.1'};
  await page.goto('/');
  await page.selectOption('#language-select','en');
  await page.locator('#build-version').click();
  const link=page.locator('#upgrade-guide');
  await expect(link).toHaveAttribute('href',/v5[.]0[.]1\/docs\/installation-v5[.]md#updates-and-recovery$/);
  await page.selectOption('#language-select','zh-Hans');
  await expect(link).toHaveAttribute('href',/installation-v5[.]zh-CN[.]md#更新与恢复$/);
});

test('native release states explain verification and connection failures in both languages', async ({page}) => {
  const {model}=await fixture(page);
  model.release={preview:true,online:true,status:'current',latest:'5.0.0'};
  model.upgrade={available:true,job:null};
  await page.goto('/');
  await page.selectOption('#language-select','en');
  await page.locator('#build-version').click();
  const status=page.locator('#release-status');
  await expect(status).toHaveText('Up to date');
  for (const [state,en,zh] of [
    ['offline','Couldn’t reach the update service','无法连接更新服务'],
    ['invalid','Update verification failed','更新包校验失败'],
    ['unavailable','No verified preview available','暂无已验证的预览包']
  ]) {
    model.release={preview:true,online:true,status:state,latest:null};
    await page.locator('#check-updates').click();
    await expect(status).toHaveText(en);
    await page.selectOption('#language-select','zh-Hans');
    await expect(status).toHaveText(zh);
    await expect(page.locator('#upgrade-start')).toBeHidden();
    await page.selectOption('#language-select','en');
  }
});

test('Plan 3 volume slider stays at 30 while speaker status still reports 25',async({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const plan=model.plans[2];
  plan.player.volume_level=25;
  let reports=0;
  await page.route('**/api/player?plan_id=plan_3',route=>{
    const stale=plan.player.volume_level===30 && ++reports===1;
    return route.fulfill({json:{...plan.player,volume_level:stale?25:plan.player.volume_level}});
  });
  await page.goto('/#plan_3');
  const volume=page.locator('[data-volume]');
  await expect(volume).toHaveValue('25');
  await volume.evaluate(input=>{
    const label=input.getRootNode().querySelector('[data-volume-value]');
    window.volumeChanges=[];
    new MutationObserver(()=>window.volumeChanges.push([input.value,label.textContent])).observe(label,{subtree:true,childList:true});
  });
  await volume.scrollIntoViewIfNeeded();
  const {x,y,width,height}=await volume.boundingBox();
  const thumb=await volume.evaluate(el=>parseFloat(getComputedStyle(el).getPropertyValue('--range-thumb-size')));
  const at=percent=>x+thumb/2+(width-thumb)*percent/100;
  await page.mouse.move(at(25),y+height/2);
  await page.mouse.down();
  await page.mouse.move(at(30),y+height/2,{steps:5});
  await page.mouse.up();
  await expect.poll(()=>reports).toBeGreaterThanOrEqual(2);
  const changes=await page.evaluate(()=>window.volumeChanges);
  expect(changes).toContainEqual(['30','30%']);
  const released=changes.slice(changes.findIndex(([value])=>value==='30'));
  expect(released.every(([value,label])=>value==='30' && label==='30%')).toBe(true);
  expect(model.requests.filter(item=>item.body?.action==='volume')).toHaveLength(1);
  expect(errors).toEqual([]);
});

test('a withdrawn native update clears the badge and upgrade action after a failed attempt',async({page})=>{
  const {model}=await fixture(page);
  model.release={native:true,online:true,status:'new',latest:'5.0.1'};
  model.upgrade={available:true,job:null};
  await page.goto('/');
  await page.selectOption('#language-select','en');
  await page.locator('#build-version').click();
  await expect(page.locator('#update-badge')).toBeVisible();
  await page.locator('#upgrade-start').click();
  await expect(page.locator('#upgrade-start')).toBeHidden();
  model.release={native:true,online:true,status:'withdrawn',latest:null};
  model.upgrade.job.phase='failed';
  await expect(page.locator('#release-status')).toHaveText('Update withdrawn',{timeout:10000});
  for(const id of ['upgrade-start','upgrade-guide','release-notes','update-badge']){
    await expect(page.locator('#'+id)).toBeHidden();
  }
  await page.selectOption('#language-select','zh-Hans');
  await expect(page.locator('#release-status')).toHaveText('更新已撤回');
  await expect(page.locator('#release-advice')).toHaveText('请继续使用当前版本，稍后再检查更新。');
  model.release={native:true,online:true,status:'new',latest:'5.0.2'};
  await page.locator('#check-updates').click();
  await expect(page.locator('#upgrade-start')).toHaveText('升级到 v5.0.2');
  await expect(page.locator('#upgrade-start')).toBeVisible();
});

test('speaker transitions stay visible on both screens and retry cannot invert a pause', async ({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const current=plan('plan_3');
  model.plans=[current];
  current.playback_state='Playing'; current.session.status='playing'; current.actions=['pause','skip_today'];
  current.config.enabled=true;
  let release;
  const held=new Promise(resolve=>{release=resolve;});
  const sent=[];
  await page.route('**/api/plans/plan_3/command',async route=>{
    const {action}=route.request().postDataJSON();
    sent.push(action);
    if(sent.length===1)await held;
    current.playback_state=action==='pause'?'Paused':'Playing';
    current.playback_transition={action,phase:'pending'};
    current.actions=[];current.seek.available=false;
    await route.fulfill({json:current});
  });
  await page.goto('/');
  const tile=page.locator('.plan-tile'), home=tile.locator('[data-plan-action]');
  const top=page.locator('.now-playing [data-plan-action]');
  await home.click();
  await expect(top).toHaveText('Pausing…');
  await expect(top).toBeDisabled();
  await top.evaluate(b=>b.click());
  await expect(home).toHaveText('Pausing…');
  await expect(home).toBeDisabled();
  await expect(home).toHaveAttribute('aria-busy','true');
  await home.evaluate(b=>b.click());
  await tile.getByRole('link',{name:'Details'}).click();
  await expect(page.locator('[data-pause]')).toHaveText('Pausing…');
  await expect(page.locator('[data-pause]')).toBeDisabled();
  release();
  await expect.poll(()=>current.playback_transition?.phase).toBe('pending');
  await expect(page.locator('[data-pause]')).toHaveText('Pausing…');
  await expect(page.locator('[data-pause]')).toBeDisabled();
  await expect(page.locator('[data-play]')).toBeHidden();
  await expect(page.locator('[data-seek]')).toBeDisabled();
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(page.locator('[data-play-state]')).toHaveText('正在暂停…');
  current.playback_transition.phase='unconfirmed';current.actions=['pause'];
  await expect(page.locator('[data-play-warning]')).toHaveText('暂时无法确认音箱是否已暂停。');
  await expect(page.locator('[data-pause]')).toHaveText('重新确认暂停');
  await page.locator('[data-pause]').click();
  await expect(page.locator('[data-pause]')).toHaveText('正在暂停…');
  await expect.poll(()=>sent).toEqual(['pause','pause']);
  delete current.playback_transition;current.actions=['play','skip_today'];
  await expect(page.locator('[data-play]')).toHaveText('继续播放');
  await page.locator('[data-play]').click();
  await expect(page.locator('[data-play]')).toHaveText('正在恢复…');
  await expect(page.locator('[data-play]')).toBeDisabled();
  await page.locator('#plans-link').click();
  await expect(home).toHaveText('正在恢复…');
  await expect(home).toBeDisabled();
  await page.locator('#language-select').selectOption('en');
  await expect(home).toHaveText('Resuming…');
  current.playback_transition.phase='unconfirmed';current.actions=['play','pause'];
  await expect(tile.getByRole('status')).toHaveText('Could not confirm that the speaker resumed.');
  await expect(tile.locator('[data-plan-action=play]')).toHaveText('Check playback again');
  await expect(tile.locator('[data-plan-action=pause]')).toBeEnabled();
  delete current.playback_transition;current.actions=['pause','skip_today'];
  await expect(home).toHaveCount(1);
  await expect(home).toHaveText('Pause playback');
  await expect(home).toBeEnabled();
  expect(sent).toEqual(['pause','pause','play']);
  expect(errors).toEqual([]);
});

test('paired update shows measured bytes, unknown totals and recovery in both languages', async ({page}, info)=>{
  const {model}=await fixture(page);
  model.version='5.1.0';
  model.release={status:'new',latest:'5.1.1'};
  const job={id:'paired',phase:'downloading',version:'5.1.1',component:'updater',received:25000,total:50000};
  model.upgrade={available:true,job,server:model.version,updater:model.version,
    download:{elapsed:3,bytes_per_second:12000,quiet:false,live:true}};
  await page.goto('/');
  await page.selectOption('#language-select','en');
  await page.locator('#build-version').click();
  const bar=page.locator('#upgrade-bar'), status=page.locator('#upgrade-progress');
  await expect(page.locator('#updater-version')).toHaveText('Updater · v5.1.0');
  await expect(status).toContainText('Downloading the updater');
  await expect(status).toContainText('50%');
  await expect(bar).toHaveJSProperty('position',0.5);
  await expect(page.locator('#download-rate')).toHaveText('Speed 12.0 kB/s');
  Object.assign(model.upgrade.download,{elapsed:17,bytes_per_second:1250000});
  Object.assign(job,{component:undefined,received:8400000,total:21000000});
  await expect(status).toContainText('8.4 / 21.0 MB (40%)');
  for(const lang of ['en','zh-Hans']){
    await page.selectOption('#language-select',lang);
    await expect(status).toContainText(lang==='en'?'Downloading and verifying':'正在下载并校验');
    await expect(page.locator('#download-elapsed')).toHaveText((lang==='en'?'Elapsed':'已用时')+' 00:17');
    await expect(page.locator('#download-rate')).toHaveText((lang==='en'?'Speed':'下载速度')+' 1.3 MB/s');
    if(process.env.CUE_SHOTS && info.project.name==='mobile-light')
      await page.locator('#version-panel').screenshot({path:process.env.CUE_SHOTS+'/'+lang+'.png'});
  }
  Object.assign(job,{component:'server',total:null,received:7500000});
  await expect(status).toHaveText('正在下载服务器程序 · 7.5 MB');
  await expect(bar).toHaveJSProperty('position',-1);
  await expect(page.locator('#upgrade-start')).toBeHidden();
  job.phase='rolled_back';
  await expect(status).toContainText('已恢复运行原版本');
  await expect(bar).toBeHidden();
});

test('download panel survives refresh, distinguishes quiet downloads and lost workers',async({page},info)=>{
  const {model,errors}=await fixture(page);
  model.version='5.1.1';
  model.release={status:'new',latest:'5.1.2'};
  const job={id:'slow',phase:'downloading',version:'5.1.2',component:'server',received:7500000,total:null};
  const download={elapsed:76,bytes_per_second:null,quiet:true,live:true};
  model.upgrade={available:true,server:model.version,updater:model.version,job,download};
  const open=()=>page.locator('#build-version').click();
  const metrics=page.locator('#download-metrics'), note=page.locator('#download-notice');
  const status=page.locator('#upgrade-progress'), bar=page.locator('#upgrade-bar');
  await page.goto('/');
  await open();
  for(const lang of ['zh-Hans','en']){
    await page.selectOption('#language-select',lang);
    await expect(note).toContainText(lang==='en'?'still connected':'仍在线');
    await expect(metrics).toContainText('01:16');
    await expect(page.locator('#download-rate')).toContainText('—');
    await expect(status).toContainText('7.5 MB');
    await expect(status).not.toContainText('%');
    await expect(bar).toHaveJSProperty('position',-1);
    expect(await page.locator('#version-panel').evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true);
    if(process.env.CUE_SHOTS && ['mobile-light','desktop-light'].includes(info.project.name))
      await page.locator('#version-panel').screenshot({path:process.env.CUE_SHOTS+'/quiet-'+lang+'-'+info.project.name+'.png'});
  }
  await page.locator('#version-close').click();
  Object.assign(download,{elapsed:90,live:false,quiet:false});
  model.upgrade.available=false;
  await open();
  await expect(note).toContainText('reconnect');
  await expect(bar).toBeHidden();
  await expect(metrics).toContainText('01:30');
  await page.selectOption('#language-select','zh-Hans');
  await expect(note).toContainText('暂时无法联系');
  await page.reload();
  await open();
  await expect(note).toContainText('暂时无法联系');
  await expect(metrics).toContainText('01:30');
  model.upgrade.available=true;
  Object.assign(download,{elapsed:3602,live:true,bytes_per_second:850});
  await expect(metrics).toContainText('1:00:02');
  await expect(metrics).toContainText('850 B/s');
  await expect(bar).toBeVisible();
  await expect(note).toBeHidden();
  await expect(page.locator('#upgrade-start')).toBeHidden();
  job.phase='backup';
  await expect(metrics).toBeHidden();
  await expect(note).toBeHidden();
  await expect(bar).toBeHidden();
  expect(errors).toEqual([]);
});

test('a 5.0 launcher shows the correct one-time steps even when the server is current', async ({page}, info)=>{
  const {model}=await fixture(page);
  model.version='5.1.0';
  model.release={status:'current',latest:model.version,native:true};
  model.upgrade={available:true,launcher_setup:'windows',job:{phase:'done',version:model.version}};
  await page.goto('/');
  await page.selectOption('#language-select','en');
  const trigger=page.locator('#build-version'), badge=page.locator('#launcher-badge');
  const setup=page.locator('#launcher-setup'), link=page.locator('#launcher-guide');
  await expect(badge).toBeVisible();
  await expect(trigger).toHaveAccessibleName(/One step left/);
  await trigger.click();
  await expect(page.locator('#upgrade-progress')).toBeHidden();
  await expect(page.locator('#release-advice')).toBeHidden();
  await expect(page.locator('#upgrade-start')).toBeHidden();
  await expect(page.locator('#release-status')).toHaveText('Your server is up to date');
  for(const platform of ['windows','mac','linux','container']){
    if(platform!=='windows'){
      await page.locator('#version-close').click();
      model.upgrade.launcher_setup=platform;
      await trigger.click();
    }
    for(const lang of ['en','zh-Hans']){
      await page.selectOption('#language-select',lang);
      const zh=lang==='zh-Hans';
      await expect(link).toHaveText(zh?'查看操作步骤':'View instructions');
      await expect(link).toHaveAttribute('href','https://github.com/wooo-li/english-listening-community/blob/main/docs/upgrade-from-5.0'+(zh?'.zh-CN':'')+'.md#'+(platform==='container'?'nas':platform));
      await expect(setup).toContainText(platform==='container'?'YAML':{windows:'Windows',mac:'Mac',linux:'Linux'}[platform]);
      await expect(badge).toHaveText(zh?'还差一步':'One step left');
      const box=await page.locator('#version-panel').boundingBox();
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x+box.width).toBeLessThanOrEqual(page.viewportSize().width+1);
      if(process.env.HANDOFF_SHOTS && info.project.name==='mobile-light'){
        await page.locator('#version-panel').screenshot({path:process.env.HANDOFF_SHOTS+'/'+platform+'-'+lang+'.png'});
      }
    }
  }
  await page.locator('#version-close').click();
  model.upgrade={available:true,server:model.version,updater:model.version,job:null};
  await trigger.click();
  await expect(setup).toBeHidden();
  await expect(badge).toBeHidden();
  await expect(page.locator('#updater-version')).toHaveText('更新程序 · v5.1.0');
  await expect(page.locator('#release-status')).toHaveText('已是最新版');
  await expect(page.locator('#release-advice')).toBeVisible();
  if(process.env.HANDOFF_SHOTS && info.project.name==='mobile-light'){
    for(const lang of ['en','zh-Hans']){
      await page.selectOption('#language-select',lang);
      await page.locator('#version-panel').screenshot({path:process.env.HANDOFF_SHOTS+'/ready-'+lang+'.png'});
    }
  }
});

test('inactive workers and recovery do not prompt for a launcher install',async({page})=>{
  const {model}=await fixture(page);
  model.version='5.1.0';
  model.release={status:'new',latest:'5.1.1'};
  model.upgrade={available:false,launcher_setup:'container',job:null};
  await page.goto('/');
  await page.selectOption('#language-select','en');
  const trigger=page.locator('#build-version');
  await trigger.click();
  await expect(page.locator('#update-badge')).toBeVisible();
  await expect(page.locator('#launcher-setup')).toBeHidden();
  for(const phase of ['needs_help','rolled_back','downloading']){
    await page.locator('#version-close').click();
    model.upgrade={available:true,launcher_setup:'container',job:{phase,version:'5.1.1'}};
    await trigger.click();
    await expect(page.locator('#upgrade-progress')).toBeVisible();
    await expect(page.locator('#launcher-setup')).toBeHidden();
  }
});

test('update transport shows safe localized stage, attempts and manual download', async ({page}, info)=>{
  const {model,errors}=await fixture(page);
  model.version='5.1.1';
  model.release={status:'new',latest:'5.1.2'};
  const job={id:'network',version:model.release.latest,phase:'failed',
    network:{stage:'notice',reason:'timeout',attempts:3}};
  model.upgrade={available:true,job};
  await page.goto('/');
  const message=page.locator('#upgrade-progress'), download=page.locator('#update-download');
  await page.locator('#build-version').click();
  for(const [lang,pattern,action] of [['en',/Signed update notice.*timed out.*3/,'Retry update'],
                                     ['zh-Hans',/更新签名清单.*超时.*3 次/,'重试升级']]){
    await page.selectOption('#language-select',lang);
    await expect(message).toContainText(pattern);
    await expect(page.locator('#upgrade-start')).toHaveText(action);
    await expect(download).toHaveAttribute('href','https://wooo-li.github.io/english-listening-community/'+(lang==='en'?'':'zh/')+'install/');
    expect(await page.evaluate(()=>document.body.scrollWidth<=innerWidth+1)).toBe(true);
    if(process.env.NETWORK_SHOTS && info.project.name==='mobile-light'){
      await page.locator('#version-panel').screenshot({path:process.env.NETWORK_SHOTS+'/network-'+lang+'.png'});
    }
  }
  await page.locator('#upgrade-start').click();
  await expect(download).toBeHidden();
  await expect(message).toContainText('升级请求');
  Object.assign(model.upgrade.job,{phase:'downloading',network:{stage:'image',reason:'network',attempts:1}});
  await expect(message).toContainText(/Docker.*第 2 次/);
  await expect(page.locator('#upgrade-start')).toBeHidden();
  await expect(page.locator('#upgrade-bar')).toBeVisible();
  Object.assign(model.upgrade.job,{phase:'failed',network:{stage:'image',reason:'proxy',attempts:1}});
  await expect(message).toContainText('代理地址');
  await expect(page.locator('#upgrade-bar')).toBeHidden();
  expect(errors).toEqual([]);
});

test('a release lookup failure identifies DNS and clears on recheck', async ({page})=>{
  const {model}=await fixture(page);
  model.version='5.1.1';
  model.release={status:'offline',latest:null,network:{stage:'release',reason:'dns',attempts:3}};
  await page.goto('/');
  await page.selectOption('#language-select','zh-Hans');
  await page.locator('#build-version').click();
  await expect(page.locator('#release-advice')).toContainText('无法解析域名');
  await page.selectOption('#language-select','en');
  await expect(page.locator('#release-advice')).toContainText('Could not resolve');
  model.release={status:'current',latest:model.version};
  await page.locator('#check-updates').click();
  await expect(page.locator('#release-advice')).not.toContainText('Could not resolve');
  await expect(page.locator('#update-download')).toBeHidden();
});

test.describe('home screen guide',()=>{
  const key='cuckoocue.homeScreen.until';
  const safari='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1';
  const chrome='Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0.0.0 Mobile Safari/537.36';
  const phone=async(page,ua)=>page.addInitScript(value=>{
    Object.defineProperty(navigator,'userAgent',{value});
  },ua);
  async function login(page){
    await page.locator('#auth-username').fill('family');
    await page.locator('#auth-password').fill('a household passphrase');
    await page.locator('#auth-submit').click();
    await expect(page.locator('#workspace')).toBeVisible();
  }
  test('starts after login and expires exactly 72 hours later even across sessions',async({page})=>{
    await phone(page,safari);
    const {errors}=await fixture(page,{authenticated:false,planManagement:true});
    await page.clock.install({time:new Date('2026-01-01T12:00:00Z')});
    await page.clock.pauseAt(new Date('2026-01-01T12:01:00Z'));
    await page.goto('/');
    await expect(page.locator('#auth-form')).toBeVisible();
    const expiry=()=>page.evaluate(k=>localStorage.getItem(k),key);
    expect(await expiry()).toBeNull();
    await page.clock.fastForward(3600000);
    await login(page);
    const tip=page.locator('#home-screen-tip');
    await expect(tip).toBeVisible();
    const end=await expiry();
    expect(Number(end)).toBe(Date.parse('2026-01-04T13:01:00Z'));
    await page.clock.fastForward(24*3600000);
    await page.locator('#logout').click();
    await expect(page.locator('#auth-form')).toBeVisible();
    await login(page);
    expect(await expiry()).toBe(end);
    await expect(tip).toBeVisible();
    await page.clock.fastForward(24*3600000);
    await page.reload();
    await expect(tip).toBeVisible();
    await page.clock.fastForward(24*3600000-1);
    await expect(tip).toBeVisible();
    await page.clock.fastForward(1);
    await expect(tip).toHaveCount(0);
    await page.reload();
    await expect(page.locator('#home-screen-link')).toBeVisible();
    await expect(tip).toHaveCount(0);
    await page.locator('#home-screen-link').click();
    await expect(page.locator('#home-screen-guide')).toBeVisible();
    expect(errors).toEqual([]);
  });

  for(const [name,ua] of [['ios',safari],['android',chrome]]){
    test(name+' bilingual steps, dismissal and permanent footer',async({page},info)=>{
      await phone(page,ua);
      const {model,errors}=await fixture(page,{planManagement:true});
      model.version='5.1.1';
      model.release={status:'current',latest:model.version};
      const item=plan('plan_3');
      Object.assign(item.config,{name:'Tree House Stories',cover_illustration:4,enabled:true,group_rounds:1,player_id:'living'});
      Object.assign(item.progress,{track_count:13,track_index:5});
      item.session=null;item.playback_state='Ready';item.actions=['play'];
      item.next_run='2030-01-07T10:00:00Z';
      model.extraPlayers=[{player_id:'living',name:'Living Room',protocol:'AirPlay',available:true}];
      model.plans=[item];
      await page.clock.setFixedTime(new Date('2030-01-07T03:00:00Z'));
      await page.goto('/');
      const tip=page.locator('#home-screen-tip'),link=page.locator('#home-screen-link');
      const sheet=page.locator('#home-screen-guide'), open=tip.locator('[data-home-screen=open]');
      await expect(page.locator('.next-session + #home-screen-tip + .collection-title')).toBeVisible();
      await expect(page.locator('#home-screen-tip img')).toHaveJSProperty('complete',true);
      await expect(page.locator('.plan-tile [data-plan-action=play]')).toBeEnabled();
      const shots=process.env.HOME_SCREEN_SHOTS && info.project.name==='mobile-light';
      for(const lang of ['en','zh-Hans']){
        const zh=lang==='zh-Hans';
        await page.selectOption('#language-select',lang);
        await expect(open).toHaveText(zh?'查看添加方法':'Show me how');
        await expect(link).toHaveText(zh?'添加到主屏幕':'Add to Home Screen');
        if(shots && name==='ios'){
          await page.evaluate(()=>window.scrollTo(0,0));
          await page.screenshot({fullPage:true,path:process.env.HOME_SCREEN_SHOTS+'/'+lang+'-home.png'});
        }
        await open.click();
        await expect(sheet).toBeVisible();
        await expect(sheet.locator('li')).toHaveCount(3);
        await expect(sheet.locator('small')).toHaveText(name==='ios'?'iOS · Safari':'Android · Chrome');
        await expect(sheet).toContainText(name==='ios'?(zh?'作为网页 App 打开':'Open as Web App'):(zh?'创建快捷方式':'Create shortcut'));
        await expect(sheet.locator('img').first()).toHaveJSProperty('naturalWidth',180);
        expect(await sheet.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
        if(shots)await sheet.screenshot({path:process.env.HOME_SCREEN_SHOTS+'/'+lang+'-'+name+'.png'});
        await sheet.locator('footer button').click();
        await expect(tip).toBeVisible();
      }
      await page.locator('#home-theme').selectOption('leaf');
      await open.click();
      expect(await sheet.evaluate(el=>getComputedStyle(el).backgroundColor===getComputedStyle(document.querySelector('.topbar')).backgroundColor)).toBe(true);
      await page.keyboard.press('Escape');
      await expect(sheet).toBeHidden();
      await tip.getByRole('button',{name:'暂时不用'}).click();
      await expect(tip).toHaveCount(0);
      await page.reload();
      await expect(link).toBeVisible();await expect(tip).toHaveCount(0);
      await page.locator('#logout').click();
      await expect(page.locator('#auth-form')).toBeVisible();
      await login(page);
      await expect(page.locator('.plan-tile')).toBeVisible();await expect(tip).toHaveCount(0);
      await page.locator('.plan-tile a[href="#plan_3"]').first().click();
      await link.click();
      await expect(sheet).toBeVisible();
      await sheet.locator('summary').click();
      await sheet.locator('[data-home-screen=other]').click();
      await expect(sheet.locator('input')).toHaveValue(new URL('/',page.url()).href);
      await sheet.locator('header button').click();
      await expect(sheet).toBeHidden();
      expect(model.requests.filter(r=>r.path.startsWith('/api/'))).toEqual([]);
      expect(errors).toEqual([]);
    });
  }

  test('in-app browser only copies the origin and can open the steps',async({page})=>{
    await phone(page,safari+' MicroMessenger/8.0');
    await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async s=>{window.copied=s;}}}));
    await fixture(page,{planManagement:true});
    await page.goto('/?from=private#plan_1');
    await expect(page.locator('#home-screen-tip')).toHaveCount(0);
    await page.locator('#home-screen-link').click();
    const sheet=page.locator('#home-screen-guide');
    await expect(sheet).toContainText('Open in Safari');
    await sheet.locator('[data-home-screen=copy]').click();
    await expect(sheet).toContainText('Link copied');
    expect(await page.evaluate(()=>window.copied)).toBe(new URL('/',page.url()).href);
    await sheet.locator('[data-home-screen=steps]').click();
    await expect(sheet.locator('li')).toHaveCount(3);
  });

  test('dismissal in one tab hides the tip in other tabs',async({page,context})=>{
    await context.addInitScript(value=>Object.defineProperty(navigator,'userAgent',{value}),chrome);
    await fixture(page,{planManagement:true});
    const second=await context.newPage();
    await Promise.all([page.goto('/'),second.goto('/')]);
    await expect(page.locator('#home-screen-tip')).toBeVisible();
    await expect(second.locator('#home-screen-tip')).toBeVisible();
    await page.getByRole('button',{name:'Not now'}).click();
    await expect(second.locator('#home-screen-tip')).toHaveCount(0);
    await expect(second.locator('#home-screen-link')).toBeVisible();
    await second.close();
  });

  for(const mode of ['desktop','ios app','android app','storage blocked']){
    test(mode+' does not prompt',async({page})=>{
      if(mode!=='desktop')await phone(page,mode==='ios app'?safari:chrome);
      await page.addInitScript(m=>{
        if(m==='ios app')Object.defineProperty(navigator,'standalone',{value:true});
        if(m==='android app'){
          const media=window.matchMedia.bind(window);
          window.matchMedia=query=>media(query==='(display-mode: standalone)'?'all':query);
        }
        if(m==='storage blocked')Object.defineProperty(window,'localStorage',{get(){throw new Error('blocked')}});
      },mode);
      const {errors}=await fixture(page,{planManagement:true});
      await page.goto('/');
      await expect(page.locator('.plan-tile').first()).toBeVisible();
      await expect(page.locator('#home-screen-tip')).toHaveCount(0);
      if(mode==='storage blocked'){
        await page.locator('#home-screen-link').click();
        await expect(page.locator('#home-screen-guide')).toBeVisible();
      }else{
        await expect(page.locator('#home-screen-link')).toBeHidden();
        expect(await page.evaluate(k=>localStorage.getItem(k),key)).toBeNull();
      }
      expect(errors).toEqual([]);
    });
  }
});

test('now playing links the cover and title to the live plan without changing order or playback', async ({page},info)=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  await page.clock.setFixedTime(new Date('2026-12-30T10:13:18Z'));
  const [next,live]=model.plans;
  model.plans=[next,live];
  model.extraPlayers=[{player_id:'room',name:'Living Room',available:true,enabled:true,protocol:'AirPlay'}];
  for(const item of model.plans){
    Object.assign(item.config,{name:item===live?'Numberblocks 6':'Tree House Stories',
      enabled:true,player_id:'room',cover_illustration:item===live?9:4,track_repeats:1,group_rounds:1});
    item.player.player_id='room';
    item.draft=structuredClone(item.config);
    item.session.config=structuredClone(item.config);
  }
  Object.assign(next,{next_run:'2026-12-30T19:30:00+08:00',playback_state:'Ready',actions:['play'],session:null});
  Object.assign(next.progress,{track_count:13,track_index:5});
  Object.assign(live,{next_run:'2026-12-31T18:00:00+08:00',playback_state:'Playing',playback_confirmed:true,actions:['pause','skip_today']});
  Object.assign(live.progress,{track_name:'Can We Have Our Ball Back?',track_count:15,track_index:4});
  Object.assign(live.session,{kind:'scheduled',status:'playing',remaining_seconds:1001.8});
  await page.goto('/?language=en#plans');
  const hero=page.locator('.now-playing'),link=hero.locator('.playing-link'),tile=page.locator('.current-playback');
  await expect(link).toHaveAttribute('href','#plan_2');
  await expect(link).toContainText('Living Room');
  await expect(link).toContainText('Can We Have Our Ball Back?');
  await expect(link).toContainText('Session remaining 16:42');
  await expect(link.locator('cq-plan-cover img')).toHaveAttribute('src','/static/plan-covers/9.jpg');
  await expect(hero.locator('.next-compact')).toHaveAttribute('href','#plan_1');
  await expect(hero.locator('.next-compact')).toContainText('19:30');
  await expect(page.locator('.plan-tile h3')).toHaveText(['Tree House Stories','Numberblocks 6']);
  await expect(tile.locator('.playing-badge')).toHaveText('Now playing');
  await expect(tile).toContainText('16:42');
  await expect(page.locator('.next-session')).toHaveCount(0);
  await page.emulateMedia({reducedMotion:'reduce'});
  await expect(link.locator('.sound-wave i').first()).toHaveCSS('animation-name','none');
  for(const [lang,caption] of [['en','Now playing'],['zh-Hans','正在播放']]){
    await page.locator('#language-select').selectOption(lang);
    await expect(link.locator('.playing-badge')).toHaveText(caption);
    await expect(hero.locator('button')).toHaveText(lang==='en'?'Pause playback':'暂停播放');
    await expect(tile.locator('cq-plan-cover img')).toHaveJSProperty('complete',true);
    if(process.env.CUE_NOW_SHOTS){
      await page.evaluate(()=>Promise.all([...document.querySelectorAll('cq-plan-cover')].map(c=>c.shadowRoot.querySelector('img').decode())));
      await page.locator('#directory').screenshot({path:process.env.CUE_NOW_SHOTS+'/'+info.project.name+'-'+lang+'.png'});
    }
    await link.locator(lang==='en'?'h3':'cq-plan-cover img').click();
    await expect(page).toHaveURL(/#plan_2$/);
    await expect(page.locator('[data-track]')).toHaveText(live.progress.track_name);
    await page.locator('#plans-link').click();
  }
  expect(model.requests.filter(r=>r.path.endsWith('/command'))).toHaveLength(0);
  await link.focus();
  const node=await link.elementHandle();
  live.session.remaining_seconds=1001;
  await expect(link).toContainText('本次剩余 16:41');
  expect(await node.evaluate(el=>el===document.activeElement)).toBe(true);
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/#plan_2$/);
  await page.locator('#plans-link').click();
  await hero.locator('button').click();
  await expect(hero).toHaveCount(0);
  await expect(tile).toHaveCount(0);
  await expect(page.locator('.next-session')).toHaveAttribute('href','#plan_1');
  expect(model.requests.filter(r=>r.path.endsWith('/command')).map(r=>[r.path,r.body])).toEqual([['/api/plans/plan_2/command',{action:'pause'}]]);
  expect(errors).toEqual([]);
});

test('now playing distinguishes startup, manual play on a paused plan, a plan switch and idle', async ({page})=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const [first,second,third]=model.plans;
  first.config.enabled=true;
  Object.assign(third,{playback_state:'Playing',playback_confirmed:false,actions:['pause']});
  third.config.name='A <b>test</b> '+'Z'.repeat(46);
  third.progress.track_name='<svg onload=bad()> '+'x'.repeat(100);
  await page.setViewportSize({width:320,height:800});
  await page.goto('/?language=en#plans');
  const hero=page.locator('.now-playing'),link=hero.locator('.playing-link'),tile=page.locator('.current-playback');
  await expect(link.locator('.playing-badge')).toHaveText('Starting playback…');
  await expect(hero.locator('.sound-wave')).toHaveCount(0);
  third.playback_confirmed=true;
  await expect(link.locator('.playing-badge')).toHaveText('Now playing');
  await expect(link).toContainText(third.progress.track_name);
  await expect(link.locator('h3 b,svg[onload]')).toHaveCount(0);
  await expect(tile).toContainText('Plan paused');
  await expect(tile).toContainText('Now playing');
  await expect(hero.locator('.next-compact')).toHaveCount(0);
  for(const theme of ['leaf','marigold','terra']){
    await page.locator('#home-theme').selectOption(theme);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  }
  Object.assign(third,{playback_state:'Paused',actions:['play']});
  Object.assign(second,{playback_state:'Playing',playback_confirmed:true,actions:['pause']});
  await expect(link).toHaveAttribute('href','#plan_2');
  await expect(tile.locator('h3')).toHaveText('Reading time');
  second.progress.track_name='Story B';
  await expect(link).toContainText('Story B');
  second.playback_state='Paused';
  second.playback_transition={action:'pause',phase:'pending'};
  await expect(hero.locator('button')).toBeDisabled();
  await expect(link.locator('.playing-badge')).toHaveText('Pausing…');
  second.playback_transition.phase='unconfirmed';
  await expect(hero.locator('button')).toHaveText('Check pause again');
  await expect(link.locator('.playing-badge')).toHaveText('Pause unconfirmed');
  delete second.playback_transition;
  second.playback_state='Session ended';
  await expect(hero).toHaveCount(0);
  await expect(page.locator('.next-session,.current-playback')).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('audio engine phases follow language on the directory and detail screens', async ({page}, info)=>{
  const {model,errors}=await fixture(page,{planManagement:true});
  const current=plan('plan_3');
  model.plans=[current];
  Object.assign(current,{audio_phase:'intro',can_select_track:false,playback_state:'Playing',playback_confirmed:true,
    actions:['pause','skip_today']});
  current.config.enabled=true;
  model.extraPlayers=[{player_id:"room",name:"Living Room",protocol:"AirPlay",available:true,enabled:true}];
  for (const obj of [current.config,current.draft,current.session.config,current.player]) obj.player_id="room";
  current.session.status='playing';
  current.seek.available=false;
  await page.goto('/');
  const tile=page.locator('.plan-tile');
  await expect(tile.getByRole('status')).toHaveText('Opening message');
  await tile.getByRole('link',{name:'Details'}).click();
  const status=page.locator('[data-play-state]');
  await expect(status).toHaveText('Opening message');
  await expect(page.locator('[data-seek]')).toBeDisabled();
  await expect(page.locator('[data-choose-track]')).toBeDisabled();
  current.audio_phase='fade';
  current.progress.position=27;
  current.session.remaining_seconds=3;
  await expect(status).toHaveText('Fading out…');
  await page.locator('#language-select').selectOption('zh-Hans');
  await expect(status).toHaveText('正在淡出…');
  if (process.env.CUE_AUDIO_SHOTS) {
    await page.locator('[data-play-state]').scrollIntoViewIfNeeded();
    await page.screenshot({path:process.env.CUE_AUDIO_SHOTS+'/'+info.project.name+'-zh.png'});
    await page.locator('.audio-pane').screenshot({path:process.env.CUE_AUDIO_SHOTS+'/'+info.project.name+'-zh-panel.png'});
  }
  current.audio_phase='outro';
  current.session.remaining_seconds=0;
  await expect(status).toHaveText('结束提示');
  await expect(page.locator('[data-pause]')).toBeEnabled();
  await page.locator('#language-select').selectOption('en');
  await expect(status).toHaveText('Closing message');
  if (process.env.CUE_AUDIO_SHOTS) {
    await page.screenshot({path:process.env.CUE_AUDIO_SHOTS+'/'+info.project.name+'-en.png'});
    await page.locator('.audio-pane').screenshot({path:process.env.CUE_AUDIO_SHOTS+'/'+info.project.name+'-en-panel.png'});
  }
  current.can_select_track=true;
  current.audio_phase='standard';
  await expect(status).toHaveText('Standard playback');
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
  expect(errors).toEqual([]);
});
