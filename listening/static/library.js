import {bindThemePicker} from "./theme.js";
import {getLocale, setLocalePreference, subscribeLocale} from './locale.js';
const EN = {
 plans:'My plans',past:'Past plans',history:'Listening history',theme:'Theme',terra:'Terracotta',leaf:'Tea garden',marigold:'Marigold',createdHere:'Created in CuckooCue',
 createdOnly:'Only show playlists created in CuckooCue',noCreated:'No playlists created in CuckooCue yet.',
 cover:"Album cover of the first track",
 sharedAudioInfo:'Saving updates these tags in every playlist that uses the audio.',tag_conflict:'Audio info changed elsewhere. Reopen the playlist editor to review the latest tags.',
 track_not_editable:'This audio file is unavailable for editing.',tag_sync_pending:'The file was updated. Retry saving to sync Music Assistant.',
 reviewUpload:'Review uploaded audio',moreFiles:'Choose more files',allFiles:'Select all',forBulk:'selected for bulk edits',
 filenameTitles:'Use filenames as titles',setAlbum:'Set album for selected',applyTo:'Apply to {n}',addDraft:'Add all {n} to draft',
 titleTag:'Title',albumTag:'Album',originalFile:'Original filename',needTitle:'Enter a title for each track.',
 untaggable:'This file can be added with its original metadata.',tag_write_failed:'Could not write the requested audio tags.',
 upload_already_published:'This upload was already published with different tags. Upload the files again to make new changes.',
 app:'English Listening',title:'Listening library',library:'Library',backControl:'Back to listening',auto:'Automatic',language:'Language',
 new:'New playlist',refresh:'Refresh',searchLists:'Search playlists',shared:'Your Music Assistant playlists, in one place.',
 readOnly:'Read-only',sourceBuiltin:'Music Assistant',sourceFilesystem:'Local files',sourceReadonly:'External or read-only source',
 emptyLists:'No playlists yet. Create one with audio files or existing audio.',noResults:'No matches.',loading:'Loading…',
 back:'All playlists',edit:'Edit playlist',delete:'Delete playlist',use:'Use in a plan',tracks:'tracks',audio:'Audio',duration:'Duration',
 used:'Used by',none:'No audio yet.',name:'Playlist name',upload:'Upload audio files',choose:'Choose existing audio',
 shared_folder_required:'Uploads need a folder shared with Music Assistant. Choose existing audio or reconnect the folder and try again.',
 uploadHint:'Select multiple audio files to add to this playlist. Files are checked before saving.',
 sharedHint:'Changes update this Music Assistant playlist. A listening round already in progress keeps its current audio order.',
 readonlyHint:'This source cannot be edited here. Manage it in Music Assistant.',renameHint:'The name comes from the original playlist filename and cannot be changed here.',
 filesystemHint:'This file playlist accepts audio from the configured local audio folder.',
 remove:'Remove',up:'Move up',down:'Move down',save:'Save',retry:'Retry save',cancel:'Cancel',saving:'Saving and checking Music Assistant…',
 saved:'Playlist saved in Music Assistant.',deleted:'Playlist deleted. Audio files were kept.',checking:'Uploading and checking audio…',
 uploadErrors:'Some files could not be added:',confirmDiscard:'Discard changes',discard:'Discard changes?',discardText:'Unsaved playlist changes will be lost. Existing audio will be kept.',
 deleteTitle:'Delete this playlist?',deleteText:'This removes the playlist from Music Assistant. Audio files are kept. This cannot be undone.',
 deleteBlocked:'Change these plans to another playlist before deleting:',close:'Close',confirm:'Delete playlist',
 searchAudio:'Search audio by title or artist',selectHint:'Choose audio already in Music Assistant. No files are copied.',
 already:'Already added',unavailable:'Unavailable',selected:'selected',add:'Add selected audio',more:'Load more',
 pickPlan:'Choose a plan',planHint:'The playlist will be selected in the plan editor. Review and save the plan to apply it.',continue:'Continue to plan',
 unsaved:'Unsaved changes',retryHint:'The save was not confirmed. Retry the same request, or close and reload the playlist to inspect its current state.',
 conflict:'This playlist changed elsewhere. Close the editor and reload it before making further changes.',
 readonly:'This playlist is read-only here.',rename_unsupported:'This source does not support renaming here.',
 in_use:'This playlist is still used by a plan or a saved session.',invalid_request:'Please check the playlist details.',
 duplicate_audio:'An audio track is included more than once. Remove the duplicate; use the plan’s repeat setting for repeated listening.',
 too_many_tracks:'A playlist can contain up to 2,000 tracks.',audio_unavailable:'One of the audio tracks is unavailable.',
 filesystem_audio_only:'Choose audio from the configured local audio folder for this file playlist.',
 upload_unreadable:'Music Assistant could not read the uploaded audio. Keep this page open. Check the files and shared folder, then choose Retry save. No need to upload again.',
 ma_unavailable:'Music Assistant is unavailable. Changes have not been confirmed. Try again when it is connected.',
 partial_save:'Music Assistant saved only part of this change. Reload the playlist to inspect it before editing again.',
 uncertain_operation:'The previous request could not be confirmed. Check the playlist in Music Assistant before retrying. No duplicate request was sent.',
 still_working:'Music Assistant is still working. Retry to check the same operation.',operation_changed:'Retry with the original changes, or reload the playlist.',
 delete_unconfirmed:'Deletion could not be confirmed. Refresh the library before trying again.',not_in_library:'This playlist is not in the Music Assistant library.',
 audio_files_only:'Choose audio files directly. ZIP archives are not supported.',
 genericError:'The operation could not be completed. Your changes have not been confirmed.',
};
const ZH = {
 plans:'我的计划',past:'历史计划',history:'熏听历史',theme:'主题',terra:'红陶杏',leaf:'茶园绿',marigold:'金盏黄',createdHere:'布谷铃创建',
 createdOnly:'只显示布谷铃创建的播放列表',noCreated:'还没有布谷铃创建的播放列表。',
 cover:"首曲专辑封面",
 sharedAudioInfo:'保存后，其他使用同一音频的播放列表也会显示更新后的标题和专辑。',tag_conflict:'音频信息已在其他地方修改。请重新打开播放列表编辑页查看最新标签。',
 track_not_editable:'这段音频目前无法编辑。',tag_sync_pending:'文件已更新，请再次保存以同步 Music Assistant。',
 reviewUpload:'确认上传音频',moreFiles:'选择更多文件',allFiles:'全选',forBulk:'首已选用于批量修改',
 filenameTitles:'用文件名作为标题',setAlbum:'批量设置专辑',applyTo:'应用到 {n} 首',addDraft:'添加全部 {n} 首到草稿',
 titleTag:'标题',albumTag:'专辑',originalFile:'原文件名',needTitle:'请填写每首音频的标题。',
 untaggable:'此文件可按原有标签添加。',tag_write_failed:'无法将修改的标签写入音频文件。',
 upload_already_published:'这批音频已使用其他标签发布，请重新上传以修改标签。',
 app:'英语熏听',title:'熏听音频库',library:'音频库',backControl:'返回熏听',auto:'跟随浏览器',language:'语言',
 new:'新建播放列表',refresh:'刷新',searchLists:'搜索播放列表',shared:'在这里管理 Music Assistant 中的播放列表。',
 readOnly:'只读',sourceBuiltin:'Music Assistant',sourceFilesystem:'本地文件',sourceReadonly:'外部或只读来源',
 emptyLists:'还没有播放列表。上传音频或选择已有音频来创建。',noResults:'没有匹配结果。',loading:'正在加载…',
 back:'所有播放列表',edit:'编辑播放列表',delete:'删除播放列表',use:'用于计划',tracks:'篇音频',audio:'音频',duration:'时长',
 used:'使用中的计划',none:'还没有音频。',name:'播放列表名称',upload:'上传音频文件',choose:'选择已有音频',
 shared_folder_required:'上传需要与 Music Assistant 共享音频目录。请先选择已有音频，或连接共享目录后重试。',
 uploadHint:'可一次选择多个音频文件，加入同一个播放列表；保存前会检查文件。',
 sharedHint:'修改会更新同一个 Music Assistant 播放列表。正在进行的熏听轮次会保留原来的音频顺序。',
 readonlyHint:'此来源暂不支持在这里编辑，请在 Music Assistant 中管理。',renameHint:'名称来自原播放列表文件名，暂不支持在这里修改。',
 filesystemHint:'此文件播放列表只接受已配置音频目录中的音频。',
 remove:'移除',up:'上移',down:'下移',save:'保存',retry:'重试保存',cancel:'取消',saving:'正在保存并核对 Music Assistant…',
 saved:'播放列表已保存到 Music Assistant。',deleted:'播放列表已删除，音频文件已保留。',checking:'正在上传并检查音频…',
 uploadErrors:'部分文件未能添加：',confirmDiscard:'放弃修改',discard:'放弃修改？',discardText:'未保存的播放列表修改将丢失，已有音频会保留。',
 deleteTitle:'删除此播放列表？',deleteText:'将从 Music Assistant 删除此播放列表，保留音频文件。此操作无法撤销。',
 deleteBlocked:'请先将以下计划改为其他播放列表，再删除：',close:'关闭',confirm:'删除播放列表',
 searchAudio:'按音频名称或歌手搜索',selectHint:'选择 Music Assistant 中的已有音频，不创建文件副本。',
 already:'已添加',unavailable:'不可用',selected:'已选择',add:'添加所选音频',more:'加载更多',
 pickPlan:'选择计划',planHint:'将在计划编辑页选中此播放列表，请检查并保存计划后生效。',continue:'前往计划',
 unsaved:'有未保存的修改',retryHint:'保存尚未确认。可重试同一次操作，或关闭编辑页并重新加载列表，检查当前内容。',
 conflict:'播放列表已在其他地方修改。请关闭编辑页并重新加载，再进行修改。',
 readonly:'此播放列表在这里为只读。',rename_unsupported:'此来源暂不支持在这里改名。',
 in_use:'此播放列表仍被计划或已保存的熏听会话使用。',invalid_request:'请检查播放列表内容。',
 duplicate_audio:'同一音频出现多次，请移除重复项。重复熏听请使用计划中的播放次数设置。',
 too_many_tracks:'每个播放列表最多包含 2,000 篇音频。',audio_unavailable:'其中一篇音频不可用。',
 filesystem_audio_only:'此文件播放列表只能选择已配置音频目录中的音频。',
 upload_unreadable:'Music Assistant 无法读取上传的音频。请保留当前页面，检查文件和共享目录后点「重试保存」，无需重新上传。',
 ma_unavailable:'Music Assistant 暂不可用，修改尚未确认。请连接恢复后重试。',
 partial_save:'Music Assistant 只完成了部分修改，请重新加载播放列表，检查后再编辑。',
 uncertain_operation:'无法确认上一次请求的结果，请先在 Music Assistant 检查列表。系统没有重复发送请求。',
 still_working:'Music Assistant 仍在处理，重试会检查同一次操作。',operation_changed:'请保留原修改重试，或重新加载播放列表。',
 delete_unconfirmed:'无法确认删除结果，请先刷新音频库。',not_in_library:'此播放列表不在 Music Assistant 音频库中。',
 audio_files_only:'请直接选择音频文件，不支持 ZIP 压缩包。',
 genericError:'操作未能完成，修改尚未确认。',
};
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const t = key => (getLocale().language==='zh-Hans'?ZH:EN)[key] || EN[key] || key;
const time = seconds => `${Math.floor(seconds/60)}:${String(Math.floor(seconds%60)).padStart(2,'0')}`;
const button = (action, key, cls='', disabled=false, extra='') => `<button type="button" data-action="${action}" class="${cls}" ${disabled?'disabled':''} ${extra}>${esc(t(key))}</button>`;
function reorderButton(direction, index, disabled) {
  const label = esc(t(direction));
  const arrow = direction === 'up' ? '↑' : '↓';
  return `<button type="button" data-action="${direction}" data-index="${index}" aria-label="${label}" title="${label}" ${disabled ? 'disabled' : ''}>${arrow}</button>`;
}
const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
const filterKey = 'englishListening.library.createdOnly';
function createdOnlyPreference() {
 try { return localStorage.getItem(filterKey) === 'true'; } catch { return false; }
}
const state = {createdOnly:createdOnlyPreference(),lists:[],detail:null,draft:null,busy:false,search:'',loaded:false,notice:null,error:null,uploadErrors:[],pickerRows:[],selected:new Map(),audioSearch:'',more:false,offset:0,pickerLoading:false,pickerError:null,searchSeq:0,confirmation:null};
function message(key,error=false) {state.notice=key;state.error=error?key:null;feedback();}
function feedback(){ $('#feedback').className=state.error?'error':'';$('#feedback').textContent=state.notice?t(state.notice):''; }
async function api(path,body){
 const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',headers:{'X-Requested-With':'EnglishListening',...(body===undefined?{}:{'Content-Type':'application/json'})},body:body===undefined?undefined:JSON.stringify(body)});
 let data;try{data=await response.json();}catch{throw new Error('genericError');}
 if(response.status===401){location.assign('/?next='+encodeURIComponent('/library'));throw new Error('genericError');}
 if(!response.ok){const error=new Error(data.library_error||'genericError');error.data=data;throw error;}
 return data;
}
async function action(work){if(state.busy)return;state.busy=true;render();try{await work();}catch(e){if($("#confirmation").open)$("#confirmation").close();message(e.message,true);}finally{state.busy=false;render();}}
function playlistCover(uri, lazy=false) {
 const src = '/api/library/cover?uri=' + encodeURIComponent(uri);
 return `<span class="playlist-cover" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V5l11-2v13M9 9l11-2"/><ellipse cx="6" cy="18" rx="3" ry="2.5"/><ellipse cx="17" cy="16" rx="3" ry="2.5"/></svg><img src="${esc(src)}" alt="" ${lazy?'loading="lazy"':''} decoding="async" referrerpolicy="no-referrer"></span>`;
}
$('#view').addEventListener('load', event => {
 const img = event.target;
 if (img.matches?.('.playlist-cover img') && img.naturalWidth) {
   img.classList.add('loaded');
   img.parentElement.removeAttribute('aria-hidden');
   img.alt = t('cover');
 }
}, true);
function render(){
 const focused=document.activeElement, id=focused?.id, start=focused?.selectionStart, end=focused?.selectionEnd;
 const d=state.draft, item=state.detail;
 let html='';
 if(!d&&!item){
  const visibleLists=state.createdOnly ? state.lists.filter(p=>p.created_by_listening) : state.lists;
  const rows=visibleLists.filter(p=>p.name.toLocaleLowerCase().includes(state.search.toLocaleLowerCase()));
  const emptyText=!state.loaded?'loading':visibleLists.length?'noResults':state.createdOnly?'noCreated':'emptyLists';
  html=`<div class="toolbar"><div><h1>${t('library')}</h1><p class="muted">${t('shared')}</p></div><div class="actions">${button('refresh','refresh','',state.busy)}${button('new','new','primary',state.busy)}</div></div><div class="library-filters"><input id="search-lists" class="search" placeholder="${t('searchLists')}" aria-label="${t('searchLists')}" value="${esc(state.search)}"><label><input type="checkbox" id="created-only" ${state.createdOnly?'checked':''}> ${esc(t('createdOnly'))}</label></div><div class="grid playlist-grid">${rows.map((p)=>`<button class="playlist" data-uri="${esc(p.uri)}" data-action="detail" ${state.busy?'disabled':''}>${playlistCover(p.uri,true)}<span class="playlist-copy"><strong>${esc(p.name)}</strong><small>${p.created_by_listening?t('createdHere'):t('source'+p.source[0].toUpperCase()+p.source.slice(1))}</small>${!p.editable?`<span class="pill">${t('readOnly')}</span>`:''}${p.used_by.length?`<small>${t('used')}: ${esc(p.used_by.join(', '))}</small>`:''}</span></button>`).join('')}</div>${!rows.length?`<div class="empty">${t(emptyText)}</div>`:''}`;
 }else{
  const p=d||item, locked=state.busy||Boolean(d?.request);
  html=`<button class="library-back" data-action="back" ${state.busy?'disabled':''}>← ${t('back')}</button><div class="toolbar ${d?'':'detail-heading'}">${d?`<h1 style="margin-top:18px">${t(d.uri?'edit':'new')}</h1>`:`<div class="cover-heading">${playlistCover(p.uri)}<div><h1>${esc(p.name)}</h1><small>${p.tracks.length} ${t('tracks')} · ${time(p.tracks.reduce((sum,row)=>sum+row.duration,0))}</small></div></div>`}${!d?`<div class="actions">${button('use','use','',state.busy||!p.tracks.length||!p.audio_only)}${button('edit','edit','primary',state.busy||!p.editable)}</div>`:''}</div><section class="panel">`;
  if(d){html+=`<label class="name">${t('name')}<input id="playlist-name" maxlength="120" value="${esc(d.name)}" ${locked||d.rename===false?'disabled':''}></label>${d.rename===false?`<p class="muted">${t('renameHint')}</p>`:''}<div class="actions">${button('upload','upload','',locked)}${button('choose','choose','',locked)}</div><p class="muted">${t('uploadHint')}</p><p class="muted">${t('sharedHint')}</p>${d.source==='filesystem'?`<p class="muted">${t('filesystemHint')}</p>`:''}`;}
  else html+=`<div class="toolbar"><h2>${t('audio')}</h2></div>${!p.editable?`<div class="notice">${t('readonlyHint')}</div>`:''}`;
  if(state.uploadErrors.length)html+=`<div class="notice error">${t('uploadErrors')} ${state.uploadErrors.map(esc).join(', ')}</div>`;
  const hasTagFields = d && p.tracks.some(canEditTags);
  if (hasTagFields) html += `<section class="tag-editor draft-tags"><p class="muted">${t('sharedAudioInfo')}</p>${tagToolbar('draft-')}</section>`;
  html += `<div id="track-list" class="${hasTagFields?'tag-editor draft-tags':''}">${p.tracks.map((row,i)=>{
    const actions = d ? `<div class="actions row-tools">${reorderButton('up',i,locked||i===0)}${reorderButton('down',i,locked||i===p.tracks.length-1)}${button('remove','remove','danger',locked,`data-index="${i}"`)}</div>` : '';
    if (d && canEditTags(row)) return tagRow(row,i,locked,true,actions);
    return `<div class="track"><span class="number">${i+1}</span><div class="meta"><strong>${esc(row.name)}</strong>${row.album?`<br><small>${esc(row.album)}</small>`:''}</div><span class="time">${time(row.duration)}</span>${actions}</div>`;
  }).join('') || `<div class="empty">${t('none')}</div>`}</div>`;
  const draftHint = state.error === 'upload_unreadable' ? state.error : d?.request ? 'retryHint' : 'unsaved';
  html+=d?`<div class="footer"><small>${t(draftHint)}</small><div class="actions">${button('cancel','cancel','',state.busy)}${button('save',d.request?'retry':'save','primary',state.busy||!d.name.trim())}</div></div>`:`<div class="footer"><small>${p.used_by.length?`${t('used')}: ${esc(p.used_by.join(', '))}`:''}</small>${button('delete','delete','danger',state.busy||!p.deletable)}</div>`;
  html+='</section>';
 }
 $('#view').innerHTML=html;feedback();
 if(id&&['playlist-name','search-lists','created-only'].includes(id)){const el=document.getElementById(id);el?.focus();if(el&&start!=null)el.setSelectionRange(start,end);}
 $('#language').value=getLocale().preference;
 $('#language').setAttribute('aria-label',t('language'));
 $('#language option[value="auto"]').textContent=t('auto');
 document.querySelectorAll('[data-i18n]').forEach(el=>el.textContent=t(el.dataset.i18n));
 document.documentElement.lang=getLocale().language;document.title=(d?t(d.uri?'edit':'new'):item?.name||t('library'))+' · CuckooCue';
 $('.navigation').setAttribute('aria-label',getLocale().language==='zh-Hans'?'主导航':'Main navigation');
 if (d) updateTagControls(false);
 if(tagsDialog.open)renderTagRows();
 if($('#picker').open)renderPicker();
 if($('#confirmation').open)renderConfirmation();
}
async function loadLists(){state.lists=await api('/api/library/playlists');state.loaded=true;}
// Give each playlist its own document URL. Browser Back/Forward, refresh
// and the editor's native beforeunload protection then work together.
function playlistURL(uri) {
  const url = new URL(location.href);
  if (uri) url.searchParams.set('playlist', uri);
  else url.searchParams.delete('playlist');
  return url;
}
function visitPlaylist(uri, saved=false) {
  const url = playlistURL(uri);
  // One-shot marker distinguishes a visit from this list from a direct link.
  try { sessionStorage.setItem('library.detailDestination', url.href); if(saved) sessionStorage.setItem('library.savedDestination', url.href); } catch {}
  location.assign(url);
}
function returnToList() {
  if (history.state?.fromPlaylistList) history.back();
  else location.replace(playlistURL(null));
}
function initLibrary() {
  const uri = new URL(location.href).searchParams.get('playlist');
  try {
    if (uri && sessionStorage.getItem('library.detailDestination') === location.href)
      history.replaceState({...history.state, fromPlaylistList:true}, '');
    sessionStorage.removeItem('library.detailDestination');
  } catch {}
  if (!uri) {
    state.detail = null;
    state.uploadErrors = [];
    message(null);
    return loadLists();
  }
  return openDetail(uri).then(() => {
    try {
      if (sessionStorage.getItem('library.savedDestination') === location.href) {
        sessionStorage.removeItem('library.savedDestination');
        message('saved');
      }
    } catch {}
  });
}
window.addEventListener('pageshow', event => {
  if (event.persisted && !state.draft) action(initLibrary);
});
async function openDetail(uri){state.detail=await api('/api/library/playlist?uri='+encodeURIComponent(uri));state.draft=null;state.uploadErrors=[];}
function begin(){state.draft=state.detail?structuredClone(state.detail):{name:'',tracks:[],rename:true,source:'builtin'};state.draft.tracks=state.draft.tracks.map(draftRow);state.uploadErrors=[];message(null);render();$('#playlist-name')?.focus();}
function discard(){state.confirmation={kind:'discard'};renderConfirmation();$('#confirmation').showModal();}
function renderConfirmation(){
 const c=state.confirmation;let content='';
 if(c.kind==='discard')content=`<h2 id="confirmation-title">${t('discard')}</h2><p>${t('discardText')}</p><div class="footer">${button('confirm-close','cancel')}${button('discard','confirmDiscard','danger')}</div>`;
 if(c.kind==='delete'){const used=state.detail.used_by;content=`<h2 id="confirmation-title">${t('deleteTitle')}</h2><p><strong>${esc(state.detail.name)}</strong></p><p>${t(used.length?'deleteBlocked':'deleteText')}</p>${used.length?`<p>${esc(used.join(', '))}</p>`:''}<div class="footer">${button('confirm-close','cancel')}${!used.length?button('delete-confirm','confirm','danger',state.busy):''}</div>`;}
 if(c.kind==='plan')content=`<h2 id="confirmation-title">${t('pickPlan')}</h2><p>${t('planHint')}</p><select id="plan-choice" style="margin-top:18px" aria-label="${t('pickPlan')}">${c.plans.map(p=>`<option value="${p.id}">${esc(p.config.name)}</option>`).join('')}</select><div class="footer">${button('confirm-close','cancel')}${button('plan-confirm','continue','primary',state.busy||!c.plans.length)}</div>`;
 $('#confirmation-content').innerHTML=content;
}
function already(track){return state.draft.tracks.some(a=>a.uri===track.uri||(a.aliases||[]).some(u=>(track.aliases||[track.uri]).includes(u)));}
function renderPicker(){
 const focused=document.activeElement?.id, selection=$('#audio-search')?.selectionStart;
 $('#picker-content').innerHTML=`<div class="toolbar"><h2 id="picker-title">${t('choose')}</h2>${button('picker-close','close')}</div><p class="muted">${t('selectHint')}</p><input id="audio-search" class="search" style="margin-top:15px" placeholder="${t('searchAudio')}" aria-label="${t('searchAudio')}" value="${esc(state.audioSearch)}"><div role="status" class="error">${state.pickerError?t(state.pickerError):''}</div><div class="picker-list">${state.pickerRows.map((a,i)=>{const added=already(a);return `<label class="track picker-track"><input type="checkbox" data-pick="${i}" ${added||!a.available?'disabled':''} ${state.selected.has(a.uri)?'checked':''}><div class="meta"><strong>${esc(a.name)}</strong><br><small>${esc(a.album)} ${added?t('already'):!a.available?t('unavailable'):''}</small></div><span class="time">${time(a.duration)}</span></label>`;}).join('')}${state.pickerLoading?`<p>${t('loading')}</p>`:!state.pickerRows.length?`<p class="empty">${t('noResults')}</p>`:''}</div>${state.more?button('more','more','',state.pickerLoading):''}<div class="footer"><span>${state.selected.size} ${t('selected')}</span>${button('add-selected','add','primary',!state.selected.size)}</div>`;
 if(focused==='audio-search'){const el=$('#audio-search');el.focus();el.setSelectionRange(selection,selection);}
}
let searchTimer;
async function findAudio(append=false){const seq=++state.searchSeq;state.pickerLoading=true;state.pickerError=null;renderPicker();try{
 const offset=append?state.offset+50:0;
 const result=await api('/api/library/audio?search='+encodeURIComponent(state.audioSearch)+'&offset='+offset+(state.draft.source==='filesystem'?'&filesystem=1':''));
 if(seq!==state.searchSeq||!$('#picker').open)return;
 state.offset=offset;state.pickerRows=append?[...state.pickerRows,...result.items]:result.items;state.more=result.more;
 }catch(e){if(seq===state.searchSeq){state.pickerError=e.message;message(e.message,true);}}finally{if(seq===state.searchSeq){state.pickerLoading=false;if($('#picker').open)renderPicker();}}}
// These files belong to the open review dialog until explicitly added to the draft.
let pendingFiles = [];
const tagsDialog = $('#upload-tags');
function tagToolbar(prefix) {
 return `<div class="tag-tools"><div class="row"><label><input type="checkbox" id="${prefix}tags-all"><span data-i18n="allFiles">${t('allFiles')}</span></label><small id="${prefix}tags-count"></small></div>
    <div class="actions"><button type="button" data-action="filename-titles" data-i18n="filenameTitles">${t('filenameTitles')}</button><button type="button" data-action="album-open" data-i18n="setAlbum">${t('setAlbum')}</button></div>
    <form class="actions" id="${prefix}album-form" hidden><label><span data-i18n="albumTag"></span><input id="${prefix}batch-album" maxlength="512"></label><button type="submit" id="${prefix}apply-album"></button><button type="button" data-action="album-close" data-i18n="cancel"></button></form>
  </div>
  <div class="tag-head muted" aria-hidden="true"><span></span><span data-i18n="originalFile"></span><span data-i18n="titleTag"></span><span data-i18n="albumTag"></span></div>`;
}
$('#upload-tools').innerHTML = tagToolbar('');
function canEditTags(row) {
 return Boolean(row.tags_uri || (row.upload_id && row.tags_editable !== false));
}
function tagRow(row, index, locked, draft, actions='') {
 const file = esc(row.filename);
 const input = (field, label) => `<label><span>${t(label)}</span><input data-tag="${field}" aria-label="${t(label)} — ${file}" maxlength="512" value="${esc(row[field])}" ${locked?'disabled':''}></label>`;
 return `<div class="tag-row ${draft?'track':''}" data-file="${index}"><input type="checkbox" data-tag-select aria-label="${file}" ${row.selected?'checked':''} ${locked?'disabled':''}><div class="filename">${file}${draft?`<small>${index+1} · ${time(row.duration)}</small>`:locked?`<small>${t('untaggable')}</small>`:''}</div>${input('name','titleTag')}${input('album','albumTag')}${actions}</div>`;
}
function updateTagControls(upload) {
 const rows = upload ? pendingFiles : state.draft.tracks;
 const editable = rows.filter(canEditTags);
 const count = editable.filter(row => row.selected).length;
 const locked = state.busy || (!upload && Boolean(state.draft.request));
 const invalid = editable.some(row => !row.name.trim());
 if (!upload) $('[data-action=save]').disabled = state.busy || !state.draft.name.trim() || invalid;
 const prefix = upload ? '' : 'draft-';
 const all = $('#'+prefix+'tags-all');
 if (!all) return;
 const tools = all.closest('.tag-tools');
 all.checked = count > 0 && count === editable.length;
 all.indeterminate = count > 0 && count < editable.length;
 all.disabled = locked || !editable.length;
 $('#'+prefix+'tags-count').textContent = count + ' ' + t('forBulk');
 for (const action of ['filename-titles','album-open'])
   tools.querySelector('[data-action='+action+']').disabled = locked || !count;
 const apply = $('#'+prefix+'apply-album');
 apply.textContent = t('applyTo').replace('{n}', count);
 apply.disabled = locked || !count || !$('#'+prefix+'batch-album').value.trim();
 if (!upload) return;
 const notices = [];
 if (state.error) notices.push(t(state.error));
 if (state.uploadErrors.length) notices.push(t('uploadErrors') + ' ' + state.uploadErrors.join(', '));
 if (invalid) notices.push(t('needTitle'));
 $('#tags-hint').textContent = notices.join(' ');
 const add = tagsDialog.querySelector('[data-action=tags-add]');
 add.textContent = t('addDraft').replace('{n}', rows.length);
 add.disabled = locked || invalid || !rows.length;
 tagsDialog.querySelector('[data-action=upload]').disabled = locked;
}
function renderTagRows() {
 $('#tag-files').innerHTML = pendingFiles.map((row,i) => tagRow(row,i,row.tags_editable===false,false)).join('');
 updateTagControls(true);
}
function draftRow(row) {
 return {...row, originalTitle:row.originalTitle ?? row.name, originalAlbum:row.originalAlbum ?? row.album, selected:canEditTags(row)};
}
function trackEntry(row) {
 const entry = row.uri ? {uri:row.uri} : {upload_id:row.upload_id,track_id:row.track_id};
 if (!canEditTags(row)) return entry;
 const tags = {};
 if (row.name.trim() !== row.originalTitle) tags.title = row.name.trim();
 if (row.album.trim() !== row.originalAlbum) tags.album = row.album.trim();
 if (Object.keys(tags).length) {
   entry.tags = tags;
   if (row.uri) entry.tag_revision = row.tag_revision;
 }
 return entry;
}
tagsDialog.addEventListener('close', () => {
 pendingFiles = [];
 $('#album-form').hidden = true;
 $('#batch-album').value = '';
});
tagsDialog.addEventListener('cancel', event => { if (state.busy) event.preventDefault(); });
document.addEventListener('submit', event => {
 if (!['album-form','draft-album-form'].includes(event.target.id)) return;
 event.preventDefault();
 const upload = tagsDialog.contains(event.target);
 const album = event.target.querySelector('input').value.trim();
 if (!album || state.busy) return;
 for (const row of upload ? pendingFiles : state.draft.tracks)
   if (canEditTags(row) && row.selected) row.album = album;
 event.target.hidden = true;
 if (upload) renderTagRows(); else render();
});
function addPendingToDraft() {
 for (const row of pendingFiles) state.draft.tracks.push(draftRow({...row, track_id:row.id}));
 tagsDialog.close(); render();
}
async function uploadFiles(files){if(!files.length||!state.draft)return;await action(async()=>{
 message('checking');const data=new FormData();data.append('title',state.draft.name.trim()||t('new'));for(const file of files)data.append('files',file);
 const response=await fetch('/api/uploads',{method:'POST',credentials:'same-origin',headers:{'X-Requested-With':'EnglishListening'},body:data});const job=await response.json();
 if(!response.ok)throw new Error(job.library_error||'genericError');
 state.uploadErrors=(job.errors||[]).map(e=>e.filename);
 if(!job.tracks?.length)throw new Error('audio_unavailable');
 for(const track of job.tracks){
   const album = track.album || (track.tags_editable === false ? '' : job.title || '');
   pendingFiles.push({...track, filename:track.filename || track.name, album, originalAlbum:album,
     originalTitle:track.name, selected:track.tags_editable !== false, upload_id:job.id});
 }
 if(!tagsDialog.open)tagsDialog.showModal();
 message(null);
 });}
async function abandon(){state.draft=null;state.uploadErrors=[];$('#confirmation').close();message(null);if(state.detail)await openDetail(state.detail.uri);else await loadLists();}
document.addEventListener('click',event=>{const el=event.target.closest('[data-action]');if(!el||el.disabled)return;const a=el.dataset.action;if(state.busy&&!['picker-close','confirm-close'].includes(a))return;
 if(a==='new'){state.detail=null;begin();}
 else if(a==='edit')begin();
 else if(a==='detail')visitPlaylist(el.dataset.uri);
 else if(a==='refresh')action(loadLists);
 else if(a==='back'||a==='cancel'){if(state.draft)discard();else returnToList();}
 else if(a==='confirm-close')$('#confirmation').close();
 else if(a==='discard')action(abandon);
 else if(a==='tags-cancel')tagsDialog.close();
 else if(a==='tags-add')addPendingToDraft();
 else if(a==='filename-titles'){
   const upload=tagsDialog.contains(el);
   for(const row of upload ? pendingFiles : state.draft.tracks)if(canEditTags(row) && row.selected)row.name=row.filename.split('/').pop().replace(/(?!^)\.[^.]+$/,'');
   if(upload)renderTagRows();else render();
 }
 else if(a==='album-open'){const form=el.closest('.tag-tools').querySelector('form');form.hidden=false;form.querySelector('input').focus();}
 else if(a==='album-close'){el.closest('form').hidden=true;}
 else if(a==='upload'){
   if(document.documentElement.dataset.native!=='true')$('#upload-input').click();
   else action(async()=>{
     if(!(await api('/api/library/check-upload',{})).available)throw new Error('shared_folder_required');
     message(null);$('#upload-input').click();
   });
 }
 else if(a==='up'||a==='down'||a==='remove'){const i=Number(el.dataset.index),rows=state.draft.tracks;if(a==='remove')rows.splice(i,1);else{const n=i+(a==='up'?-1:1);[rows[i],rows[n]]=[rows[n],rows[i]];}render();}
 else if(a==='choose'){state.selected.clear();state.pickerRows=[];state.audioSearch='';state.more=false;renderPicker();$('#picker').showModal();findAudio();}
 else if(a==='picker-close'){++state.searchSeq;clearTimeout(searchTimer);$('#picker').close();}
 else if(a==='more')findAudio(true);
 else if(a==='add-selected'){state.draft.tracks.push(...[...state.selected.values()].filter(a=>!already(a)).map(draftRow));++state.searchSeq;$('#picker').close();render();}
 else if(a==='save')action(async()=>{const d=state.draft;d.request ||= {operation_id:newId(),uri:d.uri||null,revision:d.revision||null,name:d.name,tracks:d.tracks.map(trackEntry)};message('saving');state.detail=await api('/api/library/save',d.request);state.draft=null;state.uploadErrors=[];message('saved');
 if(!new URL(location.href).searchParams.has('playlist'))visitPlaylist(state.detail.uri,true);});
 else if(a==='delete'){state.confirmation={kind:'delete'};renderConfirmation();$('#confirmation').showModal();}
 else if(a==='delete-confirm')action(async()=>{await api('/api/library/delete',{uri:state.detail.uri,revision:state.detail.revision});$('#confirmation').close();state.detail=null;history.replaceState(null,'',playlistURL(null));await loadLists();message('deleted');});
 else if(a==='use')action(async()=>{state.confirmation={kind:'plan',plans:(await api('/api/plans?scope=managed')).filter(p=>!p.archived)};renderConfirmation();$('#confirmation').showModal();});
 else if(a==='plan-confirm'){const id=$('#plan-choice').value;action(async()=>{await api('/api/plans/'+id+'/draft',{path:'playlist_uri',value:state.detail.uri});location.assign('/?edit=1#'+encodeURIComponent(id));});}
});
document.addEventListener('input',event=>{const el=event.target;
 const upload=tagsDialog.contains(el);
 if(el.dataset.tag){const rows=upload?pendingFiles:state.draft.tracks;rows[Number(el.closest('[data-file]').dataset.file)][el.dataset.tag]=el.value;updateTagControls(upload);}
 if(el.id.endsWith('batch-album'))updateTagControls(upload);
 if(el.id==='playlist-name'){state.draft.name=el.value;updateTagControls(false);}
 if(el.id==='search-lists'){state.search=el.value;render();}
 if(el.id==='audio-search'){state.audioSearch=el.value;++state.searchSeq;state.more=false;clearTimeout(searchTimer);searchTimer=setTimeout(()=>findAudio(),250);}
});
document.addEventListener('change',event=>{const el=event.target;
 const upload=tagsDialog.contains(el);
 if(el.id.endsWith('tags-all')){
   for(const row of upload?pendingFiles:state.draft.tracks)row.selected=canEditTags(row)&&el.checked;
   const container=upload?tagsDialog:$('#track-list');
   for(const box of container.querySelectorAll('[data-tag-select]:enabled'))box.checked=el.checked;
   updateTagControls(upload);
 }
 if(el.hasAttribute('data-tag-select')){const rows=upload?pendingFiles:state.draft.tracks;rows[Number(el.closest('[data-file]').dataset.file)].selected=el.checked;updateTagControls(upload);}
 if(el.id==='created-only'){
   state.createdOnly=el.checked;
   try { localStorage.setItem(filterKey,String(el.checked)); } catch {}
   render();
 }
 if(el.id==='language')setLocalePreference(el.value);
 if(el.id==='upload-input'){const files=[...el.files];el.value='';uploadFiles(files);}
 if(el.matches('[data-pick]')){const track=state.pickerRows[Number(el.dataset.pick)];if(el.checked)state.selected.set(track.uri,track);else state.selected.delete(track.uri);renderPicker();}
});
window.addEventListener('beforeunload',event=>{if(state.draft){event.preventDefault();event.returnValue='';}});
bindThemePicker($('#theme'),()=>{
 const theme=$('#theme').value;
 document.documentElement.dataset.theme=theme;
 const mark='/static/icons/cuckoo-'+theme+'.svg';
 $('#brand-mark').src=mark;
 const favicon=document.querySelector('link[rel=icon][sizes=any]');
 if(favicon) favicon.href=mark;
});
subscribeLocale(render);
render();action(initLibrary);
