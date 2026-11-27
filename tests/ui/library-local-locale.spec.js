import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const asset=path=>readFileSync(new URL('../../'+path,import.meta.url),'utf8');
const jobId='0123456789abcdef0123456789abcdef';
const preview={id:jobId,title:'Original collection',status:'preview',tracks:[
  {id:'a',name:'Story A',filename:'01 story.mp3',duration:12},
  {id:'b',name:'Story B',filename:'02 story.mp3',duration:15},
],ignored_count:1,errors:[],message:'Review the collection before importing.'};

async function setup(context,{preference,seed=false,blockedStorage=false}={}){
  const state={errors:[],uploads:0,writes:[],failAssign:false,uploadWait:null,localeRequests:0};
  context.on('page',page=>page.on('pageerror',error=>state.errors.push(error.message)));
  await context.addInitScript(({preference,seed,blockedStorage,jobId})=>{
    if(blockedStorage)Object.defineProperty(window,'localStorage',{configurable:true,get(){throw new DOMException('Fixture storage is disabled','SecurityError');}});
    else if(['http:','https:'].includes(location.protocol)){
      if(preference!==undefined)localStorage.setItem('english-listening.locale',preference);
      if(seed)localStorage.setItem('englishListeningPendingImport',JSON.stringify({id:jobId,order:['b','a'],title:'My unsaved title'}));
    }
  },{preference,seed,blockedStorage,jobId});
  // Complete mock routing prevents contact with MA, HA, a NAS or real speakers.
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname;
    const reply=(json,status=200)=>route.fulfill({status,json});
    if(path==='/library')return route.fulfill({contentType:'text/html',body:asset('listening/static/import.html')});
    if(path==='/static/locale.js'){state.localeRequests++;return route.fulfill({contentType:'application/javascript',body:asset('listening/static/locale.js')});}
    if(path==='/api/context')return reply({auth_mode:'local',control_url:'/',library_url:'/library',timezone:'Asia/Singapore'});
    if(path==='/api/plans')return reply([{id:'plan_1',config:{name:'Family Plan'}}]);
    if(path==='/api/playlists')return reply([{name:'Everyday English',uri:'library://playlist/first'}]);
    if(path==='/api/playlist-tracks')return reply(preview.tracks);
    if(path==='/api/imports/'+jobId)return reply(preview);
    if(path==='/api/uploads'){
      state.uploads++;if(state.uploadWait)await state.uploadWait;return reply(preview);
    }
    if(path==='/api/plans/plan_1/draft'){
      state.writes.push({body:request.postDataJSON(),headers:request.headers()});
      if(state.failAssign)return reply({error:'The plan changed elsewhere.',error_message:{code:'fixture.conflict',fallback:'The plan changed elsewhere.',translations:{'zh-Hans':'计划已在其他页面修改。'}}},409);
      return reply({id:'plan_1'});
    }
    if(path==='/favicon.ico')return route.fulfill({status:204});
    return route.fulfill({status:404,body:'Unknown locale fixture path'});
  });
  return state;
}

test('direct Library entry uses the saved preference and updates owned copy, links and language query',async({page,context})=>{
  const state=await setup(context,{preference:'zh-Hans'});
  await page.goto('/library?language=en');
  const picker=page.locator('#library-language');
  await expect(picker).toHaveValue('zh-Hans');
  await expect(picker).toHaveAttribute('aria-label','语言');
  await expect(page).toHaveTitle('熏听音频库');
  await expect(page.locator('#ha-link')).toHaveText('返回熏听');
  await expect(page.locator('#ha-link')).toHaveAttribute('href',/\?language=zh-Hans$/);
  await expect(page).toHaveURL(/\?language=zh-Hans$/);
  await expect(picker.locator('option[value=auto]')).toHaveText('跟随浏览器');
  await picker.selectOption('en');
  await expect(page).toHaveTitle('Listening library');
  await expect(page.locator('#ha-link')).toHaveText('Back to listening');
  await expect(page.locator('#ha-link')).toHaveAttribute('href',/\?language=en$/);
  expect(await page.evaluate(()=>localStorage.getItem('english-listening.locale'))).toBe('en');
  await picker.selectOption('auto');
  await expect(picker.locator('option[value=auto]')).toHaveText('Automatic');
  expect(await page.evaluate(()=>localStorage.getItem('english-listening.locale'))).toBe(null);
  await expect(page.locator('#target-plan')).toHaveText('Family Plan');
  expect(state.writes).toEqual([]);expect(state.errors).toEqual([]);
});

test('changing another same-origin Library tab preserves local files, draft text and keyboard focus',async({page,context})=>{
  const state=await setup(context);
  await page.goto('/library');
  await expect(page.locator('#library-language')).toBeVisible();
  await page.locator('#upload-title').fill('My family stories');
  await page.locator('#audio-files').setInputFiles({name:'story.mp3',mimeType:'audio/mpeg',buffer:Buffer.from('fixture audio')});
  await page.locator('#upload-title').focus();
  await page.evaluate(()=>{window.keptInput=document.querySelector('#audio-files');window.keptFile=window.keptInput.files[0];window.keptTitle=document.querySelector('#upload-title');});
  const other=await context.newPage();await other.goto('/library');
  await other.locator('#library-language').selectOption('zh-Hans');
  await expect(page).toHaveTitle('熏听音频库');
  await expect(page.locator('#upload-title')).toHaveValue('My family stories');
  await expect(page.locator('#upload-title')).toBeFocused();
  await expect(page.locator('#file-summary')).toContainText('1 个文件');
  expect(await page.evaluate(()=>window.keptInput===document.querySelector('#audio-files')&&window.keptFile===document.querySelector('#audio-files').files[0]&&window.keptTitle===document.querySelector('#upload-title'))).toBe(true);
  expect(state.uploads).toBe(0);expect(state.writes).toEqual([]);expect(state.errors).toEqual([]);
});

test('locale switching keeps an upload in flight and never starts a second upload',async({page,context})=>{
  const state=await setup(context);let release;
  state.uploadWait=new Promise(resolve=>release=resolve);
  await page.goto('/library');
  await page.locator('#upload-title').fill('Upload in progress');
  await page.locator('#audio-files').setInputFiles({name:'story.mp3',mimeType:'audio/mpeg',buffer:Buffer.from('fixture audio')});
  await page.locator('#upload-button').click();
  await expect.poll(()=>state.uploads).toBe(1);
  await page.locator('#library-language').selectOption('zh-Hans');
  await expect(page.locator('#upload-button')).toBeDisabled();
  await expect(page.locator('#upload-message')).toContainText('上传');
  expect(state.uploads).toBe(1);release();
  await expect(page.locator('#preview-panel')).toBeVisible();
  await expect(page.locator('#preview-summary')).toContainText('2 段音频');
  expect(state.uploads).toBe(1);expect(state.errors).toEqual([]);
});

test('locale switching preserves an ordered preview and its pending title and focused button',async({page,context})=>{
  const state=await setup(context,{seed:true});
  await page.goto('/library');
  await expect(page.locator('#preview-title')).toHaveValue('My unsaved title');
  await expect(page.locator('#preview-tracks .track-name')).toHaveText(['Story B','Story A']);
  await page.locator('#preview-title').fill('A newer unsaved title');
  await page.locator('#preview-tracks button').nth(1).focus();
  await page.evaluate(()=>window.keptButton=document.querySelectorAll('#preview-tracks button')[1]);
  const other=await context.newPage();await other.goto('/library');
  await other.locator('#library-language').selectOption('zh-Hans');
  await expect(page.locator('#preview-title')).toHaveValue('A newer unsaved title');
  await expect(page.locator('#preview-tracks .track-name')).toHaveText(['Story B','Story A']);
  await expect(page.locator('#preview-tracks button').nth(1)).toBeFocused();
  await expect(page.locator('#preview-tracks button').first()).toHaveAttribute('aria-label','将 Story B 上移');
  expect(await page.evaluate(()=>window.keptButton===document.querySelectorAll('#preview-tracks button')[1])).toBe(true);
  expect(state.writes).toEqual([]);expect(state.errors).toEqual([]);
});

test('selection status and service errors retranslate while resource names and review plan stay unchanged',async({page,context})=>{
  const state=await setup(context);state.failAssign=true;
  await page.goto('/library');await page.locator('#tab-existing').click();
  await page.getByRole('button',{name:'Everyday English',exact:true}).click();
  await page.locator('#assign-button').click();
  await expect(page.locator('#assign-message')).toHaveText('The plan changed elsewhere.');
  await page.locator('#library-language').selectOption('zh-Hans');
  await expect(page.locator('#assign-message')).toHaveText('计划已在其他页面修改。');
  await expect(page.locator('#selection-title')).toHaveText('Everyday English');
  await expect(page.locator('#selection-tracks .track-name')).toHaveText(['Story A','Story B']);
  state.failAssign=false;await page.locator('#assign-button').click();
  await expect(page.locator('#review-link')).toHaveAttribute('href',/\?language=zh-Hans#plan_1$/);
  await page.locator('#library-language').selectOption('en');
  await expect(page.locator('#assign-message')).toHaveText('Playlist selected. Review the plan and save your changes.');
  await expect(page.locator('#review-link')).toHaveAttribute('href',/\?language=en#plan_1$/);
  expect(state.writes).toHaveLength(2);expect(state.errors).toEqual([]);
});

test('Automatic follows browser changes, and a manual preference stays selected until changed',async({page,context})=>{
  const state=await setup(context);
  await page.goto('/library');
  const picker=page.locator('#library-language');await expect(picker).toHaveValue('auto');
  await page.evaluate(()=>{Object.defineProperty(navigator,'language',{configurable:true,get:()=>window.fixtureLanguage});window.fixtureLanguage='zh-CN';window.dispatchEvent(new Event('languagechange'));});
  await expect(page).toHaveTitle('熏听音频库');
  await picker.selectOption('en');
  await page.evaluate(()=>{window.fixtureLanguage='zh-TW';window.dispatchEvent(new Event('languagechange'));});
  await expect(page).toHaveTitle('Listening library');await expect(picker).toHaveValue('en');
  await picker.selectOption('auto');await expect(page).toHaveTitle('熏听音频库');
  await page.evaluate(()=>{window.fixtureLanguage='fr-FR';window.dispatchEvent(new Event('languagechange'));});
  await expect(page).toHaveTitle('Listening library');
  expect(state.writes).toEqual([]);expect(state.errors).toEqual([]);
});

test('Library remains switchable when browser storage is unavailable',async({page,context})=>{
  const state=await setup(context,{blockedStorage:true});
  await page.goto('/library');const picker=page.locator('#library-language');
  await expect(picker).toHaveValue('auto');await picker.selectOption('zh-Hans');
  await expect(page).toHaveTitle('熏听音频库');await expect(picker).toHaveValue('zh-Hans');
  await picker.selectOption('en');await expect(page).toHaveTitle('Listening library');
  expect(state.writes).toEqual([]);expect(state.errors).toEqual([]);
});
