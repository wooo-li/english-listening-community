"""Adapter audit events use real sanitization and only local fake services."""

import asyncio
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening.auth import CSRF_HEADER
from listening.engine import Engine
from listening.eventlog import JSONFormatter, capture_ma_timings, log_context, log_event, opaque_id
from listening.imports import Importer, ImportProblem
from listening.local_auth import COOKIE_NAME, LocalAuth
from listening.ma import MAError, MusicAssistant
from listening.mqtt_bridge import MQTTBridge
from listening.store import Store
from test_imports import FakeMA as ImportMA, wave_bytes
from test_mqtt import FakeEngine


def rendered(records):
    formatter = JSONFormatter()
    return "\n".join(formatter.format(record) for record in records)


class Response:
    def __init__(self, body="{}", status=200, error=None):
        self.body, self.status, self.error = body, status, error

    async def __aenter__(self):
        if self.error:
            raise self.error
        return self

    async def __aexit__(self, *args):
        return False

    async def text(self):
        return self.body


class Session:
    def __init__(self, response):
        self.response, self.payload = response, None

    def post(self, url, **kwargs):
        self.payload = kwargs["json"]
        return self.response


class MALoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_summary_is_bounded_private_and_scoped_to_calls(self):
        ma = MusicAssistant("http://private.invalid", "private-token", Session(Response("[]")))
        with self.assertNoLogs("listening.events", level="INFO"):
            with capture_ma_timings() as summary:
                await ma.call("players/get", {"player_id": "private-player"})
                with capture_ma_timings() as nested:
                    await ma.call("player_queues/play_media", {"media": ["private-media"]})
                for _ in range(33):
                    await ma.call("players/all")
            await ma.call("players/all")
        self.assertEqual(len(summary["commands"]), 32)
        self.assertEqual(summary["omitted"], 2)
        self.assertEqual(len(nested["commands"]), 1)
        first = summary["commands"][0]
        self.assertEqual(first["command"], "players/get")
        self.assertGreaterEqual(first["elapsed_ms"], 0)
        self.assertLessEqual(first["started_monotonic"], nested["commands"][0]["started_monotonic"])
        self.assertNotIn("private", str((summary, nested)))

    async def test_mutation_once_and_ambient_correlation_without_arguments(self):
        token = "private-ma-token-never-log"
        session = Session(Response(json.dumps({"result": True, "message_id": "server-id"})))
        ma = MusicAssistant("http://private-server.invalid:8095", token, session)
        with self.assertLogs("listening.events", level="DEBUG") as captured:
            with log_context(request_id="request-fixture", plan_id="plan_2", session_id=opaque_id("private-session")):
                self.assertTrue(await ma.call("player_queues/play_media", {
                    "media": ["filesystem://track/private-family-name.mp3"],
                    "queue_id": "private-player", "password": "private-argument",
                }))
        self.assertEqual([record.event_name for record in captured.records], ["ma.request", "ma.result"])
        for record in captured.records:
            self.assertEqual(record.levelname, "DEBUG")
            fields = record.event_fields
            self.assertEqual(fields["request_id"], "request-fixture")
            self.assertEqual(fields["plan_id"], "plan_2")
            self.assertEqual(fields["session_id"], opaque_id("private-session"))
            self.assertEqual(fields["ma_message_id"], session.payload["message_id"])
            self.assertTrue(fields["mutation"])
        result = captured.records[-1].event_fields
        self.assertEqual(result["outcome"], "succeeded")
        self.assertEqual(result["http_status"], 200)
        self.assertGreaterEqual(result["elapsed_ms"], 0)
        output = rendered(captured.records)
        for private in (token, "private-server", "private-family-name", "private-player", "private-argument", "private-session"):
            self.assertNotIn(private, output)

    async def test_queries_only_emit_debug(self):
        ma = MusicAssistant("http://private.invalid", "fixture-token", Session(Response("[]")))
        with self.assertNoLogs("listening.events", level="INFO"):
            self.assertEqual(await ma.call("players/all"), [])
        with self.assertLogs("listening.events", level="DEBUG") as captured:
            await ma.call("player_queues/get", {"queue_id": "private-player"})
        self.assertEqual([record.levelname for record in captured.records], ["DEBUG", "DEBUG"])
        self.assertTrue(all(record.event_fields["mutation"] is False for record in captured.records))

    async def test_successful_mutations_do_not_add_info_transport_records(self):
        ma = MusicAssistant("http://private.invalid", "fixture-token", Session(Response("null")))
        with self.assertNoLogs("listening.events", level="INFO"):
            for command in ("player_queues/clear", "player_queues/repeat", "player_queues/shuffle",
                            "player_queues/autoplay", "player_queues/crossfade", "player_queues/play_media",
                            "player_queues/play_index", "player_queues/pause"):
                await ma.call(command, {"queue_id": "private-player"})

    async def test_distinct_user_requests_each_retain_failed_ma_result(self):
        ma = MusicAssistant("http://private.invalid", "fixture-token", Session(Response("private body", 502)))
        with self.assertLogs("listening.events", level="WARNING") as captured:
            for identity in ("foreground-failure-one", "foreground-failure-two"):
                with log_context(request_id=identity, plan_id="plan_1", session_id="stable-full-session-id"):
                    with self.assertRaises(MAError):
                        await ma.call("player_queues/play_index")
        self.assertEqual(len(captured.records), 2)
        self.assertEqual([record.event_fields["request_id"] for record in captured.records],
                         ["foreground-failure-one", "foreground-failure-two"])
        self.assertEqual(len({record.event_fields["ma_message_id"] for record in captured.records}), 2)
        for record in captured.records:
            self.assertEqual(record.event_fields["http_status"], 502)
            self.assertEqual(record.event_fields["session_id"], "stable-full-session-id")
            self.assertGreaterEqual(record.event_fields["elapsed_ms"], 0)

    async def test_background_http_poll_ids_do_not_disable_failure_throttling(self):
        ma = MusicAssistant("http://private.invalid", "fixture-token", Session(Response("private body", 504)))
        with self.assertLogs("listening.events", level="WARNING") as captured:
            for identity in ("background-http-one", "background-http-two"):
                with log_context(request_id=identity, source="http", background_poll=True):
                    with self.assertRaises(MAError):
                        await ma.call("players/get")
        self.assertEqual(len(captured.records),1)
        self.assertEqual(captured.records[0].event_fields["request_id"],"background-http-one")
        self.assertTrue(captured.records[0].event_fields["background_poll"])

    async def test_only_track_read_rejections_are_classified_as_unreadable(self):
        for command, status, expected in (("music/tracks/get", 400, True),
                                          ("music/tracks/get", 404, True),
                                          ("music/tracks/get", 422, True),
                                          ("music/tracks/get", 403, False),
                                          ("music/tracks/get", 503, False),
                                          ("music/playlists/get", 400, False)):
            ma = MusicAssistant("http://private.invalid", "fixture-token", Session(Response("private path", status)))
            with self.assertRaises(MAError) as caught:
                await ma.call(command)
            self.assertEqual(getattr(caught.exception, "category", None) == "track_unreadable", expected)
            self.assertNotIn("private path", str(caught.exception))

    async def test_failure_categories_preserve_cause_and_not_upstream_content(self):
        cases = [
            (Response("private error body", 503), "http_error", 503, None, "MAError"),
            (Response("private error body", 403), "access_denied", 403, None, "MAError"),
            (Response(error=asyncio.TimeoutError("private timeout details")), "timeout", None, None, "TimeoutError"),
            (Response(error=aiohttp.ClientConnectionError("private transport details")), "connection_error", None, None, "ClientConnectionError"),
            (Response("private invalid response"), "invalid_response", 200, None, "MAError"),
            (Response(json.dumps({"error_code": 17, "details": "private server details"})), "backend_error", 200, 17, "MAError"),
        ]
        for index, (response, category, status, code, error_type) in enumerate(cases):
            with self.subTest(category=category):
                ma = MusicAssistant("http://private.invalid", "fixture-token", Session(response))
                with self.assertLogs("listening.events", level="DEBUG") as captured:
                    with log_context(request_id="failure-fixture", plan_id="plan_1"):
                        with self.assertRaises(MAError):
                            await ma.call("player_queues/test_" + str(index))
                failures = [record for record in captured.records if record.levelname == "WARNING"]
                self.assertEqual(len(failures), 1)
                fields = failures[0].event_fields
                self.assertEqual(fields["category"], category)
                self.assertEqual(fields["outcome"], "failed")
                self.assertEqual(fields["error_type"], error_type)
                self.assertEqual(fields.get("http_status"), status)
                self.assertEqual(fields.get("error_code"), code)
                self.assertEqual(fields["request_id"], "failure-fixture")
                self.assertGreaterEqual(fields["elapsed_ms"], 0)
                self.assertNotIn("private", rendered(captured.records))

    async def test_streamed_backend_error_and_repeated_failure_are_bounded(self):
        body = '{"message_id":"one","result":[]}\n{"error_code":"MEDIA_NOT_FOUND","details":"private-name"}'
        ma = MusicAssistant("http://private.invalid", "fixture-token", Session(Response(body)))
        with self.assertLogs("listening.events", level="DEBUG") as captured:
            for _ in range(2):
                with self.assertRaises(MAError):
                    await ma.call("music/test_stream")
        warnings = [record for record in captured.records if record.levelname == "WARNING"]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].event_fields["error_code"], "MEDIA_NOT_FOUND")
        self.assertNotIn("private-name", rendered(captured.records))

    async def test_cancellation_is_logged_without_swallowing_it(self):
        ma = MusicAssistant("http://private.invalid", "fixture-token", Session(Response(error=asyncio.CancelledError())))
        with self.assertLogs("listening.events", level="DEBUG") as captured:
            with self.assertRaises(asyncio.CancelledError):
                await ma.call("player_queues/pause")
        self.assertEqual(captured.records[-1].event_fields["outcome"], "cancelled")


class AuthLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_account_login_rate_limit_logout_never_log_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "state.sqlite3")
            client = None
            clock = [1000.0]
            credentials = {"username": "PrivateHouseholdOwner", "password": "private household password"}
            try:
                with self.assertLogs("listening.events", level="INFO") as captured:
                    auth = LocalAuth(store, "http://fixture.invalid", now=lambda: clock[0])
                    app = web.Application(middlewares=[auth.middleware])
                    auth.setup_routes(app)
                    client = TestClient(TestServer(app), cookie_jar=aiohttp.CookieJar(unsafe=True))
                    await client.start_server()
                    headers = {"Origin": auth.origin, "X-Requested-With": CSRF_HEADER}
                    with patch.object(MusicAssistant, "call", side_effect=AssertionError("Auth must not use MA")):
                        response = await client.post("/auth/setup", json=credentials, headers=headers)
                        self.assertEqual(response.status, 201)
                        cookie = response.cookies[COOKIE_NAME].value
                        self.assertEqual((await client.post("/auth/logout", headers=headers)).status, 200)
                        for _ in range(5):
                            response = await client.post("/auth/login", json={**credentials, "password": "private wrong password"}, headers=headers)
                            self.assertEqual(response.status, 401)
                        self.assertEqual((await client.post("/auth/login", json=credentials, headers=headers)).status, 429)
                        clock[0] += 61
                        self.assertEqual((await client.post("/auth/login", json=credentials, headers=headers)).status, 200)
                        self.assertEqual((await client.post("/auth/logout", headers=headers)).status, 200)
                events = [(record.event_name, record.event_fields) for record in captured.records]
                self.assertEqual(events[0][0], "auth.ready")
                self.assertFalse(events[0][1]["configured"])
                self.assertTrue(events[0][1]["setup_available"])
                self.assertTrue(any(name == "auth.setup" and fields["outcome"] == "succeeded" for name, fields in events))
                self.assertTrue(any(name == "auth.login" and fields["category"] == "invalid_credentials" for name, fields in events if fields.get("http_status") == 401))
                self.assertTrue(any(name == "auth.login" and fields["outcome"] == "rate_limited" for name, fields in events))
                self.assertTrue(any(name == "auth.login" and fields["outcome"] == "succeeded" for name, fields in events))
                self.assertEqual(sum(name == "auth.logout" for name, _ in events), 2)
                output = rendered(captured.records)
                for private in (*credentials.values(), cookie, "private wrong password", "127.0.0.1"):
                    self.assertNotIn(private, output)
            finally:
                if client is not None:
                    await client.close()
                store.close()


class ImportLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.audio = self.root / "audio"
        self.audio.mkdir()
        self.store = Store(self.root / "state.sqlite3")
        self.ma = ImportMA(self.audio)
        self.importer = Importer(self.audio, self.root / "staging", self.ma, "filesystem_local--test", self.store)

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    async def prepare(self):
        identity = uuid.uuid4().hex
        incoming = self.root / "staging" / identity / "incoming"
        incoming.mkdir(parents=True)
        path = incoming / "0.wav"
        path.write_bytes(wave_bytes())
        return await self.importer.prepare(identity, [{"name": "private-child-song.wav", "path": str(path)}], "Private Family Collection")

    async def test_preview_commit_retry_discard_are_correlated_and_content_free(self):
        with patch("listening.imports._fill_missing_tags"), self.assertLogs("listening.events", level="DEBUG") as captured:
            with log_context(request_id="import-fixture"):
                job = await self.prepare()
                order = [row["id"] for row in job["tracks"]]
                committed = await self.importer.commit(job["id"], job["title"], order)
                repeated = await self.importer.commit(job["id"], job["title"], order)
                other = await self.prepare()
                await self.importer.discard(other["id"])
        self.assertEqual(committed["playlist"], repeated["playlist"])
        names = [record.event_name for record in captured.records]
        for name, count in (("import.started", 2), ("import.preview", 2), ("import.committed", 1), ("import.commit_reused", 1), ("import.discarded", 1)):
            self.assertEqual(names.count(name), count)
        for record in captured.records:
            fields = record.event_fields
            self.assertEqual(fields["request_id"], "import-fixture")
            self.assertIn(fields["job_id"], {opaque_id(job["id"]), opaque_id(other["id"])})
        committed_log = next(record for record in captured.records if record.event_name == "import.committed")
        self.assertEqual(committed_log.event_fields["track_count"], 1)
        output = rendered(captured.records)
        for private in ("private-child-song", "Private Family Collection", str(self.root), job["id"], other["id"]):
            self.assertNotIn(private, output)

    async def test_failed_import_keeps_safe_underlying_cause_and_retry_data(self):
        job = await self.prepare()
        self.ma.fail_sync_once = True
        with patch("listening.imports._fill_missing_tags"), self.assertLogs("listening.events", level="WARNING") as captured:
            with self.assertRaises(ImportProblem):
                await self.importer.commit(job["id"], job["title"], [row["id"] for row in job["tracks"]])
        failure = next(record for record in captured.records if record.event_name == "import.failed")
        self.assertEqual(failure.event_fields["phase"], "commit")
        self.assertEqual(failure.event_fields["error_type"], "ImportProblem")
        self.assertEqual(failure.event_fields["cause_type"], "TimeoutError")
        self.assertEqual(failure.event_fields["job_id"], opaque_id(job["id"]))
        self.assertEqual(self.importer.job(job["id"])["status"], "retry")
        output = rendered(captured.records)
        for private in ("response lost", "private-child-song", "Private Family Collection", str(self.root)):
            self.assertNotIn(private, output)

    async def test_concurrent_duplicate_import_is_committed_once_in_audit(self):
        job = await self.prepare()
        order = [row["id"] for row in job["tracks"]]
        with patch("listening.imports._fill_missing_tags"), self.assertLogs("listening.events", level="DEBUG") as captured:
            first, second = await asyncio.gather(
                self.importer.commit(job["id"], job["title"], order),
                self.importer.commit(job["id"], job["title"], order),
            )
        self.assertEqual(first["playlist"], second["playlist"])
        names = [record.event_name for record in captured.records]
        self.assertEqual(names.count("import.committed"), 1)
        self.assertEqual(names.count("import.commit_reused"), 1)


class MQTTLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_expected_engine_failures_have_one_domain_warning_per_request(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory)/'state.sqlite3')
            try:
                engine = Engine(store, None, '')
                bridge = MQTTBridge(engine, {}, 'http://private.invalid/library')
                with self.assertLogs('listening.events',level='INFO') as captured:
                    for identity in ('mqtt-domain-one','mqtt-domain-two'):
                        await bridge.handle_message(bridge.prefix+'/plan_1/action',
                            json.dumps({'action':'play','request_id':identity}).encode())
                self.assertEqual([record.event_name for record in captured.records],['command_result']*2)
                self.assertEqual([record.event_fields['request_id'] for record in captured.records],
                                 ['mqtt-domain-one','mqtt-domain-two'])
                self.assertTrue(all(record.levelname == 'WARNING' for record in captured.records))
                self.assertFalse(bridge._last_results['plan_1']['ok'])
            finally:
                store.close()

    async def test_manual_refresh_keeps_transport_summary_without_domain_event(self):
        engine = FakeEngine()
        bridge = MQTTBridge(engine, {}, 'http://private.invalid/library')
        with self.assertLogs('listening.events',level='INFO') as captured:
            await bridge.handle_message(bridge.prefix+'/plan_1/action',
                json.dumps({'action':'refresh_players','request_id':'mqtt-refresh'}).encode())
        self.assertEqual([record.event_name for record in captured.records],['mqtt.command_completed'])
        self.assertEqual(captured.records[0].event_fields['outcome'],'succeeded')
        self.assertTrue(bridge._last_results['plan_1']['ok'])

    async def test_request_context_reaches_child_operation_and_replay_does_not_reexecute(self):
        engine = FakeEngine()
        bridge = MQTTBridge(engine, {}, "http://private.invalid/library")
        original = engine.command

        async def command(plan_id, action):
            log_event("fixture.child_operation", action=action)
            await original(plan_id, action)

        payload = json.dumps({"request_id": "mqtt-fixture", "action": "pause", "private_unused": "private-song-name"}).encode()
        with patch.object(engine, "command", command), self.assertLogs("listening.events", level="DEBUG") as captured:
            await bridge.handle_message(bridge.prefix + "/plan_2/action", payload)
            await bridge.handle_message(bridge.prefix + "/plan_2/action", payload)
        self.assertEqual(engine.calls, [("command", "plan_2", "pause")])
        names = [record.event_name for record in captured.records]
        self.assertEqual(names, ["mqtt.command_received", "fixture.child_operation", "mqtt.command_completed", "mqtt.command_replayed"])
        for record in captured.records:
            self.assertEqual(record.event_fields["request_id"], "mqtt-fixture")
            self.assertEqual(record.event_fields["plan_id"], "plan_2")
            self.assertEqual(record.event_fields["source"], "mqtt")
        self.assertNotIn("private-song-name", rendered(captured.records))
        self.assertEqual(captured.records[0].levelname, "DEBUG")
        self.assertEqual(captured.records[-2].levelname, "DEBUG")
        self.assertEqual(captured.records[-1].levelname, "INFO")

    async def test_rejected_action_logs_fixed_category_without_payload(self):
        engine = FakeEngine()
        bridge = MQTTBridge(engine, {}, "http://private.invalid/library")
        payload = json.dumps({"request_id": "mqtt-invalid-fixture", "action": "private-unrecognized-action", "password": "private-password"}).encode()
        with self.assertLogs("listening.events", level="INFO") as captured:
            await bridge.handle_message(bridge.prefix + "/plan_1/action", payload)
        result = captured.records[-1]
        self.assertEqual(result.event_name, "mqtt.command_completed")
        self.assertEqual(result.levelname, "WARNING")
        self.assertEqual(result.event_fields["outcome"], "rejected")
        self.assertEqual(result.event_fields["action"], "unknown")
        self.assertFalse(bridge._last_results["plan_1"]["ok"])
        self.assertEqual(engine.calls, [])
        self.assertNotIn("private-", rendered(captured.records))


if __name__ == "__main__":
    unittest.main()
