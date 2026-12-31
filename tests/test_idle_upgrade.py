"""Exercise the Compose idle exchange against separate SQLite connections."""
from contextlib import closing, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from listening import upgrade
from listening.config import Config
from listening.cutover import HEARTBEAT, JOB, LEASE, worker_live
from listening.store import Store
from tools.compose_update_worker import Worker


class IdleExchangeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = self.root / 'listening.sqlite3'
        self.writer = self.enterContext(closing(Store(path)))
        self.reader = self.enterContext(closing(Store(path)))
        self.job = dict(id='new', version='5.2.1', phase='queued')
        self.request = dict(updater='5.2.0')
        self.elapsed = 0
        self.enterContext(patch.object(upgrade, 'time', SimpleNamespace(
            time=lambda: 100 + self.elapsed, monotonic=lambda: self.elapsed, sleep=self.sleep)))

    def sleep(self, seconds):
        self.assertFalse(self.reader._connection.in_transaction)
        self.elapsed += seconds
        self.assertLessEqual(self.elapsed, 15)

    def test_completed_job_does_not_spin_or_keep_an_orphan_alive(self):
        self.writer.set(JOB, dict(self.job, phase='done'))
        self.assertEqual(upgrade.poll(self.reader, self.request), {'_idle': True})
        self.assertEqual(self.elapsed, 15)
        self.assertEqual(self.writer.get(HEARTBEAT), 100)
        self.assertEqual(self.writer.get('upgrade:updater'), '5.2.0')
        with patch('listening.cutover.time.time', return_value=100 + LEASE - .01):
            self.assertTrue(worker_live(self.writer))
        with patch('listening.cutover.time.time', return_value=100 + LEASE):
            self.assertFalse(worker_live(self.writer))

    def test_job_visible_on_last_read_with_no_heartbeat_rewrite(self):
        def enqueue(seconds):
            self.sleep(seconds)
            if self.elapsed == 15:
                self.writer.set(JOB, self.job)
        with patch.object(upgrade.time, 'sleep', enqueue):
            reply = upgrade.poll(self.reader, self.request)
        self.assertEqual(reply['id'], 'new')
        self.assertEqual(self.writer.get(HEARTBEAT), 100)
        self.assertEqual(self.writer.get(JOB), self.job)

    def test_non_idle_and_legacy_exchanges_return_immediately(self):
        self.assertIsNone(upgrade.exchange(self.reader, {}))
        self.assertIsNone(upgrade.exchange(self.reader, {'updater': '5.2.0'}))
        for phase in ('queued', 'checking', 'downloading', 'backup', 'switching'):
            with self.subTest(phase=phase):
                self.writer.set(JOB, dict(self.job, phase=phase))
                self.assertEqual(upgrade.poll(self.reader, self.request)['phase'], phase)
        self.assertEqual(self.elapsed, 0)

    def test_version_written_only_on_change(self):
        for version, writes in [('5.2.0', 2), ('5.2.0', 1), ('5.2.1', 2)]:
            before = self.reader._connection.total_changes
            upgrade.exchange(self.reader, dict(updater=version))
            self.assertEqual(self.reader._connection.total_changes - before, writes)
            self.assertEqual(self.writer.get('upgrade:updater'), version)

    def test_wait_is_opt_in_only_on_idle_probe(self):
        for data in [dict(idle_wait=99), dict(idle_wait=True, phase='backup', id='new')]:
            with self.assertRaises(ValueError):
                upgrade.poll(self.reader, data)
        self.assertIsNone(self.writer.get(HEARTBEAT))

    def test_compose_waits_again_only_after_explicit_idle_reply(self):
        for name in ('compose.yaml', '.env'):
            (self.root / name).touch()
        worker = Worker(self.root)
        worker.compose = Mock(side_effect=['null', '{"phase":"done"}', '{"_idle":true}', json.dumps(self.job)])
        worker.install = Mock()
        self.assertFalse(worker.tick())
        self.assertFalse(worker.tick())
        self.assertTrue(worker.tick())
        self.assertFalse(worker.tick())
        worker.install.assert_called_once_with(self.job)
        self.assertGreater(worker.compose.call_args.kwargs['timeout'], 15)
        self.assertIn('--idle-wait', worker.compose.call_args.args)
        self.assertEqual(json.loads(worker.compose.call_args.kwargs['data']), {})
        worker.compose.reset_mock(side_effect=True)
        worker.compose.return_value = 'null'
        worker.exchange()
        self.assertEqual(worker.compose.call_args.kwargs['timeout'], 15)
        self.assertEqual(json.loads(worker.compose.call_args.kwargs['data']), {})

    def test_command_reports_ready_once_then_goes_offline_without_new_request(self):
        output = io.StringIO()
        config = SimpleNamespace(data_dir=self.root)
        with patch.object(Config, 'load', return_value=config), redirect_stdout(output), \
                patch('sys.stdin', io.StringIO(json.dumps(self.request))):
            upgrade.worker_exchange(idle_wait=True)
        self.assertEqual(json.loads(output.getvalue()), {'_idle': True})
        self.assertEqual(self.writer.get(HEARTBEAT), 100)
        for age, live in [(15, True), (45, False), (60, False)]:
            with patch('listening.cutover.time.time', return_value=100 + age):
                self.assertEqual(upgrade.snapshot(self.writer)['available'], live)

    def test_cli_imports_do_not_load_web_server(self):
        subprocess.run([sys.executable, '-c',
                        'import sys, listening.upgrade, listening.store, listening.config; '
                        'assert "aiohttp" not in sys.modules'],
                       cwd=Path(__file__).resolve().parents[1], check=True)

    def test_interrupted_wait_leaves_queued_job_for_restart(self):
        def interrupt(seconds):
            self.writer.set(JOB, self.job)
            raise InterruptedError
        with patch.object(upgrade.time, 'sleep', interrupt), self.assertRaises(InterruptedError):
            upgrade.poll(self.reader, {})
        self.assertEqual(upgrade.poll(self.reader, {})['id'], 'new')
        self.assertEqual(self.elapsed, 0)
        self.assertEqual(self.writer.get(JOB), self.job)

    def test_idle_wait_never_delays_recovery(self):
        for name in ('compose.yaml', '.env'):
            (self.root / name).touch()
        worker = Worker(self.root)
        worker.journal.touch()
        worker.exchange = Mock(side_effect=AssertionError)
        worker.recover = Mock()
        self.assertFalse(worker.tick())
        worker.recover.assert_called_once_with()
        worker.exchange.assert_not_called()

    def test_read_after_replacement_ignores_previous_terminal_job(self):
        self.writer.set(JOB, dict(self.job, id='old', phase='rolled_back'))

        def submit(seconds):
            self.sleep(seconds)
            if self.elapsed == 2:
                self.writer.set(JOB, self.job)

        with patch.object(upgrade.time, 'sleep', submit):
            self.assertEqual(upgrade.poll(self.reader, {}), self.job)
        self.assertEqual(self.elapsed, 2)
        self.assertEqual(self.writer.get(HEARTBEAT), 100)

    def test_wait_timeout_does_not_fail_or_install_unclaimed_job(self):
        for name in ('compose.yaml', '.env'):
            (self.root / name).touch()
        worker = Worker(self.root)
        worker.compose = Mock(side_effect=[subprocess.TimeoutExpired('docker', 25),
                                           json.dumps(self.job)])
        worker.install = Mock()
        worker.report = Mock()
        with self.assertRaises(subprocess.TimeoutExpired):
            worker.tick()
        worker.report.assert_not_called()
        worker.install.assert_not_called()
        worker.tick()
        worker.install.assert_called_once_with(self.job)

    def test_worker_never_initializes_a_fresh_household_ahead_of_server(self):
        fresh = self.root / "new"
        fresh.mkdir()
        config = SimpleNamespace(data_dir=fresh)
        for idle in (True, False):
            output = io.StringIO()
            with patch.object(Config, "load", return_value=config), redirect_stdout(output), \
                    patch("sys.stdin", io.StringIO(json.dumps(self.request))):
                upgrade.worker_exchange(idle_wait=idle)
            self.assertEqual(list(fresh.iterdir()), [])
            self.assertIsNone(json.loads(output.getvalue()))
