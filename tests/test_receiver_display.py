"""Windows HDMI idle protection, without sending audio or changing a power plan."""
import contextlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import receiver_process as receiver


PLAY = "connected=1\ntrust=paired\nstreaming=1\nstate=playing\n"
IDLE = PLAY.replace("streaming=1", "streaming=0")
HOLD, RELEASE = 0x80000003, 0x80000000


class DisplayTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cli = Mock(return_value=PLAY)
        self.output = Mock(return_value=True)
        self.power = Mock(return_value=1)
        for name, mock in (("subprocess.check_output", self.cli), ("display_output", self.output),
                           ("set_execution_state", self.power)):
            self.enterContext(patch("receiver_process." + name, mock))
        self.enterContext(patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True))
        self.guard = receiver.DisplayGuard(self.root, "speaker.exe", ["--port", "12345"])

    def changed(self, status):
        self.cli.return_value = status
        (self.root / receiver.STREAM_CHANGE).touch()
        self.guard.update()

    def test_only_while_receiving_and_release_on_pause_resume_stop_and_disconnect(self):
        self.changed(IDLE)
        self.assertFalse(self.power.called)
        self.changed(PLAY)
        self.changed(PLAY)
        self.changed(PLAY.replace("playing", "paused"))
        self.changed(PLAY)
        self.changed(IDLE)
        self.changed(PLAY)
        self.changed(PLAY.replace("connected=1", "connected=0"))
        self.assertEqual(self.power.call_args_list, [call(HOLD), call(RELEASE)] * 3)
        self.assertEqual(self.cli.call_args.args[0], ["speaker.exe", "status-kv", "--port", "12345"])
        self.assertEqual(self.cli.call_args.kwargs["creationflags"], 0x08000000)

    def test_no_idle_polling_and_no_hold_for_input_unpaired_or_incomplete_status(self):
        self.changed(IDLE + "input_streaming=1\n")
        for _ in range(12):
            self.guard.update()
        self.cli.assert_called_once()
        self.changed(PLAY.replace("trust=paired", "trust=unpaired"))
        self.changed("streaming=1\n")
        self.assertFalse(self.power.called)

    def test_watchdog_rechecks_output_and_missed_stop_without_a_hook(self):
        with patch("receiver_process.time.monotonic", return_value=0) as now:
            self.output.return_value = False
            self.changed(PLAY)
            self.assertFalse(self.power.called)
            self.output.return_value = True
            now.return_value = 6
            self.guard.update()
            self.output.return_value = False
            now.return_value = 12
            self.guard.update()
            self.output.return_value = True
            now.return_value = 18
            self.guard.update()
            self.cli.return_value = IDLE
            now.return_value = 24
            self.guard.update()
        self.assertEqual(self.power.call_args_list, [call(HOLD), call(RELEASE)] * 2)

    def test_errors_release_then_recover_and_exit_releases(self):
        with self.guard:
            self.changed(PLAY)
            self.cli.side_effect = subprocess.TimeoutExpired("status-kv", 2)
            self.changed(PLAY)
            self.cli.side_effect = None
            self.changed(PLAY)
            self.output.side_effect = OSError("device gone")
            self.changed(PLAY)
            self.output.side_effect = None
            self.changed(PLAY)
        self.assertEqual(self.power.call_args_list, [call(HOLD), call(RELEASE)] * 3)

    def test_failed_power_call_is_retried(self):
        self.power.side_effect = [0, 1, 0, 1]
        with self.guard, patch("receiver_process.time.monotonic", return_value=0) as now:
            self.changed(PLAY)
            now.return_value = 2
            self.guard.update()
            self.changed(IDLE)
            now.return_value = 4
            self.guard.update()
        self.assertEqual(self.power.call_args_list, [call(HOLD)] * 2 + [call(RELEASE)] * 2)

    def test_supervisor_releases_on_stop_and_unexpected_exit_only_on_windows(self):
        spec = dict(profile="speaker-test", binary="speaker.exe", name="TV", endpoint="example.test:8927")
        profile = self.root / spec["profile"]
        profile.mkdir()
        stop = self.root / "stop"
        for platform, output, crash in (("win32", "portaudio", True), ("win32", "portaudio", False),
                                         ("linux", "pulse", False), ("linux", "portaudio", False)):
            with self.subTest(platform=platform, output=output, crash=crash):
                self.power.reset_mock()
                self.cli.reset_mock()
                stop.unlink(missing_ok=True)
                (self.root / "active.json").write_text(json.dumps(dict(spec, output=output)))
                (profile / receiver.STREAM_CHANGE).touch()
                child = Mock(returncode=7 if crash else 0)
                child.poll.side_effect = [None, child.returncode]
                with patch.object(sys, "platform", platform), patch.object(receiver.os, "umask"), patch.object(
                        receiver, "player", return_value=contextlib.nullcontext((child, []))) as spawn, patch.object(
                        receiver.time, "sleep", side_effect=lambda _: None if crash else stop.touch()):
                    if crash:
                        with self.assertRaises(SystemExit) as exc:
                            receiver.serve(self.root)
                        self.assertEqual(exc.exception.code, 7)
                    else:
                        receiver.serve(self.root)
                self.assertFalse((self.root / "running.json").exists())
                self.assertEqual(spawn.call_args.kwargs["notify"], platform == "win32")
                if platform == "win32":
                    self.assertEqual(self.power.call_args_list, [call(HOLD), call(RELEASE)])
                else:
                    self.power.assert_not_called()
                    self.cli.assert_not_called()

    def test_hooks_are_static_and_only_enabled_for_the_login_player(self):
        with patch.object(receiver, "socket") as sockets, patch.object(subprocess, "Popen") as spawn:
            sockets.has_ipv6 = False
            for notify in (True, False):
                with receiver.player(self.root, "speaker.exe", "paired.conf", "example.test:8927",
                                     "TV & speakers", "portaudio", notify=notify):
                    args = spawn.call_args.args[0]
                    for flag in ("--hook-start", "--hook-stop"):
                        if notify:
                            self.assertEqual(args[args.index(flag)+1], "type nul > stream.changed")
                        else:
                            self.assertNotIn(flag, args)
                    self.assertEqual(spawn.call_args.kwargs["creationflags"], 0x08000000)
                    self.assertEqual(spawn.call_args.kwargs["cwd"], self.root if notify else None)
