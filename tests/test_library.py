"""MA playlist contracts, conflict guards and retry recovery; no LAN required."""
import asyncio
import copy
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch

from listening.library import Library, LibraryProblem, same_tracks
from listening.engine import Engine
from listening.imports import Importer, UploadProblem, UploadTagProblem, inspect_audio
from listening.ma import MAError
from listening.store import Store
from tests.test_imports import wave_bytes


def track(n):
    return {'uri':f'library://track/{n}', 'name':f'Audio {n}', 'duration':10, 'media_type':'track',
            'available':True,'provider_mappings':[{'provider_domain':'filesystem_local','provider_instance':'files', 'item_id':f'{n}.wav'}]}


class FakeMA:
    def __init__(self):
        self.items={};self.rows={};self.tasks={};self.calls=[];self.fail_after=None;self.partial=False;self.keep_source=False;self.stale_rows={}
        self.audio={f'library://track/{n}':track(n) for n in range(1,5)}

    def playlist(self, name='Stories', kind='builtin', editable=True):
        n=str(len(self.items)+1);uri='library://playlist/'+n
        self.items[n]={'uri':uri,'provider':'library','item_id':n,'name':name,'is_editable':editable,
            'provider_mappings':[{'provider_domain':kind,'provider_instance':'files' if kind=='filesystem_local' else kind,'item_id':name if kind=='filesystem_local' else n}]}
        self.rows[n]=[]
        return copy.deepcopy(self.items[n])

    async def catalog(self):
        return list(self.items.values())

    async def call(self,command,args=None):
        args=args or {};self.calls.append((command,copy.deepcopy(args)))
        if command=='music/playlists/library_items':
            return copy.deepcopy(list(self.items.values())[args.get('offset',0):args.get('offset',0)+args.get('limit',250)])
        if command=='music/tracks/library_items':return copy.deepcopy(list(self.audio.values()))
        if command=='music/playlists/get':return copy.deepcopy(self.items[str(args['item_id'])])
        if command=='music/tracks/get':
            uri='library://track/'+args['item_id']
            if args['provider_instance_id_or_domain']=='files':
                return {'uri':'files://track/'+args['item_id'],'name':'Uploaded','duration':1,'media_type':'track',
                        'provider_mappings':[{'provider_domain':'filesystem_local','provider_instance':'files','item_id':args['item_id']}]}
            return copy.deepcopy(self.audio[uri])
        if command=='music/playlists/playlist_tracks':
            key=str(args['item_id'])
            if args.get('force_refresh'):self.stale_rows.pop(key,None)
            return copy.deepcopy(self.rows[key])
        if command=='music/playlists/create_playlist':
            result=self.playlist(args['name'])
            if self.fail_after=='create':self.fail_after=None;raise MAError('connection lost')
            return result
        if command in ('music/playlists/add_playlist_tracks','music/playlists/remove_playlist_tracks'):
            key=str(args['db_playlist_id'])
            if command.endswith('remove_playlist_tracks'):
                self.stale_rows[key]=copy.deepcopy(self.rows[key])
                self.rows[key]=[t for i,t in enumerate(self.rows[key],1) if i not in args['positions_to_remove']]
            else:
                for uri in args['uris'][:1] if self.partial else args['uris']:
                    if uri not in [t['uri'] for t in self.stale_rows.get(key,self.rows[key])]:self.rows[key].append(copy.deepcopy(self.audio[uri]))
            tid=str(len(self.tasks)+1);self.tasks[tid]={'id':tid,'status':'partial_success' if self.partial else 'success'}
            if self.fail_after=='add' and command.endswith('add_playlist_tracks'):
                self.fail_after=None;raise MAError('lost acknowledgement')
            return self.tasks[tid]
        if command=='tasks/get':return self.tasks[args['task_id']]
        if command=='music/playlists/update':
            self.items[str(args['item_id'])]=copy.deepcopy(args['update']);return args['update']
        if command in ('music/library/remove_item','music/playlists/remove'):
            n=str(args.get('library_item_id',args.get('item_id')))
            if not self.keep_source:del self.items[n]
            return None
        if command=='music/sync':return []
        raise AssertionError(command)


class LibraryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.store=Store(self.root/'state.sqlite3');self.ma=FakeMA();self.engine=Engine(self.store,self.ma,'')
        self.importer=Importer(self.root/'audio',self.root/'uploads',self.ma,'files',self.store)
        self.library=Library(self.ma,self.importer,self.engine,self.store,self.ma.catalog)

    async def asyncTearDown(self):
        self.store.close();self.temp.cleanup()

    def body(self,**kwargs):
        return {'operation_id':uuid.uuid4().hex,'name':'中文 stories','tracks':[{'uri':'library://track/1'},{'uri':'library://track/2'}],**kwargs}

    async def assert_problem(self, code, operation):
        with self.assertRaises(LibraryProblem) as caught: await operation
        self.assertEqual(caught.exception.code,code)

    async def test_catalog_filter_uses_creation_receipts_and_completed_imports(self):
        created = await self.library.save(self.body())
        await self.library.save(self.body(uri=created["uri"], revision=created["revision"], name="Renamed"))
        external = self.ma.playlist(name="Same name")
        detail = await self.library.detail(external["uri"])
        await self.library.save(self.body(uri=external["uri"], revision=detail["revision"], name="Renamed"))
        imported = self.ma.playlist(kind="filesystem_local")
        self.store.set("import:legacy", {"status":"ready", "playlist":{"uri":imported["uri"]}})
        self.store.set("playlist-operation:unfinished", {"original":None, "phase":"prepared", "uri":external["uri"]})
        self.assertEqual({p["uri"] for p in await self.library.catalog() if p["created_by_listening"]},
                         {created["uri"], imported["uri"]})

    async def test_create_retry_rename_reorder_remove_same_ma_identity(self):
        body=self.body();result=await self.library.save(body)
        self.assertEqual(result['name'],'中文 stories')
        self.assertEqual((await self.library.save(body))['uri'],result['uri'])
        self.assertEqual(len(self.ma.items),1)
        edited=await self.library.save(self.body(uri=result['uri'],revision=result['revision'],name='Renamed',tracks=[{'uri':'library://track/2'},{'uri':'library://track/3'}]))
        self.assertEqual(edited['uri'],result['uri']);self.assertEqual([t['name'] for t in edited['tracks']],['Audio 2','Audio 3'])
        self.assertEqual(len(self.ma.audio),4)

    async def test_stale_revision_does_not_mutate(self):
        result=await self.library.save(self.body());self.ma.items['1']['name']='Changed in MA'
        count=len(self.ma.calls)
        await self.assert_problem('conflict',self.library.save(self.body(uri=result['uri'],revision=result['revision'])))
        self.assertFalse(any(c.endswith(('add_playlist_tracks','remove_playlist_tracks','update')) for c,_ in self.ma.calls[count:]))

    async def test_readonly_source_cannot_be_modified_or_deleted(self):
        item=self.ma.playlist(kind='spotify',editable=False);detail=await self.library.detail(item['uri'])
        self.assertFalse(detail['editable']);self.assertFalse(detail['deletable'])
        await self.assert_problem('readonly',self.library.save(self.body(uri=item['uri'],revision=detail['revision'])))
        await self.assert_problem('readonly',self.library.delete(detail))

    async def test_unsupported_editable_provider_does_not_claim_supported(self):
        item=self.ma.playlist(kind='spotify',editable=True)
        self.assertFalse((await self.library.detail(item['uri']))['editable'])

    async def test_delete_checks_saved_draft_and_paused_session(self):
        result=await self.library.save(self.body());state=self.engine._plans['plan_1']
        for place in ['config','draft','session']:
            state['config']['playlist_uri']='';state['draft']['playlist_uri']='';state['session']=None
            target=state[place] if place!='session' else {'playlist_uri':result['uri']}
            if place=='session':state['session']={'config':target,'status':'paused'}
            else:target['playlist_uri']=result['uri']
            await self.assert_problem('in_use',self.library.delete(result))
        state['session']=None
        await self.library.delete(result)
        self.assertFalse(self.ma.items);self.assertEqual(len(self.ma.audio),4)

    async def test_unlink_permission_denied_can_retry(self):
        path = self.root / "audio" / "Retry.m3u8"
        path.write_text("#EXTM3U\n")
        item = self.ma.playlist(name=path.name, kind="filesystem_local")
        detail = await self.library.detail(item["uri"])
        with patch.object(Path, "unlink", side_effect=PermissionError), self.assertRaises(PermissionError):
            await self.library.delete(detail)
        self.assertTrue(path.exists())
        self.assertFalse(self.store.items("playlist-delete:"))
        await self.library.delete(detail)
        self.assertFalse(path.exists())
        self.assertEqual(sum(cmd == "music/playlists/remove" for cmd, _ in self.ma.calls), 1)

    async def test_recreated_file_is_never_removed_on_retry(self):
        path = self.root / "audio" / "Reused.m3u8"
        path.write_text("#EXTM3U\n")
        item = self.ma.playlist(name=path.name, kind="filesystem_local")
        detail = await self.library.detail(item["uri"])
        with patch.object(self.library.writer, "sync", side_effect=TimeoutError), self.assertRaises(TimeoutError):
            await self.library.delete(detail)
        path.write_text("different contents")
        await self.assert_problem("delete_unconfirmed", self.library.delete(detail))
        self.assertEqual(path.read_text(), "different contents")
        self.assertEqual(sum(cmd == "music/playlists/remove" for cmd, _ in self.ma.calls), 1)

    async def test_lost_remove_reply_after_restart_only_confirms(self):
        item = self.ma.playlist()
        detail = await self.library.detail(item["uri"])
        original = self.library.writer.remove

        async def lost(*args, **kwargs):
            await original(*args, **kwargs)
            raise TimeoutError()

        with patch.object(self.library.writer, "remove", side_effect=lost), self.assertRaises(TimeoutError):
            await self.library.delete(detail)
        self.store.close()
        self.store = Store(self.root / "state.sqlite3")
        library = Library(self.ma, self.importer, self.engine, self.store, self.ma.catalog)
        self.assertTrue((await library.delete(detail))["deleted"])
        self.assertEqual(sum(cmd == "music/library/remove_item" for cmd, _ in self.ma.calls), 1)

    async def test_reindexed_source_on_second_page_prevents_confirmation(self):
        for i in range(250):
            self.ma.playlist(str(i))
        item = self.ma.playlist("Reindexed")
        self.ma.items["251"]["provider_mappings"][0]["item_id"] = "same-source"
        await self.assert_problem("delete_unconfirmed", self.library._confirm_delete(
            {"provider_instance": "builtin", "item_id": "same-source"}))
        self.assertEqual([args["offset"] for cmd, args in self.ma.calls if cmd.endswith("/library_items")],
                         [0, 250])

    async def test_delete_detects_source_that_stays_present(self):
        result=await self.library.save(self.body());self.ma.keep_source=True
        await self.assert_problem('delete_unconfirmed',self.library.delete(result))

    async def test_lost_create_response_reuses_created_playlist(self):
        self.ma.fail_after='create';body=self.body()
        with self.assertRaises(MAError):await self.library.save(body)
        result=await self.library.save(body)
        self.assertEqual(len(self.ma.items),1);self.assertEqual(result['name'],body['name'])
        self.assertEqual(sum(c=='music/playlists/create_playlist' for c,_ in self.ma.calls),1)

    async def test_lost_add_response_reads_back_without_duplicate(self):
        self.ma.fail_after='add';body=self.body()
        with self.assertRaises(MAError):await self.library.save(body)
        result=await self.library.save(body)
        self.assertEqual(len(result['tracks']),2)
        self.assertEqual(sum(c=='music/playlists/add_playlist_tracks' for c,_ in self.ma.calls),1)

    async def test_partial_task_is_not_success_and_can_be_inspected(self):
        self.ma.partial=True;body=self.body()
        await self.assert_problem('partial_save',self.library.save(body))
        current=await self.library.detail('library://playlist/1')
        self.assertEqual(len(current['tracks']),1)
        self.ma.partial=False
        fixed=await self.library.save(self.body(uri=current['uri'],revision=current['revision']))
        self.assertEqual(len(fixed['tracks']),2)

    async def test_request_id_cannot_be_reused_for_different_edit(self):
        body=self.body();await self.library.save(body)
        await self.assert_problem('operation_changed',self.library.save({**body,'name':'Different'}))

    async def test_duplicate_audio_rejected_before_create(self):
        await self.assert_problem('duplicate_audio',self.library.save(self.body(tracks=[{'uri':'library://track/1'}]*2)))
        self.assertFalse(self.ma.items)

    async def test_unreadable_upload_keeps_files_and_can_retry_without_reupload(self):
        job = uuid.uuid4().hex
        path = self.root / 'Song.wav'
        path.write_bytes(wave_bytes())
        await self.importer.prepare(job, [{'name':path.name,'path':str(path)}], 'Test')
        error = MAError('redacted')
        error.category = 'track_unreadable'
        for response in (error, None, {'available':False}):
            with patch.object(self.importer.media, 'item', side_effect=[response]):
                with self.assertRaisesRegex(UploadProblem, 'upload_unreadable'):
                    await self.importer.publish_audio(job)
        with patch.object(self.importer.media, 'item', side_effect=MAError('offline')):
            with self.assertRaisesRegex(MAError, 'offline'):
                await self.importer.publish_audio(job)
        self.assertTrue(self.importer.job(job)['files_moved'])
        self.assertFalse(self.ma.items)
        self.assertEqual(len(await self.importer.publish_audio(job)), 1)
        self.assertEqual(len(list((self.root/'audio'/'imports'/job).glob('*.wav'))), 1)

    async def test_upload_batch_publishes_audio_without_playlist(self):
        job=uuid.uuid4().hex;incoming=self.root/'uploads'/job/'incoming';incoming.mkdir(parents=True)
        files=[]
        for n in ['A.wav','B.wav']:
            p=incoming/n;p.write_bytes(wave_bytes());files.append({'name':n,'path':str(p)})
        preview=await self.importer.prepare(job,files,'Family')
        uris=await self.importer.publish_audio(job)
        self.assertEqual(len(uris),2);self.assertEqual(uris,await self.importer.publish_audio(job))
        self.assertFalse(self.ma.items);self.assertFalse(list((self.root/'audio').glob('*.m3u*')))
        self.assertFalse((self.root/'uploads'/job).exists())
        self.assertEqual(len(list((self.root/'audio'/'imports'/job).glob('*.wav'))),2)

    async def test_upload_metadata_written_before_publication_and_retry_is_immutable(self):
        from mutagen.wave import WAVE
        from mutagen.id3 import TIT2, TALB
        job = uuid.uuid4().hex
        files = []
        for name in ("01 Morning.wav", "02 Story.wav"):
            path = self.root / name
            path.write_bytes(wave_bytes())
            original = WAVE(path)
            original.add_tags()
            original.tags.add(TIT2(encoding=3, text="Disc track"))
            original.tags.add(TALB(encoding=3, text="Original album"))
            original.save()
            files.append({"name": name, "path": str(path)})
        preview = await self.importer.prepare(job, files, "Test upload")
        first, second = preview["tracks"]
        self.assertEqual((first["name"], first["album"]), ("Disc track", "Original album"))
        entries = [{"upload_id": job, "track_id": r["id"]} for r in preview["tracks"]]
        entries[0]["tags"] = {"title": "早安", "album": "第一册"}
        await self.library.resolve_tracks(entries, [])
        target = self.root / "audio" / "imports" / job
        for row, title, album in ((first, "早安", "第一册"), (second, "Disc track", "Original album")):
            metadata = await inspect_audio(target / row["filename"], row["filename"])
            self.assertEqual((metadata["name"], metadata["album"]), (title, album))
        self.assertEqual((await inspect_audio(self.root / first["filename"], first["filename"]))["name"], "Disc track")
        await self.library.resolve_tracks(entries, [])
        entries[0]["tags"]["title"] = "Different"
        with self.assertRaises(UploadTagProblem):
            await self.library.resolve_tracks(entries, [])

    async def test_tag_write_failure_keeps_recoverable_preview(self):
        from unittest.mock import patch
        job = uuid.uuid4().hex
        file = self.root / "Morning.wav"
        file.write_bytes(wave_bytes())
        preview = await self.importer.prepare(job, [{"name": file.name, "path": str(file)}], "Family")
        edits = {preview["tracks"][0]["id"]: {"album": "Spring"}}
        with patch("listening.imports._fill_missing_tags", side_effect=UploadTagProblem("tag_write_failed")):
            with self.assertRaises(UploadTagProblem):
                await self.importer.publish_audio(job, edits)
        self.assertEqual(self.importer.job(job)["status"], "preview")
        self.assertFalse(list((self.root / "audio" / "imports").iterdir()))
        self.assertTrue(await self.importer.publish_audio(job, edits))

    async def test_retag_existing_upload_shared_identity_stale_edit_and_retry(self):
        import json
        from mutagen.wave import WAVE
        from mutagen.id3 import TPE1
        batch = uuid.uuid4().hex
        folder = self.importer.audio_root / "imports" / batch
        folder.mkdir(parents=True)
        source = folder / "100% Story.wav"
        source.write_bytes(wave_bytes())
        audio = WAVE(source)
        audio.add_tags()
        audio.tags.add(TPE1(encoding=3, text="Original artist"))
        audio.save()
        marker = folder / ".import-manifest.json"
        marker.write_text(json.dumps({"job_id": batch, "files": [source.name]}))
        pm = track(1)["provider_mappings"][0]
        pm["item_id"] = source.relative_to(self.importer.audio_root).as_posix()
        uri = self.library.tag_source({"provider_mappings":[pm]})
        initial = self.library.file_tags(uri)
        body = {"uri":uri, "revision":initial["revision"], "tags":{"title":"早安", "album":"第一册"}}
        saved = await self.library.edit_tags(body)
        self.assertEqual((saved["title"], saved["album"]), ("早安", "第一册"))
        shared = dict(track(1), name="Old title", album={"name": "Old album"}, provider_mappings=[pm])
        for name in ("Morning", "Evening"):
            playlist = self.ma.playlist(name)
            self.ma.rows[playlist["item_id"]] = [shared]
            detail = await self.library.detail(playlist["uri"])
            row = detail["tracks"][0]
            self.assertEqual((row["uri"], row["name"], row["album"]), (shared["uri"], "早安", "第一册"))
        self.assertEqual(await self.library.edit_tags(body), saved)
        await self.assert_problem("tag_conflict", self.library.edit_tags(dict(body, tags={"title":"Stale"})))
        playlist_body = self.body(uri=detail["uri"], name=detail["name"], revision=detail["revision"],
                                  tracks=[{"uri":row["uri"], "tag_revision":row["tag_revision"], "tags":{"album":"New"}}])
        original_sync = self.library.sync_track_tags
        self.library.sync_track_tags = AsyncMock(side_effect=LibraryProblem("tag_sync_pending"))
        await self.assert_problem("tag_sync_pending", self.library.save(playlist_body))
        self.library.sync_track_tags = original_sync
        result = await self.library.save(playlist_body)
        self.assertEqual(result["tracks"][0]["album"], "New")
        self.assertEqual(await self.library.save(playlist_body), result)
        await self.assert_problem("tag_conflict", self.library.save(dict(playlist_body, operation_id=uuid.uuid4().hex)))
        saved = self.library.file_tags(uri)
        cleared = await self.library.edit_tags(dict(body, revision=saved["revision"], tags={"album":""}))
        self.assertEqual((cleared["album"], cleared["title"]), ("", "早安"))
        self.assertEqual(str(WAVE(source).tags["TPE1"]), "Original artist")
        for bad in [uri.replace("files://", "other://"), uri.replace("100%25 Story", "unknown"),
                    uri.replace("100%25%20Story", "../other"), "library://track/1"]:
            if bad != uri:
                with self.assertRaises(LibraryProblem):
                    self.library.file_tags(bad)
        source.unlink()
        source.symlink_to(marker)
        with self.assertRaises(LibraryProblem):
            self.library.file_tags(uri)

    async def test_filesystem_and_symlink_capabilities(self):
        path=self.root/'audio'/'Old.m3u8';path.write_text('#EXTM3U\n')
        item=self.ma.playlist(name='Old.m3u8',kind='filesystem_local')
        detail=await self.library.detail(item['uri'])
        self.assertTrue(detail['editable']);self.assertFalse(detail['rename'])
        await self.assert_problem('rename_unsupported',self.library.save(self.body(uri=item['uri'],revision=detail['revision'])))
        path.unlink();outside=self.root/'outside.m3u8';outside.write_text('private');path.symlink_to(outside)
        self.assertFalse((await self.library.detail(item['uri']))['deletable'])

    async def test_alias_comparison_preserves_ma_provider_track_identity(self):
        a={'aliases':['library://track/1','files://track/1.wav']};b={'aliases':['files://track/1.wav']}
        self.assertTrue(same_tracks([a],[b]));self.assertFalse(same_tracks([a],[]))

    async def test_existing_learning_snapshot_is_unchanged_by_edit(self):
        result=await self.library.save(self.body());state=self.engine._plans['plan_1']
        state['config']['playlist_uri']=result['uri'];state['draft']['playlist_uri']=result['uri']
        state['progress']['snapshot']=[track(1),track(2)];state['progress']['position_seconds']=4
        before=copy.deepcopy(state)
        await self.library.save(self.body(uri=result['uri'],revision=result['revision'],tracks=[{'uri':'library://track/3'}]))
        self.assertEqual(state,before)

    async def test_delete_provider_alias_with_encoded_or_plain_filename_is_blocked(self):
        path=self.root/'audio'/'Family stories.m3u8';path.write_text('#EXTM3U\n')
        item=self.ma.playlist(name=path.name,kind='filesystem_local');detail=await self.library.detail(item['uri'])
        for uri in ['files://playlist/Family stories.m3u8','files://playlist/Family%20stories.m3u8']:
            self.engine._plans['plan_1']['config']['playlist_uri']=uri
            await self.assert_problem('in_use',self.library.delete(detail))
        self.assertTrue(path.exists())

    async def test_empty_playlist_can_be_created_without_add_task(self):
        result=await self.library.save(self.body(tracks=[]))
        self.assertEqual(result['tracks'],[])
        self.assertFalse(any(c=='music/playlists/add_playlist_tracks' for c,_ in self.ma.calls))

    async def test_indexing_identity_changes_are_verified_by_ma_not_name(self):
        original=track(1);expected={'uri':'files://track/copy.wav','aliases':['files://track/copy.wav']}
        self.library.raw_item=AsyncMock(return_value={**original,'provider_mappings':original['provider_mappings']+[{'provider_instance':'files','item_id':'copy.wav'}]})
        self.assertTrue(await self.library.matches([{'uri':'library://track/1','aliases':['library://track/1']}],[expected]))
        self.assertFalse(await self.library.matches([{'uri':'library://track/2','aliases':['library://track/2']}],[expected]))

    async def test_delete_does_not_race_an_unconfirmed_background_mutation(self):
        result=await self.library.save(self.body())
        self.library.receipt({'id':'f'*32,'uri':result['uri'],'phase':'adding','task_id':None})
        await self.assert_problem('uncertain_operation',self.library.delete(result))
        self.assertTrue(self.ma.items)
