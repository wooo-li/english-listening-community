import {test,expect} from '@playwright/test';
import fs from 'node:fs';
const read=path=>fs.readFileSync(new URL('../../'+path,import.meta.url));
const track=(id,name)=>({uri:'library://track/'+id,name,duration:60,available:true,aliases:['library://track/'+id],album:'Family English'});
const audio=[track(1,'Good morning'),track(2,'Hello sunshine'),track(3,'A little adventure')];
async function setup(context){
 const detail={uri:'library://playlist/1',name:'Family stories',tracks:[audio[0]],editable:true,rename:true,deletable:true,source:'builtin',used_by:[],revision:'r1',audio_only:true};
 const state={detail,writes:[],fail:false,errors:[]};
 context.on('page',p=>p.on('pageerror',e=>state.errors.push(e.message)));
 await context.route('**/*',async route=>{const request=route.request(),path=new URL(request.url()).pathname,reply=(body,status=200)=>route.fulfill({json:body,status});
  if(path==='/library')return route.fulfill({contentType:'text/html',body:read('listening/static/library.html')});
  if(path.startsWith('/static/'))return route.fulfill({contentType:path.endsWith('.js')?'application/javascript':path.endsWith('.css')?'text/css':'image/svg+xml',body:read('listening/'+path.slice(1))});
  if(path==='/api/library/playlists')return reply([{uri:detail.uri,name:detail.name,editable:detail.editable,source:'builtin',used_by:detail.used_by}]);
  if(path==='/api/library/playlist')return reply(detail);
  if(path==='/api/library/audio')return reply({items:audio,more:false});
  if(path==='/api/library/save'){const body=request.postDataJSON();state.writes.push(body);if(state.fail)return reply({library_error:state.fail===true?'ma_unavailable':state.fail},state.fail===true?503:409);detail.name=body.name;detail.tracks=body.tracks.map(x=>audio.find(a=>a.uri===x.uri)||{name:'Uploaded',duration:2,uri:'library://track/new',aliases:[]});return reply(detail);}
  if(path==='/api/library/delete'){state.writes.push(request.postDataJSON());return reply({deleted:true});}
  if(path==='/api/uploads')return reply({id:'a'.repeat(32),tracks:[{id:'one',filename:'a.wav',name:'Upload one',album:'Disc',duration:3},{id:'two',filename:'b.wav',name:'Upload two',album:'Disc',duration:4}],errors:[]});
  if(path==='/api/plans')return reply([{id:'plan_2',config:{name:'Evening'}}]);
  if(path==='/api/plans/plan_2/draft'){state.writes.push(request.postDataJSON());return reply({id:'plan_2'});}
  return route.fulfill({status:200,body:'Control fixture'});
 });return state;
}
async function edit(page){await page.goto('/library');await page.getByRole('button',{name:/Family stories/}).click();await page.getByRole('button',{name:'Edit playlist',exact:true}).click();}

test('single Library view, edit and reuse multiple existing tracks in either language',async({page,context})=>{
 const state=await setup(context);await edit(page);
 await expect(page.getByRole('tab')).toHaveCount(0);
 await page.getByRole('button',{name:'Choose existing audio',exact:true}).click();
 const checks=page.locator('#picker input[type=checkbox]');await expect(checks).toHaveCount(3);await expect(checks.nth(0)).toBeDisabled();
 await checks.nth(1).check();await checks.nth(2).check();
 await page.getByRole('button',{name:'Add selected audio'}).click();
 await expect(page.locator('#track-list .track')).toHaveCount(3);
 await page.locator('#language').selectOption('zh-Hans');
 await expect(page.locator('#playlist-name')).toHaveValue('Family stories');
 await page.locator('[data-action=up]').nth(2).click();
 await expect(page.locator('#track-list .track strong').nth(1)).toHaveText('A little adventure');
 await page.locator('[data-action=remove]').nth(0).click();
 await page.getByRole('button',{name:'保存',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Family stories'})).toBeVisible();
 expect(state.writes[0].tracks).toEqual([{uri:audio[2].uri},{uri:audio[1].uri}]);expect(state.errors).toEqual([]);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('multiple independent files feed the new playlist editor and save as one request',async({page,context})=>{
 const state=await setup(context);await page.goto('/library');await page.getByRole('button',{name:'New playlist',exact:true}).click();
 await page.locator('#playlist-name').fill('Uploaded stories');
 await page.locator('#upload-input').setInputFiles([{name:'a.wav',mimeType:'audio/wav',buffer:Buffer.from('fake')},{name:'b.wav',mimeType:'audio/wav',buffer:Buffer.from('fake')}]);
 const review=page.locator('#upload-tags'), rows=review.locator('.tag-row');
 await expect(rows).toHaveCount(2);
 await rows.nth(1).getByRole('checkbox').uncheck();
 await review.getByRole('button',{name:'Use filenames as titles'}).click();
 await expect(rows.first().locator('[data-tag=name]')).toHaveValue('a');
 await review.getByRole('button',{name:'Set album for selected'}).click();
 await review.locator('#batch-album').fill('第一册');
 await review.locator('#apply-album').click();
 await expect(rows.nth(1).locator('[data-tag=album]')).toHaveValue('Disc');
 await rows.nth(1).locator('[data-tag=name]').fill('');
 await expect(review.locator('[data-action=tags-add]')).toBeDisabled();
 await rows.nth(1).locator('[data-tag=name]').fill('Good morning');
 await review.getByRole('button',{name:'Add all 2 to draft'}).click();
 await expect(page.locator('#track-list .track')).toHaveCount(2);
 await page.getByRole('button',{name:'Save',exact:true}).click();
 await expect(page.locator('#feedback')).toHaveText('Playlist saved in Music Assistant.');
 expect(state.writes[0].tracks).toEqual([{upload_id:'a'.repeat(32),track_id:'one',tags:{title:'a',album:'第一册'}},{upload_id:'a'.repeat(32),track_id:'two',tags:{title:'Good morning'}}]);expect(state.errors).toEqual([]);
});

test('unreadable audio keeps the upload and shows localized recovery by the retry button',async({page,context})=>{
 const state=await setup(context);await page.goto('/library');
 await page.getByRole('button',{name:'New playlist',exact:true}).click();
 await page.locator('#playlist-name').fill('New stories');
 await page.locator('#upload-input').setInputFiles({name:'a.wav',mimeType:'audio/wav',buffer:Buffer.from('fake')});
 await page.locator('#upload-tags [data-action=tags-add]').click();
 state.fail='upload_unreadable';
 await page.getByRole('button',{name:'Save',exact:true}).click();
 await expect(page.locator('#feedback')).toContainText('could not read the uploaded audio');
 await expect(page.locator('.footer small')).toContainText('No need to upload again');
 await page.locator('#language').selectOption('zh-Hans');
 await expect(page.locator('#feedback')).toContainText('无法读取上传的音频');
 await expect(page.locator('.footer small')).toContainText('无需重新上传');
 await expect(page.locator('#track-list .track')).toHaveCount(2);
 state.fail=false;await page.getByRole('button',{name:'重试保存'}).click();
 await expect(page.getByRole('heading',{name:'New stories'})).toBeVisible();
 expect(state.writes[1]).toEqual(state.writes[0]);
});

test('a failed save preserves draft and reuses exactly the same operation id',async({page,context})=>{
 const state=await setup(context);await edit(page);await page.locator('#playlist-name').fill('Changed');state.fail=true;
 await page.getByRole('button',{name:'Save',exact:true}).click();await expect(page.locator('#feedback')).toContainText('unavailable');
 await expect(page.locator('#playlist-name')).toHaveValue('Changed');await expect(page.locator('#playlist-name')).toBeDisabled();
 state.fail=false;await page.getByRole('button',{name:'Retry save'}).click();
 await expect(page.getByRole('heading',{name:'Changed'})).toBeVisible();expect(state.writes[1]).toEqual(state.writes[0]);
});

test('deleting a referenced playlist names the plan without offering a destructive confirmation',async({page,context})=>{
 const state=await setup(context);state.detail.used_by=['Bedtime'];await page.goto('/library');await page.getByRole('button',{name:/Family stories/}).click();
 await page.getByRole('button',{name:'Delete playlist',exact:true}).click();
 await expect(page.locator('#confirmation')).toContainText('Bedtime');await expect(page.locator('[data-action=delete-confirm]')).toHaveCount(0);expect(state.writes).toEqual([]);
});

test('delete requires confirmation, and cancel leaves the original list unchanged',async({page,context})=>{
 const state=await setup(context);await edit(page);await page.locator('#playlist-name').fill('Unsaved');
 await page.getByRole('button',{name:'Cancel',exact:true}).click();await page.locator('[data-action=discard]').click();
 await expect(page.getByRole('heading',{name:'Family stories'})).toBeVisible();expect(state.writes).toEqual([]);
 await page.getByRole('button',{name:'Delete playlist',exact:true}).click();await page.locator('[data-action=confirm-close]').click();expect(state.writes).toEqual([]);
 await page.getByRole('button',{name:'Delete playlist',exact:true}).click();await page.locator('[data-action=delete-confirm]').click();await expect(page.locator('#feedback')).toContainText('Audio files were kept');expect(state.writes).toHaveLength(1);
});

test('locale switch from another tab preserves name draft and picker selections',async({page,context})=>{
 const state=await setup(context);await edit(page);await page.locator('#playlist-name').fill('My 中文');
 await page.getByRole('button',{name:'Choose existing audio',exact:true}).click();await page.locator('#picker input[type=checkbox]').nth(1).check();
 const other=await context.newPage();await other.goto('/library');await other.locator('#language').selectOption('zh-Hans');
 await expect(page.locator('#picker-title')).toHaveText('选择已有音频');await expect(page.locator('#picker input[type=checkbox]').nth(1)).toBeChecked();
 await page.getByRole('button',{name:'添加所选音频'}).click();await expect(page.locator('#playlist-name')).toHaveValue('My 中文');expect(state.writes).toEqual([]);
});

test('selecting a plan writes a draft and navigates to the chosen plan for review',async({page,context})=>{
 const state=await setup(context);await page.goto('/library');await page.getByRole('button',{name:/Family stories/}).click();await page.getByRole('button',{name:'Use in a plan'}).click();
 await page.getByRole('button',{name:'Continue to plan'}).click();await expect(page).toHaveURL(/\?edit=1#plan_2$/);
 expect(state.writes).toEqual([{path:'playlist_uri',value:'library://playlist/1'}]);
});

test('playlist details support Back, Forward, reload and direct entry', async ({page, context}) => {
  await setup(context);
  await page.goto('/#plan_1');
  await page.goto('/library?language=en');
  const listURL = page.url();
  const playlist = page.getByRole('button', {name: /Family stories/});
  await playlist.click();
  const heading = page.getByRole('heading', {name: 'Family stories'});
  await expect(heading).toBeVisible();
  const detailURL = page.url();
  await page.goBack();
  await expect(page).toHaveURL(listURL);
  await expect(playlist).toBeVisible();
  await page.goForward();
  await page.reload();
  await expect(heading).toBeVisible();
  await page.locator('[data-action=back]').click();
  await expect(page).toHaveURL(listURL);
  await page.goBack();
  await expect(page).toHaveURL(/#plan_1$/);

  const tab = await context.newPage();
  await tab.goto(detailURL);
  await tab.locator('[data-action=back]').click();
  await expect(tab).toHaveURL(listURL);
  await expect(tab.getByRole('button', {name: /Family stories/})).toBeVisible();
});

test('inline tags use the selected rows, follow reorder, and commit only on playlist save', async ({page,context}) => {
 const state = await setup(context);
 state.detail.tracks = audio.map((row,i)=>i===2?row:{...row, tags_uri:'files://track/'+i, filename:'Lesson '+(i+1)+'.part.mp3',tag_revision:'v'+i});
 await edit(page);
 const rows=page.locator('#track-list .tag-row');
 await expect(rows).toHaveCount(2);
 await rows.first().locator('[data-tag=name]').fill('Discard this');
 await page.locator('[data-action=cancel]').click();
 await page.locator('[data-action=discard]').click();
 await expect(rows).toHaveCount(0);
 expect(state.writes).toHaveLength(0);
 await page.locator('[data-action=edit]').click();
 await expect(rows.first().locator('[data-tag=name]')).toHaveValue('Good morning');
 await rows.nth(1).getByRole('checkbox').uncheck();
 await page.getByRole('button',{name:'Use filenames as titles'}).click();
 await page.getByRole('button',{name:'Set album for selected'}).click();
 await page.locator('#draft-batch-album').fill('第一册');
 await page.locator('#draft-apply-album').click();
 await expect(rows.nth(1).locator('[data-tag=album]')).toHaveValue('Family English');
 await rows.nth(1).locator('[data-tag=name]').fill('');
 await expect(page.locator('[data-action=save]')).toBeDisabled();
 await rows.nth(1).locator('[data-tag=name]').fill('Second');
 await rows.nth(1).locator('[data-action=up]').click();
 await expect(rows.first().locator('[data-tag=name]')).toHaveValue('Second');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.locator('[data-action=save]').click();
 await expect(page.locator('[data-action=edit]')).toBeVisible();
 expect(state.writes[0].tracks).toEqual([
   {uri:audio[1].uri,tag_revision:'v1',tags:{title:'Second'}},
   {uri:audio[0].uri,tag_revision:'v0',tags:{title:'Lesson 1.part',album:'第一册'}},
   {uri:audio[2].uri}
 ]);
 expect(state.errors).toEqual([]);
});

test('card and detail share the first-track cover and keep a note when a book image fails', async ({page,context})=>{
 const {detail}=await setup(context);
 let missing=false;
 await page.route('**/api/library/cover?*', route=>{
   expect(new URL(route.request().url()).searchParams.get('uri')).toBe(detail.uri);
   return missing ? route.fulfill({status:404,body:''})
     : route.fulfill({contentType:'image/png',body:read('listening/static/icons/icon-192.png')});
 });
 await page.goto('/library');
 const card=page.locator('[data-action=detail]');
 await expect(card.getByRole('img',{name:'Album cover of the first track'})).toBeVisible();
 await card.click();
 // The list and detail documents both have #language. Wait for the detail
 // cover before switching languages so the action targets the new page.
 const hero=page.locator('.cover-heading');
 await expect(hero.getByRole('img',{name:'Album cover of the first track'})).toBeVisible();
 await page.locator('#language').selectOption('zh-Hans');
 await expect(hero.getByRole('img',{name:'首曲专辑封面'})).toBeVisible();
 missing=true;
 await page.reload();
 await expect(hero.locator('.playlist-cover svg')).toBeVisible();
 await expect.poll(()=>hero.locator('.playlist-cover img').evaluate(img=>img.complete && img.naturalWidth===0)).toBe(true);
 await expect(hero.getByRole('img')).toHaveCount(0);
});

test('creation filter combines with search and remembers the choice on reload', async ({page,context})=>{
 await setup(context);
 const row={uri:'library://playlist/1',source:'builtin',used_by:[],editable:true};
 await page.route('**/api/library/playlists',r=>r.fulfill({json:[
   {...row,name:'Morning stories',created_by_listening:true},
   {...row,uri:'library://playlist/2',name:'Morning radio',created_by_listening:false}
 ]}));
 await page.goto('/library');
 const cards=page.locator('[data-action=detail]');
 const box=page.getByRole('checkbox',{name:'Only show playlists created in CuckooCue'});
 await expect(box).not.toBeChecked();await expect(cards).toHaveCount(2);
 await box.check();await expect(cards).toHaveCount(1);await expect(cards).toContainText('Morning stories');
 await page.reload();await expect(box).toBeChecked();
 await page.locator('#search-lists').fill('radio');await expect(cards).toHaveCount(0);
 await page.locator('#language').selectOption('zh-Hans');
 await page.getByRole('checkbox',{name:'只显示布谷铃创建的播放列表'}).uncheck();
 await expect(cards).toHaveCount(1);await expect(cards).toContainText('Morning radio');
});


test('Library keeps the main navigation and theme throughout playlist editing', async ({page,context})=>{
 await setup(context);
 await page.addInitScript(()=>{if(!localStorage.getItem('cuckoocue.theme')) localStorage.setItem('cuckoocue.theme','leaf');});
 await page.goto('/library?language=en');
 const nav=page.getByRole('navigation');
 await expect(nav.getByRole('link')).toHaveCount(4);
 await expect(nav.locator('[aria-current=page]')).toHaveText('Library');
 await expect(page.locator('html')).toHaveAttribute('data-theme','leaf');
 const columns=await page.locator('.playlist-grid').evaluate(grid=>getComputedStyle(grid).gridTemplateColumns.split(' ').length);
 expect(columns).toBe(page.viewportSize().width<600?1:3);
 await page.locator('#theme').selectOption('marigold');
 await page.getByRole('button',{name:/Family stories/}).click();
 await expect(page.locator('.detail-heading')).toBeVisible();
 await page.getByRole('button',{name:'Edit playlist',exact:true}).click();
 await page.locator('#language').selectOption('zh-Hans');
 await expect(nav.getByRole('link')).toHaveText(['我的计划','音频库','历史计划','熏听历史']);
 await expect(nav.getByRole('link',{name:'熏听历史'})).toHaveAttribute('href','/#history');
 await expect(page.locator('html')).toHaveAttribute('data-theme','marigold');
 await expect(page.locator('#playlist-name')).toHaveValue('Family stories');
});
