"""Exercise the real service lifecycle against loopback and temporary state."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer, unused_port

from listening.__main__ import main
from listening.app import create_app
from listening.config import Config
from listening.healthcheck import probe
from listening.engine import Engine, STALE_TICK_SECONDS
from listening.ma import MAError, MusicAssistant


def configuration(root):
    (root / "audio").mkdir()
    return Config(ma_url="http://127.0.0.1:8095", ma_token="test-only-token",
                  public_url="http://127.0.0.1:19098", player_id="", provider_id="builtin",
                  data_dir=root / "private", audio_root=root / "audio", auth_mode="local",
                  ha_url="", host="127.0.0.1", port=unused_port())


class SchedulerHealthTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.failed = asyncio.Event()
        self.app = await create_app(configuration(Path(root)), on_scheduler_failure=self.failed.set)
        self.engine = self.app["engine"]
        self.app["ma"].catalog = AsyncMock(return_value=[])
        self.client = TestClient(TestServer(self.app))
        self.addAsyncCleanup(self.client.close)

    async def health(self):
        async with self.client.get("/health") as response:
            return response.status, (await response.json())["status"]

    async def test_first_tick_and_stale_tick_fail_health_but_ma_offline_is_recoverable(self):
        gate = asyncio.Event()
        self.engine._monotonic = Mock(return_value=10)
        self.engine._poll = AsyncMock(side_effect=MAError("temporary outage"))
        tick = self.engine.tick
        completed = asyncio.Event()

        async def delayed():
            await gate.wait()
            await tick()
            completed.set()

        self.engine.tick = delayed
        await self.client.start_server()
        self.assertEqual(await self.health(), (503, "scheduler_unavailable"))
        self.assertFalse(await asyncio.to_thread(probe, self.client.server.port))
        gate.set()
        await asyncio.wait_for(completed.wait(), 2)
        self.assertEqual(await self.health(), (200, "ok"))
        self.assertTrue(await asyncio.to_thread(probe, self.client.server.port))
        self.engine._monotonic.return_value += STALE_TICK_SECONDS
        self.assertEqual(await self.health(), (503, "scheduler_unavailable"))
        self.assertFalse(await asyncio.to_thread(probe, self.client.server.port))
        await self.client.close()
        self.assertFalse(self.failed.is_set())

    async def test_group_shutdown_does_not_report_a_scheduler_fault(self):
        await self.client.start_server()
        scheduler, = [task for task in asyncio.all_tasks() if task.get_name() == "listening-engine"]
        with self.assertLogs("listening.events", level="INFO") as captured:
            await self.app.shutdown()
            scheduler.cancel()
            await self.client.close()
        stopped = [r.event_fields["reason"] for r in captured.records if r.event_name == "service.stopped"]
        self.assertEqual(stopped, ["application_shutdown"])

    async def test_failed_scheduler_does_not_block_cleanup(self):
        self.engine.tick = AsyncMock(side_effect=RuntimeError("injected failure"))
        await self.client.start_server()
        await asyncio.wait_for(self.failed.wait(), 2)
        self.assertEqual(await self.health(), (503, "scheduler_unavailable"))
        self.app["store"].close = Mock(wraps=self.app["store"].close)
        await self.client.close()
        self.assertTrue(self.app["session"].closed)
        self.app["store"].close.assert_called_once()

    async def test_hung_tick_is_cancelled_before_recovery(self):
        stopped = asyncio.Event()

        async def stuck():
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        self.engine._poll = stuck
        with (patch("listening.engine.STALE_TICK_SECONDS", .01),
              patch("listening.engine.TICK_TIMEOUT_SECONDS", .08),
              self.assertLogs("listening.events", level="WARNING") as captured):
            await self.client.start_server()
            await asyncio.wait_for(self.failed.wait(), 2)
        alarms = [r for r in captured.records if r.event_name.startswith("scheduler.")]
        self.assertEqual([r.event_name for r in alarms], ["scheduler.stalled", "scheduler.failed"])
        self.assertTrue(all(r.event_fields["stage"] == "poll" for r in alarms))
        self.assertTrue(alarms[-1].event_fields["timed_out"])
        self.assertTrue(stopped.is_set())
        self.assertEqual(await self.health(), (503, "scheduler_unavailable"))

    async def test_unexpected_clean_exit_is_also_a_failure(self):
        self.engine.run = AsyncMock(return_value=None)
        await self.client.start_server()
        await asyncio.wait_for(self.failed.wait(), 2)
        self.assertEqual(await self.health(), (503, "scheduler_unavailable"))


class RestartTests(unittest.TestCase):
    def test_cli_reloads_committed_state_once_and_stops_on_normal_exit(self):
        config = configuration(Path(self.enterContext(tempfile.TemporaryDirectory())))
        engines = []
        snapshots = []

        def stop():
            raise web.GracefulExit()

        async def tick(engine):
            engines.append(engine)
            await asyncio.sleep(.02)
            if len(engines) == 1:
                await engine.update_draft("plan_3", "name", "saved before failure")
                raise RuntimeError("unexpected scheduler failure")
            asyncio.get_running_loop().call_soon(stop)
            snapshots.append(engine.get_plan("plan_3")["draft"]["name"])

        with (patch("sys.argv", ["listening"]), patch.object(Config, "load", return_value=config),
              patch("listening.__main__.configure_logging"), patch("listening.__main__.check_system_audio") as probe,
              patch.object(MusicAssistant, "catalog", AsyncMock(return_value=[])),
              patch.object(Engine, "tick", tick), self.assertLogs("listening.events", level="INFO") as captured):
            main()
        probe.assert_called_once_with()
        events = {r.event_name: r.event_fields for r in captured.records}
        self.assertFalse(events["scheduler.failed"]["timed_out"])
        self.assertEqual(events["scheduler.failed"]["run_id"], events["service.restart_requested"]["run_id"])
        ready = events["scheduler.ready"]
        self.assertEqual(ready["previous_run_id"], events["scheduler.failed"]["run_id"])
        self.assertNotEqual(ready["previous_run_id"], ready["run_id"])
        self.assertNotIn("unexpected scheduler failure", str(events))
        self.assertEqual(len(engines), 2)
        self.assertIsNot(engines[0], engines[1])
        self.assertEqual(snapshots, ["saved before failure"])
