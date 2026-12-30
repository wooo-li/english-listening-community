"""Interleave the host worker with server operations without running Docker."""
import asyncio
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from listening import upgrade
from listening.cutover import ACK, Cutover, HEARTBEAT, JOB, committed, transition
from listening.engine import Engine
from listening.mqtt_bridge import MQTTBridge
from listening.plans import default_plan
from listening.store import Store
from test_engine import FakeMA, ListeningClock
from tools import compose_update_worker as host


class GateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = Store(root / "listening.sqlite3")
        self.addCleanup(self.store.close)
        self.clock = ListeningClock(ZoneInfo("UTC"))
        self.engine = Engine(self.store, FakeMA(), "room", now=lambda: self.clock.now)
        self.engine.cutover = self.gate = Cutover(self.store)
        self.job = dict(id="test", phase="switching", attempt="first", version="5.0.1")
        self.request = SimpleNamespace(method="POST", app={"engine": self.engine})
        self.store.set(HEARTBEAT, time.time())
        self.config = dict(default_plan("plan_3", "room"), enabled=True,
                           playlist_uri="library://playlist/1", announcements=False)

    async def test_drains_admitted_http_play_and_refuses_switch(self):
        await self.engine.save_plan("plan_3", config=self.config)
        entered, resume = asyncio.Event(), asyncio.Event()

        async def play(request):
            entered.set()
            await resume.wait()
            return await self.engine.command("plan_3", "play")

        task = asyncio.create_task(upgrade.protect_cutover(self.request, play))
        await asyncio.wait_for(entered.wait(), 2)
        self.store.set(JOB, self.job)
        await self.engine.tick()
        self.assertIsNone(self.store.get(ACK))
        resume.set()
        await task
        await self.engine.tick()
        self.assertEqual(self.store.get(ACK)["result"], "playing")
        self.assertEqual(self.gate.writers, 0)

    async def test_switch_wins_and_stale_worker_releases_routes(self):
        self.store.set(JOB, self.job)
        await self.engine.tick()
        self.assertEqual(self.store.get(ACK), dict(id="test", attempt="first", result="ready"))
        handler = AsyncMock(return_value="ok")
        for method in ("POST", "DELETE", "PUT", "PATCH"):
            self.request.method = method
            self.assertEqual((await upgrade.protect_cutover(self.request, handler)).status, 503)
        handler.assert_not_awaited()
        bridge = SimpleNamespace(engine=self.engine, _handle_admitted=AsyncMock())
        await MQTTBridge.handle_message(bridge, "home/plan_3/action", b"play")
        bridge._handle_admitted.assert_not_awaited()
        self.request.method = "GET"
        self.assertEqual(await upgrade.protect_cutover(self.request, handler), "ok")
        self.store.set(HEARTBEAT, time.time() - 46)
        await self.engine.tick()
        self.assertIsNone(self.store.get(ACK))
        self.request.method = "POST"
        self.assertEqual(await upgrade.protect_cutover(self.request, handler), "ok")

    async def test_clock_moves_during_switch_and_restart_clears_ack(self):
        await self.engine.save_plan("plan_3", config=self.config)
        self.store.set(JOB, self.job)
        await self.engine.tick()
        self.assertEqual(self.store.get(ACK)["result"], "ready")
        self.clock.advance(300)
        await self.engine.tick()
        self.assertEqual(self.store.get(ACK)["result"], "imminent")
        self.engine.cutover = Cutover(self.store)
        self.assertIsNone(self.store.get(ACK))
        self.store.set(JOB, dict(self.job, phase="rolled_back"))
        self.clock.advance(300)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_3")["playback_state"], "Playing")

    async def test_worker_and_scheduler_exchange_real_sqlite_ack(self):
        import io
        from contextlib import redirect_stdout
        from listening.config import Config

        self.store.set(JOB, dict(self.job, phase="backup"))
        path = self.store._connection.execute("PRAGMA database_list").fetchone()[2]
        config = SimpleNamespace(data_dir=Path(path).parent)

        def exchange(update):
            output = io.StringIO()
            with patch.object(Config, "load", return_value=config), redirect_stdout(output), \
                    patch("sys.stdin", io.StringIO(json.dumps(update))):
                upgrade.worker_exchange()
            return json.loads(output.getvalue())

        self.assertIsNone(exchange(self.job)["_ack"])
        await self.engine.tick()
        reply = exchange({})
        self.assertEqual(host.Worker.decision(reply, self.job, "first"), "ready")
        self.assertNotIn("_ack", self.store.get(JOB))
        self.store.set(HEARTBEAT, time.time() - 46)
        with self.assertRaises(RuntimeError):
            host.Worker.decision(exchange({}), self.job, "first")

        request = dict(id="test", version="5.0.1", commit="first")
        self.assertNotIn("committed", exchange(request))
        self.assertFalse(self.gate.switching())
        exchange(dict(self.job, attempt="second"))
        await self.engine.tick()
        self.assertNotIn("committed", exchange(request))
        self.assertNotIn("committed", exchange(dict(request, commit="second", version="other")))
        self.assertEqual(exchange(dict(request, commit="second"))["committed"], "second")
        self.store.set(HEARTBEAT, time.time() - 161)
        self.engine.cutover = gate = Cutover(self.store)
        self.assertTrue(gate.pause_scheduler([], None, None, active=False, recovering=False, editing=False))
        with gate.admission() as allowed:
            self.assertFalse(allowed)
        exchange(dict(id="test", version="5.0.1", finish="first", phase="done"))
        self.assertTrue(gate.switching())
        exchange(dict(id="test", version="5.0.1", finish="second", phase="rolled_back"))
        self.assertFalse(gate.switching())

    async def test_old_worker_and_failed_import(self):
        handler = AsyncMock(side_effect=ValueError("failed"))
        with self.assertRaises(ValueError):
            await upgrade.protect_cutover(self.request, handler)
        self.assertEqual(self.gate.writers, 0)
        self.store.set(JOB, dict(id="old", phase="switching"))
        self.assertEqual((await upgrade.protect_cutover(self.request, handler)).status, 503)
        await self.engine.tick()
        self.assertIsNone(self.store.get(ACK))


class WorkerTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "compose.yaml").touch()
        (root / ".env").write_bytes(b"EL_IMAGE=old\n")
        self.worker = host.Worker(root)
        self.job = dict(id="one", version="5.0.1")
        self.reply = dict(self.job, phase="switching", attempt="second", _cutover=1)
        self.ack = dict(id="one", attempt="second", result="ready")

    def test_commit_interruption_recovery(self):
        worker = self.worker
        before, after = worker.env.read_bytes(), b"EL_IMAGE=new"
        (worker.state / "before.env").write_bytes(before)
        (worker.state / "after.env").write_bytes(after)
        worker.healthy = Mock(return_value=True)
        for failure in ("denied", "reply", "stop", "replace", "health", "accepted"):
            with self.subTest(failure=failure):
                worker.env.write_bytes(before)
                tx = dict(job=self.job, old_version="5.0.0", attempt="second")

                def exchange(fields):
                    if "commit" in fields:
                        if failure == "reply":
                            raise TimeoutError()
                        return dict(self.reply, _commit=1, committed=None if failure == "denied" else "second")
                    return dict(self.reply, phase=fields["phase"])

                worker.exchange = Mock(side_effect=exchange)
                worker.compose = Mock(return_value="running" if failure in ("denied", "reply") else "")
                worker.replace_service = Mock()
                if failure == "stop":
                    worker.compose.side_effect = TimeoutError()
                if failure == "replace":
                    worker.replace_service.side_effect = [TimeoutError(), None]
                if failure in ("stop", "replace", "reply"):
                    with self.assertRaises(TimeoutError):
                        worker.switch(tx, after)
                else:
                    self.assertEqual(worker.switch(tx, after), failure != "denied")
                if failure == "accepted":
                    worker.journal.write_text(json.dumps(dict(tx, accepted=True)))
                if failure != "denied":
                    worker.tick()
                if failure in ("denied", "reply"):
                    worker.replace_service.assert_not_called()
                self.assertEqual(worker.env.read_bytes(), after if failure == "accepted" else before)
                self.assertEqual(worker.exchange.call_args.args[0]["phase"],
                                 "busy" if failure in ("reply", "denied") else
                                 "done" if failure == "accepted" else "rolled_back")
                self.assertFalse(worker.journal.exists())

    def test_stale_and_wrong_ack_never_switch(self):
        for key in ("id", "attempt"):
            wrong = dict(self.ack, **{key: "stale"})
            self.assertIsNone(host.Worker.decision(dict(self.reply, _ack=wrong), self.job, "second"))
        for change in (dict(_expired=True), dict(phase="failed"), dict(_cutover=None), dict(version="other")):
            with self.assertRaises(RuntimeError):
                host.Worker.decision(dict(self.reply, _ack=self.ack, **change), self.job, "second")

    def test_wait_for_ack_and_timeout(self):
        self.worker.exchange = Mock(side_effect=[self.reply, dict(self.reply, _ack=self.ack)])
        with patch.object(host.time, "sleep"):
            self.assertTrue(self.worker.drain(self.job, "second"))
        self.worker.exchange = Mock(return_value=self.reply)
        with patch.object(host.time, "monotonic", side_effect=[0, 36]):
            self.assertFalse(self.worker.drain(self.job, "second"))

    def test_download_refreshes_heartbeat_without_advancing_job(self):
        refreshed = threading.Event()
        self.worker.exchange = Mock(side_effect=refreshed.set)
        wait = threading.Event.wait

        def fast(event, timeout=None):
            return wait(event, 0.01 if timeout == 12 else timeout)

        def pull(*args, **kwargs):
            self.assertTrue(refreshed.wait(2))
        with patch.object(host, "command", pull), patch.object(threading.Event, "wait", fast):
            self.worker.pull("target")
        self.worker.exchange.assert_called_with()

    def test_broken_decoder_rejects_new_image_before_backup_or_stop(self):
        worker = self.worker
        job = dict(self.job, version="5.2.0")
        worker.compose = Mock(side_effect=["container", host.IMAGE + ":5.1.3", "5.1.3"])
        worker.resolve = Mock(return_value=host.IMAGE + ":5.2.0")
        worker.pull = Mock()
        worker.report = Mock()
        worker.switch = Mock()
        with patch.object(host, "command", side_effect=["same", "same", "5.2.0 1",
                                                       RuntimeError("bad audio")]) as command:
            with self.assertRaisesRegex(RuntimeError, "bad audio"):
                worker.install(job)
        self.assertEqual(command.call_args.args, ("docker", "run", "--rm", "--network", "none",
                                                host.IMAGE + ":5.2.0", "python", "-m", "listening", "--check-audio"))
        self.assertEqual([call.args[1] for call in worker.report.call_args_list], ["checking", "downloading"])
        self.assertFalse(worker.journal.exists())
        self.assertEqual(worker.env.read_bytes(), b"EL_IMAGE=old\n")
        worker.switch.assert_not_called()

    def test_current_image_and_worker_agree_on_commit_order(self):
        worker = self.worker
        target = host.IMAGE + ":5.0.1"
        current = host.IMAGE + ":5.0.0"
        installed = dict(self.job, phase="queued")
        calls = []

        def exchange(fields=None):
            nonlocal installed
            ack = dict(self.ack, attempt=installed.get("attempt"))
            installed = transition(installed, fields, True, ack)
            if fields and "commit" in fields:
                self.assertTrue(json.loads(worker.journal.read_text())["prepared"])
                calls.append("commit")
            if fields and "finish" in fields:
                self.assertTrue(json.loads(worker.journal.read_text())["accepted"])
                calls.append("finish")
            return dict(installed, _cutover=1, _commit=1,
                        _ack=dict(ack, attempt=installed.get("attempt")))

        def compose(*args, **kwargs):
            if args[0] == "stop":
                self.assertTrue(committed(installed))
                self.assertNotIn("prepared", json.loads(worker.journal.read_text()))
                self.assertEqual(worker.env.read_bytes(), b"EL_IMAGE=old\n")
                calls.append("stop")
            elif args[0] == "ps":
                return "" if calls and calls[-1] == "stop" else "container"
            elif args[0] == "exec":
                return "5.0.0"
            elif args[0] == "up":
                self.assertTrue(committed(installed))
                self.assertIn(target, worker.env.read_text())
                calls.append("start")
            else:
                image = target if args[0] == "--env-file" else current
                if "json" in args:
                    return json.dumps({"services": {host.SERVICE: {"image": image}}})
                return image

        def command(*args, **kwargs):
            if args[1] == "run":
                return "1" if "committed" in args[-1] else "5.0.1 1"
            return "image-id"

        worker.compose = compose
        worker.exchange = exchange
        worker.healthy = Mock(return_value=True)
        with patch.object(host, "published_target", return_value=target), patch.object(host, "command", command):
            worker.install(self.job)
        self.assertEqual(calls, ["commit", "stop", "start", "finish"])
        self.assertEqual(installed["phase"], "done")
        self.assertFalse(worker.journal.exists())

    def test_legacy_server_and_modern_denial(self):
        target = host.IMAGE + ":5.0.1"
        old = host.IMAGE + ":5.0.0"

        def compose(*args, **kwargs):
            if args[0] == "ps":
                return "container"
            if args[0] == "exec":
                return "5.0.0"
            image = target if args[0] == "--env-file" else old
            if "json" in args:
                return json.dumps({"services": {host.SERVICE: {"image": image}}})
            return image

        def command(*args, **kwargs):
            return "5.0.1 1" if args[1] == "run" else "image-id"

        self.worker.compose = compose
        self.worker.exchange = Mock(return_value=self.job)
        self.worker.replace_service = Mock()
        self.worker.healthy = Mock(return_value=True)
        self.worker.drain = Mock(return_value=False)
        with patch.object(host, "published_target", return_value=target), patch.object(host, "command", command):
            self.worker.report = Mock(return_value=dict(self.job, _cutover=1))
            self.worker.install(self.job)
            self.worker.report.assert_called_with(self.job, "busy")
            self.worker.replace_service.assert_not_called()
            self.worker.report = Mock(return_value=self.job)
            self.worker.install(self.job)
            self.worker.replace_service.assert_called_once()
            self.worker.report.assert_called_with(self.job, "done")
