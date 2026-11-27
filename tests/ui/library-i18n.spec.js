import {test, expect} from '@playwright/test';

const jobId='0123456789abcdef0123456789abcdef';
const preview={id:jobId,title:'Original collection',status:'preview',tracks:[
  {id:'a',name:'Story A',filename:'01 story.mp3',duration:12},
  {id:'b',name:'Story B',filename:'02 story.mp3',duration:15},
],ignored_count:1,errors:[],message:'Review the collection before importing.'};

async function setup({page,context}, {language='en',seed=false,respond=true}={}) {
  const errors=[];
  context.on('page',child=>child.on('pageerror',error=>errors.push(error.message)));
  await page.goto('/tests/ui/library-opener.html');
  await page.evaluate(({language,respond})=>{window.haLanguage=language;window.respondToLocaleRequests=respond;},{language,respond});
  const origin=new URL(page.url()).origin;
  await context.route('**/api/context',route=>route.fulfill({json:{ha_url:origin+'/lovelace/listening',public_url:origin}}));
  await context.route('**/api/plans',route=>route.fulfill({json:[{id:'plan_1',config:{name:'Family Plan'}}]}));
  await context.route('**/api/playlists',route=>route.fulfill({json:[{name:'Everyday English',uri:'library://playlist/first'}]}));
  await context.route('**/api/playlist-tracks?*',route=>route.fulfill({json:preview.tracks}));
  await context.route('**/api/imports/'+jobId,route=>route.fulfill({json:preview}));
  if (seed) await context.addInitScript(({jobId})=>localStorage.setItem('englishListeningPendingImport',JSON.stringify({id:jobId,order:['b','a'],title:'My unsaved title'})),{jobId});
  const popupPromise=page.waitForEvent('popup');
  await page.evaluate(language=>window.open('/listening/static/import.html?language='+encodeURIComponent(language),'library-test'),language);
  const library=await popupPromise;
  await expect(library.locator('#target-plan')).toHaveValue('plan_1');
  await expect.poll(()=>page.evaluate(()=>window.localeRequests)).toBeGreaterThan(0);
  return {library,origin,errors};
}

async function changeLanguage(opener, language) {
  await opener.evaluate(language=>{window.haLanguage=language;const target=window.open('','library-test');target.postMessage({type:'english-listening:locale',language},location.origin);},language);
}

test('Library follows HA without a language control and keeps selected files and draft focus',async ({page,context})=>{
  const {library,errors}=await setup({page,context},{language:'zh-Hans'});
  await expect(library).toHaveTitle('熏听音频库');
  await expect(library.locator('html')).toHaveAttribute('lang','zh-Hans');
  await expect(library.getByRole('button',{name:'选择文件',exact:true})).toBeVisible();
  await expect(library.locator('[data-language],select[name=language]')).toHaveCount(0);
  await library.locator('#upload-title').fill('My family stories');
  await library.locator('#audio-files').setInputFiles({name:'story.mp3',mimeType:'audio/mpeg',buffer:Buffer.from('test audio')});
  await library.locator('#upload-title').focus();
  await library.evaluate(()=>{window.originalFileInput=document.querySelector('#audio-files');window.originalFile=window.originalFileInput.files[0];});
  await changeLanguage(page,'en');
  await expect(library).toHaveTitle('Listening library');
  await expect(library.locator('#upload-title')).toHaveValue('My family stories');
  await expect(library.locator('#file-summary')).toContainText('1 file');
  await expect(library.locator('#upload-title')).toBeFocused();
  expect(await library.evaluate(()=>window.originalFileInput===document.querySelector('#audio-files')&&window.originalFile===document.querySelector('#audio-files').files[0])).toBe(true);
  await expect(library.locator('#target-plan')).toHaveText('Family Plan');
  expect(errors).toEqual([]);
});

test('Library updates pending preview labels without rebuilding tracks, losing order or title',async ({page,context})=>{
  const {library,errors}=await setup({page,context},{language:'en',seed:true});
  await expect(library.locator('#preview-title')).toHaveValue('My unsaved title');
  await expect(library.locator('#preview-tracks .track-name')).toHaveText(['Story B','Story A']);
  await library.locator('#preview-title').fill('A newer unsaved title');
  await library.locator('#preview-tracks button').nth(1).focus();
  await library.evaluate(()=>window.originalTrackButton=document.querySelectorAll('#preview-tracks button')[1]);
  await changeLanguage(page,'zh-Hans');
  await expect(library.locator('#preview-title')).toHaveValue('A newer unsaved title');
  await expect(library.locator('#preview-tracks .track-name')).toHaveText(['Story B','Story A']);
  await expect(library.locator('#preview-summary')).toContainText('2 段音频');
  await expect(library.locator('#preview-errors')).toContainText('已跳过 1 个');
  await expect(library.locator('#preview-tracks button').first()).toHaveAttribute('aria-label','将 Story B 上移');
  expect(await library.evaluate(()=>window.originalTrackButton===document.querySelectorAll('#preview-tracks button')[1])).toBe(true);
  await expect(library.locator('#preview-tracks button').nth(1)).toBeFocused();
  expect(errors).toEqual([]);
});

test('Library ignores messages from wrong origin or source and falls back to English',async ({page,context})=>{
  const {library,origin,errors}=await setup({page,context},{language:'fr',respond:false});
  await expect(library.locator('html')).toHaveAttribute('lang','en');
  await library.evaluate(origin=>{
    window.dispatchEvent(new MessageEvent('message',{source:window.opener,origin:'https://untrusted.invalid',data:{type:'english-listening:locale',language:'zh-Hans'}}));
    window.dispatchEvent(new MessageEvent('message',{source:window,origin,data:{type:'english-listening:locale',language:'zh-Hans'}}));
    window.dispatchEvent(new MessageEvent('message',{source:window.opener,origin,data:{type:'english-listening:locale',language:'de'}}));
  },origin);
  await expect(library.locator('html')).toHaveAttribute('lang','en');
  await library.evaluate(origin=>window.dispatchEvent(new MessageEvent('message',{source:window.opener,origin,data:{type:'english-listening:locale',language:'zh-Hans'}})),origin);
  await expect(library.locator('html')).toHaveAttribute('lang','zh-Hans');
  expect(errors).toEqual([]);
});

test('Library re-translates service errors and selected playlist counts while keeping content names',async ({page,context})=>{
  const {library,errors}=await setup({page,context});
  await library.locator('#tab-existing').click();
  await library.getByRole('button',{name:'Everyday English',exact:true}).click();
  await expect(library.locator('#selection-count')).toHaveText('2 audio files');
  await context.route('**/api/plans/plan_1/draft',route=>route.fulfill({status:409,json:{error:'The plan changed elsewhere.',error_message:{code:'conflict',params:{},fallback:'The plan changed elsewhere.',translations:{'zh-Hans':'计划已在其他页面修改。'}}}}));
  await library.locator('#assign-button').click();
  await expect(library.locator('#assign-message')).toHaveText('The plan changed elsewhere.');
  await changeLanguage(page,'zh-Hans');
  await expect(library.locator('#assign-message')).toHaveText('计划已在其他页面修改。');
  await expect(library.locator('#selection-count')).toHaveText('2 段音频');
  await expect(library.locator('#selection-title')).toHaveText('Everyday English');
  await expect(library.locator('#selection-tracks .track-name')).toHaveText(['Story A','Story B']);
  expect(errors).toEqual([]);
});

test('Library language changes preserve an upload request and do not submit a second upload',async ({page,context})=>{
  const {library,errors}=await setup({page,context});
  let requests=0,release;
  const hold=new Promise(resolve=>release=resolve);
  await context.route('**/api/uploads',async route=>{requests++;await hold;await route.fulfill({json:preview});});
  await library.locator('#upload-title').fill('Upload in progress');
  await library.locator('#audio-files').setInputFiles({name:'story.mp3',mimeType:'audio/mpeg',buffer:Buffer.from('test audio')});
  await library.locator('#upload-button').click();
  await expect.poll(()=>requests).toBe(1);
  await expect(library.locator('#upload-button')).toBeDisabled();
  await changeLanguage(page,'zh-Hans');
  await expect(library.locator('#upload-button')).toHaveText('上传并预览');
  await expect(library.locator('#upload-button')).toBeDisabled();
  await expect(library.locator('#upload-message')).toContainText('上传');
  expect(requests).toBe(1);
  release();
  await expect(library.locator('#preview-panel')).toBeVisible();
  await expect(library.locator('#preview-summary')).toContainText('2 段音频');
  expect(errors).toEqual([]);
});
