"""Standalone composition; no HA, MQTT, real media or real output devices."""
import copy
from datetime import datetime
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening.app import create_app
from listening.config import Config


class StandaloneAppTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "audio").mkdir()
        self.calls = []
        fake = web.Application()
        fake.router.add_post('/api', self.ma_api)
        self.ma = TestServer(fake)
        await self.ma.start_server()
        self.config = Config(ma_url=str(self.ma.make_url('/')), ma_token='fake-private-token',
            ha_url='', public_url='http://listening.test:19098', player_id='', provider_id='filesystem_local--test',
            audio_root=self.root/'audio', data_dir=self.root/'private', auth_mode='local')
        self.app = await create_app(self.config, background=False)
        self.now = datetime(2026, 11, 9, 17, 0, tzinfo=ZoneInfo('UTC'))
        self.app['engine']._now = lambda: self.now
        self.client = TestClient(TestServer(self.app), cookie_jar=aiohttp.CookieJar(unsafe=True))
        await self.client.start_server()
        self.headers = {'Origin':self.config.public_url, 'X-Requested-With':'EnglishListening'}

    async def asyncTearDown(self):
        await self.client.close()
        await self.ma.close()
        self.temp.cleanup()

    async def ma_api(self, request):
        self.assertEqual(request.headers.get('Authorization'), 'Bearer fake-private-token')
        body = await request.json()
        cmd, args = body['command'], body.get('args', {})
        self.calls.append((cmd, args))
        def player(identity):
            return {'player_id':identity, 'provider':'airplay' if identity == 'network-speaker' else 'sendspin', 'type':'player',
                'available':True, 'enabled':True, 'display_name':identity, 'group_members':[],
                'supported_features':['volume_set'], 'volume_level':15, 'state':'idle'}
        if cmd == 'players/all':
            return web.json_response([player('stable-web'), player('dedicated-web'), player('network-speaker')])
        if cmd == 'players/get':
            return web.json_response(player(args['player_id']))
        if cmd == 'player_queues/get':
            return web.json_response({'queue_id':args['queue_id'], 'available':True, 'state':'idle'})
        if cmd == 'music/playlists/library_items':
            return web.json_response([{'uri':'library://playlist/1','name':'Stories','item_id':'1'}])
        if cmd == 'music/playlists/playlist_tracks':
            return web.json_response([{'uri':'library://track/1','name':'Hello','duration':10}])
        if cmd == 'players/cmd/volume_set':
            return web.json_response(None)
        return web.json_response({'error_code':'unexpected'}, status=400)

    async def claim(self):
        r = await self.client.post('/auth/setup', headers=self.headers,
            json={'username':'family','password':'a-long-test-password'})
        self.assertEqual(r.status,201,await r.text())

    async def test_history_snapshot_keeps_daily_rounding_and_plan_identity(self):
        self.assertEqual((await self.client.get('/api/history')).status, 401)
        await self.claim()
        db = self.app['store']
        self.app['engine'].history_since = '2026-11-07T00:00:00Z'
        with db.write_transaction() as tx:
            tx.executemany("INSERT OR REPLACE INTO listening_history VALUES (?,?,?,?)", [
                ('2026-10-28', 'outside', 45, 0),
                ('2026-11-08', 'old', 0, 14.5),
                ('2026-11-09', 'plan_1', 20.4, 10.6),
                ('2026-11-09', 'plan_2', 30.45, 0.8),
                ('2026-11-09', 'plan_3', 0, 0),
            ])
        response = await self.client.get('/api/history')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        data = await response.json()
        self.assertEqual(data['days'][-1], dict(date='2026-11-09', scheduled=51, manual=11))
        self.assertEqual(data['by_plan']['2026-11-09'], [
            dict(plan_id='plan_1', scheduled=20, manual=10),
            dict(plan_id='plan_2', scheduled=31, manual=1),
        ])
        self.assertEqual(data['by_plan']['2026-11-08'], [dict(plan_id='old', scheduled=0, manual=14)])
        self.assertEqual(data['days'][-3]['manual'], 0)
        self.assertIsNone(data['days'][-4]['manual'])
        self.assertNotIn('2026-10-28', data['by_plan'])
        earlier = await (await self.client.get('/api/history?end=2026-11-08')).json()
        self.assertNotIn('2026-11-09', earlier['by_plan'])
        self.assertEqual(earlier['by_plan']['2026-10-28'][0]['scheduled'], 45)
        self.assertEqual(db.listening_totals('2026-11-09', '2026-11-09')['2026-11-09'], (51, 11))

    async def test_plan_directory_archive_clone_and_restart(self):
        from listening.engine import Engine
        await self.claim()
        plans = '/api/plans'
        async def post(path, body):
            return await self.client.post(path, json=body, headers=self.headers)
        self.assertEqual(await (await self.client.get(plans+'?scope=managed')).json(), [])
        engine = self.app['engine']
        original = engine.get_plan('plan_3')['config']
        original.update(player_id='network-speaker', playlist_uri='library://playlist/1', enabled=True)
        saved = await engine.save_plan('plan_3', config=original)
        schedule = plans+'/plan_3/schedule'
        self.assertEqual((await post(schedule, {'expected_revision':99,'enabled':False})).status, 400)
        paused = await (await post(schedule, {'expected_revision':saved['revision'],'enabled':False})).json()
        self.assertEqual(paused['config'], {**original, 'enabled':False})
        archive = await (await post(plans+'/plan_3/cancel', {'expected_revision':paused['revision']})).json()
        self.assertEqual(archive['archived']['reason'], 'cancelled')
        self.assertEqual(archive['actions'], [])
        frozen = self.app['store'].get('plan:plan_3')
        self.assertEqual((await post(plans+'/plan_3/command', {'action':'reset'})).status, 400)
        self.assertEqual((await post(plans+'/plan_3/save', {'config':original})).status, 400)
        create = {'id':'plan_'+'a'*32, 'config':{**paused['config'], 'name':'New plan'}}
        create['source_id'] = 'plan_3'
        for _ in range(2):
            response = await post(plans, create)
            self.assertEqual(response.status,201,await response.text())
        restarted = Engine(self.app['store'], self.app['ma'], '', plan_management=True)
        self.assertEqual(self.app['store'].get('plan:plan_3'), frozen)
        self.assertEqual(restarted.get_plan(create['id'])['config'], create['config'])
        self.assertIsNone(restarted.get_plan(create['id'])['session'])
        self.assertFalse(restarted.get_plan(create['id'])['progress']['completed'])
        self.assertEqual(len(await (await self.client.get(plans+'?scope=managed')).json()), 2)

    async def test_dated_pause_survives_restart_and_resumes_once_at_local_midnight(self):
        from listening.engine import Engine
        await self.claim()
        engine = self.app["engine"]
        original = engine.get_plan("plan_3")["config"]
        original.update(player_id="network-speaker", playlist_uri="library://playlist/1", enabled=True)
        saved = await engine.save_plan("plan_3", config=original)

        async def pause(day):
            return await self.client.post("/api/plans/plan_3/schedule", headers=self.headers, json={
                "enabled": False, "expected_revision": saved["revision"], "resume_on": day})

        for bad in ("2026-11-09", "2026-02-31", "20261111", False):
            self.assertEqual((await pause(bad)).status, 400)
        paused = await (await pause("2026-11-11")).json()
        self.assertIsNone(paused["next_run"])
        self.assertEqual(paused["resume_on"], "2026-11-11")
        self.now = datetime(2026, 11, 10, 23, 59, tzinfo=ZoneInfo("Asia/Shanghai"))
        restarted = Engine(self.app["store"], self.app["ma"], "", timezone="Asia/Shanghai",
                           plan_management=True, now=lambda: self.now)
        await restarted.tick()
        self.assertFalse(restarted.get_plan("plan_3")["config"]["enabled"])
        self.now = self.now.replace(day=11, hour=0, minute=0)
        await restarted.tick()
        await restarted.tick()
        active = restarted.get_plan("plan_3")
        self.assertEqual(active["config"], saved["config"])
        self.assertEqual(active["progress"], saved["progress"])
        self.assertIsNone(active["resume_on"])
        self.assertEqual(active["revision"], paused["revision"] + 1)
        self.assertEqual(active["next_run"], "2026-11-11T18:00:00+08:00")

    async def test_manual_resume_does_not_backfill_and_date_may_be_removed(self):
        engine = self.app["engine"]
        settings = engine.get_plan("plan_3")["config"]
        settings.update(player_id="network-speaker", playlist_uri="library://playlist/1", enabled=True)
        saved = await engine.save_plan("plan_3", config=settings)
        paused = await engine.set_schedule("plan_3", False, saved["revision"], resume_on="2026-11-10")
        paused = await engine.set_schedule("plan_3", False, paused["revision"])
        self.now = self.now.replace(day=10, hour=18, minute=5)
        await engine.tick()
        self.assertFalse(engine.get_plan("plan_3")["config"]["enabled"])
        await engine.set_schedule("plan_3", True, paused["revision"])
        self.calls.clear()
        await engine.tick()
        self.assertFalse(self.calls)
        self.assertIsNone(engine.get_plan("plan_3")["session"])

    async def test_public_shell_private_library_and_one_time_owner_claim(self):
        self.assertEqual((await self.client.get('/')).status,200)
        self.assertEqual((await self.client.get('/static/plan-card.js')).status,200)
        self.assertEqual((await self.client.get('/api/plans')).status,401)
        library = await self.client.get('/library',allow_redirects=False)
        self.assertEqual(library.status,302)
        await self.claim()
        self.assertFalse((self.config.data_dir/'setup-code.txt').exists())
        self.assertEqual((await self.client.get('/library')).status,200)
        context = await (await self.client.get('/api/context')).json()
        self.assertEqual(context['auth_mode'],'local')
        self.assertFalse(context.get('scheduling_locked', False))
        self.assertEqual(context['library_url'],'/library')
        self.assertNotIn('fake-private-token',str(context))
        self.assertIsNone(self.app['bridge'])
        second = await self.client.post('/auth/setup',headers=self.headers,
            json={'username':'other','password':'a-long-test-password'})
        self.assertEqual(second.status,409)
        self.assertEqual(self.calls,[])

    async def test_public_icons_and_local_page_metadata_need_no_media_or_auth_changes(self):
        assets = {'favicon-16.png':16, 'favicon-32.png':32,
                  'apple-touch-icon.png':180, 'icon-192.png':192, 'icon-512.png':512}
        for name, size in assets.items():
            response = await self.client.get('/static/icons/'+name)
            self.assertEqual(response.status,200,name)
            self.assertEqual(response.content_type,'image/png')
            data = await response.read()
            self.assertEqual(data[:8],b'\x89PNG\r\n\x1a\n')
            self.assertEqual(tuple(int.from_bytes(data[offset:offset+4],'big')
                                   for offset in (16,20)),(size,size))
        for asset in ('home-screen.js', 'home-screen.css'):
            response = await self.client.get('/static/' + asset)
            self.assertEqual(response.status, 200, asset)
        vector = await self.client.get('/static/icons/favicon.svg')
        self.assertEqual(vector.status,200)
        self.assertEqual(vector.content_type,'image/svg+xml')
        self.assertIn('viewBox="0 0 512 512"',await vector.text())
        self.assertEqual((await self.client.get('/api/plans')).status,401)
        await self.claim()
        for path in ('/','/receiver','/library'):
            page = await self.client.get(path)
            self.assertEqual(page.status,200,path)
            html = await page.text()
            self.assertIn('href="/static/icons/favicon.svg"',html)
            self.assertIn('rel="apple-touch-icon"',html)
            if path == '/':
                self.assertIn('sizes="192x192" href="/static/icons/icon-192.png"', html)
                self.assertIn('href="/static/home-screen.css"', html)
                self.assertIn('id="home-screen-link"', html)
            self.assertNotIn('href="data:,"',html)
            self.assertNotIn('rel="manifest"',html)
            self.assertNotIn('apple-mobile-web-app-title',html)
        self.assertEqual(self.calls,[])

    async def test_no_output_never_falls_back_to_stable_web(self):
        await self.claim()
        state = await (await self.client.get('/api/player?plan_id=plan_1')).json()
        self.assertFalse(state['available'])
        self.assertEqual(self.calls,[])
        r = await self.client.post('/api/plans/plan_1/command',headers=self.headers,json={'action':'play'})
        self.assertEqual(r.status,400)
        self.assertEqual(self.calls,[])

    async def test_plan_catalog_uses_confirmed_creation_receipts(self):
        await self.claim()
        async def catalog():
            return await (await self.client.get('/api/playlists')).json()
        item, = await catalog()
        self.assertFalse(item['created_by_listening'])
        self.app['store'].set('playlist-operation:fixture', {
            'phase': 'done', 'original': None, 'uri': item['uri']})
        created, = await catalog()
        self.assertTrue(created['created_by_listening'])

    async def test_estimate_preview_is_read_only_and_reuses_durations(self):
        await self.claim()
        uri = "library://playlist/1"
        path = "/api/plans/plan_1/estimate"
        original = self.app["engine"].get_plan("plan_1")
        for rounds in (2, 3):
            response = await self.client.post(path, headers=self.headers, json={
                "playlist_uri": uri, "track_repeats": 2, "group_rounds": rounds})
            self.assertEqual(response.status, 200)
            result = await response.json()
            self.assertEqual((result["done"], result["total"]), (0, 20 * rounds))
        self.assertEqual(sum(cmd == "music/playlists/playlist_tracks" for cmd, _ in self.calls), 1)
        self.assertEqual(self.app["engine"].get_plan("plan_1"), original)

    async def test_full_output_catalog_and_enabled_save_are_available_without_audio(self):
        await self.claim()
        self.assertEqual(len(await (await self.client.get('/api/playlists')).json()),1)
        devices = await (await self.client.get('/api/players')).json()
        self.assertEqual({p['player_id'] for p in devices['players']},
                         {'stable-web', 'dedicated-web', 'network-speaker'})
        network = next(player for player in devices['players'] if player['player_id'] == 'network-speaker')
        self.assertEqual(network['protocol'], 'AirPlay')
        plans = await (await self.client.get('/api/plans')).json()
        self.assertTrue(all(not p['config']['enabled'] for p in plans))
        cfg = copy.deepcopy(plans[0]['config'])
        cfg.update(player_id='network-speaker',playlist_uri='library://playlist/1',enabled=True)
        for day, rule in cfg['days'].items():
            rule.update(enabled=day == 'mon',start='18:00',minutes=30)
        r = await self.client.post('/api/plans/plan_1/save',headers=self.headers,
            json={'config':cfg,'expected_revision':plans[0]['revision']})
        saved = await r.json()
        self.assertEqual(r.status,200,saved)
        self.assertIn('status_message',saved)
        self.assertEqual(saved['config']['player_id'],'network-speaker')
        self.assertTrue(saved['config']['enabled'])
        self.assertEqual(saved['next_run'],'2026-11-09T18:00:00+00:00')
        self.assertTrue(self.app['store'].get('plan:plan_1')['config']['enabled'])
        await self.app['engine'].tick()  # The configured time is still in the future.
        persisted = await (await self.client.get('/api/plans')).json()
        self.assertEqual(persisted[0]['next_run'],saved['next_run'])
        self.assertTrue(persisted[0]['config']['enabled'])
        self.assertTrue(all(not state['config']['enabled'] for state in persisted[1:]))
        self.assertFalse(any(c.startswith(('player_queues/','players/cmd/')) for c,_ in self.calls))

        cfg['enabled']=False
        r = await self.client.post('/api/plans/plan_1/save',headers=self.headers,
            json={'config':cfg,'expected_revision':saved['revision']})
        disabled = await r.json()
        self.assertEqual(r.status,200,disabled)
        self.assertFalse(disabled['config']['enabled'])
        self.assertIsNone(disabled['next_run'])
        self.assertFalse(self.app['store'].get('plan:plan_1')['config']['enabled'])
        self.now = self.now.replace(hour=18,minute=1)
        await self.app['engine'].tick()
        self.assertFalse(any(c.startswith(('player_queues/','players/cmd/')) for c,_ in self.calls))

    async def test_session_csrf_and_signout_are_independent_of_ha(self):
        await self.claim()
        self.assertEqual((await self.client.post('/auth/logout',json={})).status,403)
        self.assertEqual((await self.client.post('/auth/logout',headers=self.headers,json={})).status,200)
        self.assertEqual((await self.client.get('/api/plans')).status,401)
        r = await self.client.post('/auth/login',headers=self.headers,
            json={'username':'family','password':'a-long-test-password'})
        self.assertEqual(r.status,200)
        self.assertEqual((await self.client.get('/api/plans')).status,200)
        self.assertEqual(self.calls,[])

    def test_packaged_card_is_identical_to_ha_card(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual((root/'listening/static/plan-card.js').read_bytes(),
            (root/'home-assistant/www/english-listening-plan-card.js').read_bytes())

    async def test_library_management_requires_auth_and_csrf(self):
        self.assertEqual((await self.client.get('/api/library/playlists')).status, 401)
        await self.claim()
        self.assertEqual((await self.client.post('/api/library/delete', json={})).status, 403)
        page = await (await self.client.get('/library')).text()
        self.assertIn('/static/library.js', page)
        self.assertIn('type="file" multiple', page)
        self.assertNotIn('accept=".zip', page)
        self.assertEqual(self.calls, [])

    async def test_standalone_upload_rejects_zip_and_cleans_preview(self):
        await self.claim()
        form = aiohttp.FormData()
        form.add_field('files', b'PK-test-archive', filename='wrong.ZIP', content_type='application/zip')
        response = await self.client.post('/api/uploads', headers=self.headers, data=form)
        self.assertEqual(response.status, 400)
        self.assertEqual((await response.json())['library_error'], 'audio_files_only')
        self.assertEqual(self.app['store'].items('import:'), {})
        self.assertEqual(list((self.config.data_dir/'uploads').iterdir()), [])
        self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
