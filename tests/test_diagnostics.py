"""Diagnostic exports are bounded local reads, not credentials/state backups."""
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from aiohttp import web

from listening.diagnostics import diagnostics_archive
import test_standalone_app as standalone_fixture
from test_engine import FakeMA as QueueFakeMA


class DiagnosticArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = SimpleNamespace(data_dir=self.root, log_files=7, log_max_bytes=10*1024*1024,
                                      log_level="INFO", timezone="UTC")
        (self.root/"logs").mkdir()

    def archive(self, states=()):
        body, metadata = diagnostics_archive(self.config, states)
        return zipfile.ZipFile(io.BytesIO(body)), metadata

    def test_export_has_only_sanitized_known_logs_and_safe_progress(self):
        secret = "private-test-password"
        event = {"event":"test", "password":secret, "authorization":"Bearer private-test-token",
                 "request_id":"request-1", "plan_id":"plan_1", "session_id":"session-1"}
        (self.root/"logs/listening.jsonl").write_text(json.dumps(event)+"\n")
        (self.root/"logs/listening.jsonl.6").write_text('{"event":"oldest"}\n')
        (self.root/"logs/listening.jsonl.7").write_text('{"event":"outside-retention"}\n')
        (self.root/"config.json").write_text(secret)
        (self.root/"listening.sqlite3").write_text(secret)
        states = [{"id":"plan_1", "revision":2, "config":{"name":secret,"player_id":"private-device-mac", "playlist_uri":secret, "enabled":True},
                   "progress":{"track_name":secret,"track_index":1,"repeat_index":1,"round_index":0,"position":3.5},
                   "session":{"id":"session-1","status":"paused","remaining_seconds":25}}]
        archive, metadata = self.archive(states)
        with archive:
            self.assertEqual(set(archive.namelist()),{"report.json","README.txt","logs/listening.jsonl","logs/listening.jsonl.6"})
            exported = b"".join(archive.read(name) for name in archive.namelist()).decode()
            for value in (secret,"private-test-token","private-device-mac","outside-retention"):
                self.assertNotIn(value, exported)
            report = json.loads(archive.read("report.json"))
            self.assertEqual(report["plans"][0]["session"]["id"],"session-1")
            self.assertEqual(report["plans"][0]["progress"]["position"],3.5)
            self.assertEqual(report["logging"]["files"],7)
            record = json.loads(archive.read("logs/listening.jsonl"))
            self.assertEqual(record["request_id"],"request-1")
        self.assertEqual(metadata["records_exported"],2)

    def test_export_ignores_symlinks_and_partial_or_malformed_records(self):
        private = self.root/"outside.txt"
        private.write_text('{"event":"should-never-read"}\n')
        (self.root/"logs/listening.jsonl.1").symlink_to(private)
        (self.root/"logs/listening.jsonl").write_bytes(b'{"event":"valid"}\nnot json\n{"event":"partial"')
        archive, metadata = self.archive()
        with archive:
            text = b"".join(archive.read(name) for name in archive.namelist()).decode()
            self.assertNotIn("should-never-read",text)
            self.assertNotIn("partial",archive.read("logs/listening.jsonl").decode())
        self.assertEqual(metadata["records_exported"],1)
        self.assertEqual(metadata["records_skipped"],2)
        (self.root/"logs/listening.jsonl").unlink()
        (self.root/"logs/listening.jsonl.1").unlink()
        (self.root/"logs").rmdir()
        (self.root/"logs").symlink_to(self.root,target_is_directory=True)
        archive, metadata = self.archive()
        with archive:
            self.assertEqual(set(archive.namelist()),{"report.json","README.txt"})
        self.assertEqual(metadata["log_files_exported"],0)

    @unittest.skipUnless(hasattr(os,"mkfifo"),"FIFO files are POSIX-specific")
    def test_export_skips_fifo_and_hardlinked_log_names(self):
        os.mkfifo(self.root/"logs/listening.jsonl")
        outside = self.root/"private-state"
        outside.write_text('{"event":"private-material"}\n')
        os.link(outside,self.root/"logs/listening.jsonl.1")
        archive, metadata = self.archive()
        with archive:
            self.assertEqual(set(archive.namelist()),{"report.json","README.txt"})
        self.assertEqual(metadata["log_files_exported"],0)

    def test_export_skips_deeply_corrupted_json_and_bounds_expanded_output(self):
        deep = '{"event":"bad","data":' + '['*2000+'0'+']'*2000+'}\n'
        (self.root/'logs/listening.jsonl').write_text(deep+'{"event":"valid"}\n')
        with patch('listening.diagnostics.json.loads',side_effect=[RecursionError('corrupt nesting'),{'event':'valid'}]):
            archive, metadata = self.archive()
        with archive:
            self.assertEqual(metadata['records_skipped'],1)
            self.assertEqual(metadata['records_exported'],1)
        self.config.log_max_bytes=32;self.config.log_files=1
        (self.root/'logs/listening.jsonl').write_text('{"password":"a"}\n'*3)
        archive, metadata = self.archive()
        with archive:
            self.assertLessEqual(len(archive.read('logs/listening.jsonl')),32)
        self.assertTrue(metadata['truncated'])


class DiagnosticHTTPTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = standalone_fixture.StandaloneAppTests.asyncSetUp
    asyncTearDown = standalone_fixture.StandaloneAppTests.asyncTearDown
    ma_api = standalone_fixture.StandaloneAppTests.ma_api
    claim = standalone_fixture.StandaloneAppTests.claim

    async def test_export_requires_auth_and_csrf_and_never_calls_ma(self):
        response = await self.client.post('/api/diagnostics/export',headers=self.headers,json={})
        self.assertEqual(response.status,401)
        await self.claim()
        response = await self.client.post('/api/diagnostics/export',json={})
        self.assertEqual(response.status,403)
        response = await self.client.post('/api/diagnostics/export',headers=self.headers,json={})
        self.assertEqual(response.status,200,await response.text() if response.status!=200 else "")
        self.assertEqual(response.content_type,'application/zip')
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        with zipfile.ZipFile(io.BytesIO(await response.read())) as archive:
            self.assertIn('report.json',archive.namelist())
            self.assertNotIn('fake-private-token',str([archive.read(name) for name in archive.namelist()]))
        again = await self.client.post('/api/diagnostics/export',headers=self.headers,json={})
        self.assertEqual(again.status,429)
        self.assertEqual(self.calls,[])

    async def test_request_correlation_round_trip_without_body_or_query_echo(self):
        await self.claim()
        response = await self.client.post('/api/plans/plan_1/command',headers={**self.headers,'X-Request-ID':'browser-action-123'},json={'action':'skip_today'})
        self.assertEqual(response.status,200)
        self.assertEqual(response.headers['X-Request-ID'],'browser-action-123')
        response = await self.client.get('/api/plans?private=do-not-log',headers={'X-Request-ID':'invalid/request/id'})
        self.assertEqual(response.status,200)
        self.assertRegex(response.headers['X-Request-ID'],r'^[0-9a-f]{32}$')

    async def test_repeated_unexpected_polling_errors_are_throttled_with_context(self):
        await self.claim()
        class DiagnosticTestBug(RuntimeError):
            pass
        with patch.object(self.app['engine'],'states',side_effect=DiagnosticTestBug('test defect')):
            with self.assertLogs('listening.events',level='INFO') as captured:
                for index in range(3):
                    response = await self.client.get('/api/plans',headers={'X-Request-ID':f'failure-{index}'})
                    self.assertEqual(response.status,500)
                    self.assertEqual(response.headers['X-Request-ID'],f'failure-{index}')
        events = [record for record in captured.records if getattr(record,'event_name',None)=='http.unexpected_error']
        self.assertEqual(len(events),1)
        self.assertEqual(events[0].event_fields['request_id'],'failure-0')
        self.assertEqual(events[0].event_fields['route'],'api.plans')


class HTTPLogTrimTests(unittest.IsolatedAsyncioTestCase):
    """Exercise the HTTP boundary, real engine and real MA adapter on loopback."""
    asyncSetUp = standalone_fixture.StandaloneAppTests.asyncSetUp
    asyncTearDown = standalone_fixture.StandaloneAppTests.asyncTearDown
    claim = standalone_fixture.StandaloneAppTests.claim

    async def ma_api(self, request):
        body = await request.json()
        command, args = body['command'], body.get('args', {})
        self.calls.append((command, args))
        if getattr(self,'fail_player_reads',False) and command in {'players/get','players/all'}:
            return web.Response(text='upstream fixture failure',status=503)
        if not hasattr(self, 'queue_backend'):
            self.queue_backend = QueueFakeMA()
        if command == 'player_queues/get':
            result = await self.queue_backend.queue(args['queue_id'])
        elif command == 'player_queues/items':
            result = await self.queue_backend.queue_items(args['queue_id'])
        elif command == 'music/playlists/playlist_tracks':
            result = await self.queue_backend.playlist_tracks('library://playlist/1')
        elif command == 'players/all':
            result = [{'player_id':'private-fake-output', 'display_name':'Private device',
                       'available':True, 'enabled':True, 'provider':'sendspin'}]
        elif command == 'players/get':
            result = {'player_id':args['player_id'],'available':True,'volume_level':15}
        else:
            result = await self.queue_backend.call(command, args)
        return web.json_response(result)

    async def test_distinct_authenticated_failures_always_keep_both_final_outcomes(self):
        await self.claim()
        identities = ['explicit-failure-one', 'explicit-failure-two']
        with self.assertLogs('listening.events', level='INFO') as captured:
            for identity in identities:
                response = await self.client.post('/api/plans/plan_1/command',
                    headers={**self.headers,'X-Request-ID':identity}, json={'action':'play'})
                self.assertEqual(response.status,400)
        for event in ('command_result', 'http.action_result'):
            records = [record for record in captured.records if record.event_name == event]
            self.assertEqual([record.event_fields['request_id'] for record in records], identities)
            self.assertTrue(all(record.levelname == 'WARNING' for record in records))
        self.assertEqual(self.calls,[])

    async def test_pre_engine_validation_failures_keep_per_request_http_fallback(self):
        await self.claim()
        with self.assertLogs('listening.events', level='INFO') as captured:
            for identity in ('invalid-action-one', 'invalid-action-two'):
                response = await self.client.post('/api/plans/plan_1/command',
                    headers={**self.headers,'X-Request-ID':identity}, json=[])
                self.assertEqual(response.status,400)
        self.assertEqual([record.event_name for record in captured.records], ['http.action_result']*2)
        self.assertEqual([record.event_fields['request_id'] for record in captured.records],
                         ['invalid-action-one', 'invalid-action-two'])

    async def test_unexpected_domain_failure_has_one_stack_and_each_http_outcome(self):
        await self.claim()
        with patch.object(self.app['engine'],'_command_impl',side_effect=RuntimeError('unexpected implementation fault')):
            with self.assertLogs('listening.events',level='INFO') as captured:
                for identity in ('domain-bug-one','domain-bug-two'):
                    response = await self.client.post('/api/plans/plan_1/command',
                        headers={**self.headers,'X-Request-ID':identity},json={'action':'play'})
                    self.assertEqual(response.status,500)
        stacks = [record for record in captured.records if record.event_fields.get('error')]
        self.assertEqual([record.event_name for record in stacks],['command_result']*2)
        self.assertTrue(all(record.levelname == 'ERROR' for record in stacks))
        self.assertEqual(sum(record.event_name == 'http.action_result' for record in captured.records),2)
        self.assertFalse(any(record.event_name == 'http.unexpected_error' for record in captured.records))

    async def test_unexpected_pre_domain_failure_keeps_http_stack_for_each_user_request(self):
        await self.claim()
        with patch('listening.app.save_options',side_effect=RuntimeError('unexpected request validation fault')):
            with self.assertLogs('listening.events',level='INFO') as captured:
                for identity in ('validation-bug-one','validation-bug-two'):
                    response = await self.client.post('/api/plans/plan_1/save',
                        headers={**self.headers,'X-Request-ID':identity},json={})
                    self.assertEqual(response.status,500)
        errors = [record for record in captured.records if record.event_name == 'http.unexpected_error']
        self.assertEqual([record.event_fields['request_id'] for record in errors],
                         ['validation-bug-one','validation-bug-two'])
        self.assertTrue(all(record.event_fields.get('error') for record in errors))
        self.assertEqual(sum(record.event_name == 'http.action_result' for record in captured.records),2)

    async def test_successful_save_uses_domain_summary_and_keeps_transport_at_debug(self):
        await self.claim()
        config = self.app['engine'].get_plan('plan_1')['config']
        config.update(player_id='private-fake-output',playlist_uri='library://playlist/1')
        await self.app['engine'].save_plan('plan_1',config=config)
        state = self.app['engine'].get_plan('plan_1')
        with self.assertLogs('listening.events', level='DEBUG') as captured:
            response = await self.client.post('/api/plans/plan_1/save',
                headers={**self.headers,'X-Request-ID':'save-summary'},
                json={'config':state['config'],'expected_revision':state['revision']})
            self.assertEqual(response.status,200,await response.text())
        summaries = [record for record in captured.records if record.levelname == 'INFO']
        self.assertEqual([record.event_name for record in summaries],['plan_saved'])
        transport = [record for record in captured.records if record.event_name.startswith('http.')]
        self.assertEqual([record.levelname for record in transport],['DEBUG','DEBUG'])

    async def test_manual_device_refresh_has_one_info_result_when_no_domain_event(self):
        await self.claim()
        with self.assertLogs('listening.events', level='DEBUG') as captured:
            response = await self.client.get('/api/players',headers={'X-Request-ID':'explicit-refresh'})
            self.assertEqual(response.status,200)
        info = [record for record in captured.records if record.levelname == 'INFO']
        self.assertEqual([record.event_name for record in info],['http.action_result'])
        self.assertEqual(info[0].event_fields['action'],'refresh_players')

    async def test_failed_automatic_player_polls_coalesce_but_explicit_refreshes_do_not(self):
        await self.claim()
        config = self.app['engine'].get_plan('plan_1')['config']
        config.update(player_id='private-fake-output',playlist_uri='library://playlist/1')
        await self.app['engine'].save_plan('plan_1',config=config)
        self.fail_player_reads = True
        with self.assertLogs('listening.events',level='WARNING') as captured:
            for identity in ('automatic-poll-one','automatic-poll-two'):
                response = await self.client.get('/api/player?plan_id=plan_1',headers={'X-Request-ID':identity})
                self.assertEqual(response.status,400)
            for identity in ('manual-refresh-one','manual-refresh-two'):
                response = await self.client.get('/api/players',headers={'X-Request-ID':identity})
                self.assertEqual(response.status,400)
        ma = [record for record in captured.records if record.event_name == 'ma.result']
        self.assertEqual([record.event_fields['request_id'] for record in ma],
                         ['automatic-poll-one','manual-refresh-one','manual-refresh-two'])
        self.assertTrue(ma[0].event_fields['background_poll'])
        self.assertTrue(all(not record.event_fields.get('background_poll') for record in ma[1:]))
        http = [record for record in captured.records if record.event_name == 'http.action_result']
        self.assertEqual([record.event_fields['request_id'] for record in http],
                         ['manual-refresh-one','manual-refresh-two'])

    async def test_slow_status_poll_records_latency_without_query(self):
        await self.claim()
        with patch("listening.app.time") as clock, self.assertLogs("listening.events", level="WARNING") as logs:
            clock.perf_counter.side_effect = [1, 14, 17, 32]
            for _ in range(2):
                response = await self.client.get("/api/plans?hint=private-note")
                self.assertEqual(response.status, 200)
        events = [r.event_fields for r in logs.records if r.event_name == "http.slow_poll"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["elapsed_ms"], 13000)
        self.assertNotIn("private-note", str(events))

    async def test_play_and_pause_keep_compact_info_history_with_real_adapter(self):
        await self.claim()
        engine = self.app['engine']
        config = engine.get_plan('plan_1')['config']
        config.update(player_id='private-fake-output',playlist_uri='library://playlist/1')
        await engine.save_plan('plan_1',config=config)
        await engine.tick()  # Apply the fixture's date change before measuring a control action.
        with self.assertLogs('listening.events', level='DEBUG') as played:
            response = await self.client.post('/api/plans/plan_1/command',
                headers={**self.headers,'X-Request-ID':'compact-play'},json={'action':'play'})
            self.assertEqual(response.status,200,await response.text())
            await engine.tick()
        info = [record for record in played.records if record.levelno >= 20]
        self.assertLessEqual(len(info),3,[(record.event_name,record.levelname) for record in info])
        self.assertEqual(sum(record.event_name == 'command_result' for record in info),1)
        self.assertEqual(sum(record.event_name == 'track_started' for record in info),1)
        self.assertTrue(all(record.levelname == 'DEBUG' for record in played.records if record.event_name.startswith(('ma.','http.'))))
        with self.assertLogs('listening.events', level='DEBUG') as paused:
            response = await self.client.post('/api/plans/plan_1/command',
                headers={**self.headers,'X-Request-ID':'compact-pause'},json={'action':'pause'})
            self.assertEqual(response.status,200,await response.text())
        info = [record for record in paused.records if record.levelno >= 20]
        self.assertLessEqual(len(info),3,[(record.event_name,record.levelname) for record in info])
        self.assertEqual(sum(record.event_name == 'command_result' for record in info),1)
        self.assertEqual(sum(record.event_name == 'session_paused' for record in info),1)
        self.assertTrue(all(record.levelname == 'DEBUG' for record in paused.records if record.event_name.startswith(('ma.','http.'))))

    async def test_pause_guard_shared_by_command_and_plan_poll_over_http(self):
        await self.claim()
        engine = self.app["engine"]
        config = engine.get_plan("plan_1")["config"]
        config.update(player_id="private-fake-output", playlist_uri="library://playlist/1")
        await engine.save_plan("plan_1", config=config)
        await engine.tick()

        async def send(action):
            response = await self.client.post("/api/plans/plan_1/command",
                                              headers=self.headers, json={"action": action})
            self.assertEqual(response.status, 200)
            return await response.json()

        await send("play")
        await engine.tick()
        paused = await send("pause")
        pending = {"action": "pause", "phase": "pending"}
        self.assertEqual(paused["playback_transition"], pending)
        response = await self.client.get("/api/plans?scope=managed", headers=self.headers)
        other = next(p for p in await response.json() if p["id"] == "plan_1")
        self.assertEqual(other["playback_transition"], pending)
        self.assertEqual(other["actions"], [])
        self.assertEqual((await send("play"))["playback_transition"], pending)
        self.assertEqual(sum(cmd == "player_queues/play_index" for cmd, _ in self.calls), 1)


if __name__ == '__main__':
    unittest.main()
