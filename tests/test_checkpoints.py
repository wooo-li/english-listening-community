"""Checkpoints and restart decisions without a database, live queue or wall clock."""

from datetime import UTC, datetime
import unittest
from unittest.mock import AsyncMock, Mock

from listening.checkpoints import CheckpointStore, CheckpointWriter
from listening.playback import Playback
from listening.recovery import reconcile


class CheckpointTests(unittest.TestCase):
    def test_one_failed_write_blocks_other_plans_and_shutdown(self):
        store = Mock(spec=CheckpointStore)
        writer = CheckpointWriter(store)
        store.save_plan.side_effect = OSError("write failed")
        with self.assertRaises(OSError):
            writer.commit({"id": "a"}, active=None, pending=None, automatic_hold=None, stamp=10)
        self.assertTrue(writer.failed)
        for plan in ("b", "a"):
            with self.assertRaisesRegex(RuntimeError, "interrupted checkpoint"):
                writer.commit({"id": plan}, active=None, pending=None, automatic_hold=None, stamp=30)
        store.save_plan.assert_called_once()

    def test_pending_queue_survives_unrelated_save_without_changing_its_clock(self):
        store = Mock(spec=CheckpointStore)
        writer = CheckpointWriter(store)
        now = datetime(2026, 12, 14, tzinfo=UTC)
        pending = dict(plan_id="a", account_wall=now, identifiers=["owned"])
        writer.commit({"id": "b"}, active=None, pending=pending, automatic_hold="hold", stamp=20)
        store.save_plan.assert_called_once_with(
            {"id": "b"}, active=dict(pending, account_wall=now.isoformat()), automatic_hold="hold")
        self.assertIs(pending["account_wall"], now)
        self.assertFalse(writer.due("b", 24.99))
        self.assertTrue(writer.due("b", 25))
        self.assertTrue(writer.due("a", 21))


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.audio = AsyncMock(spec=Playback)
        self.queue = {"item_id": "owned", "state": "playing"}
        self.pending = {"identifiers": ["owned"], "index": 0}
        self.observe = Mock()
        self.quiet = AsyncMock(return_value=None)

    async def recover(self, managed=False):
        return await reconcile(self.audio, "room", self.pending, self.queue, managed=managed,
                               wait_quiet=self.quiet, checkpoint=self.observe)

    async def test_transfer_waits_for_stop_after_lost_response(self):
        self.pending["require_stop_confirmation"] = True
        self.audio.pause.side_effect = TimeoutError
        self.assertEqual(await self.recover(), "stop_unconfirmed")
        self.observe.assert_called_once_with(self.queue, 0)
        stopped = dict(self.queue, state="paused", elapsed_time=8)
        self.quiet.return_value = stopped
        self.assertEqual(await self.recover(), "recovered")
        self.observe.assert_called_with(stopped, 0)

    async def test_unconfirmed_ordinary_pause_propagates_failure(self):
        self.audio.pause.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            await self.recover()
        self.quiet.assert_not_awaited()

    async def test_receiver_waits_without_copying_server_clock(self):
        self.assertEqual(await self.recover(managed=True), "stop_unconfirmed")
        self.audio.pause.assert_awaited_once_with("room")
        self.quiet.return_value = dict(self.queue, state="idle")
        self.assertEqual(await self.recover(managed=True), "recovered")
        self.observe.assert_not_called()

    async def test_foreign_queue_is_untouched_and_missing_identity_stays_pending(self):
        self.queue["item_id"] = "foreign"
        self.assertEqual(await self.recover(), "recovered")
        self.assertEqual(await self.recover(managed=True), "recovered")
        self.pending["identifiers"] = []
        self.assertEqual(await self.recover(managed=True), "unknown")
        self.audio.pause.assert_not_awaited()
        self.observe.assert_not_called()
