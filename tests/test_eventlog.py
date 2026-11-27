"""Private persistent structured logging; no real service/network access."""

import asyncio
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import logging
import os
from pathlib import Path
import stat
import tempfile
import unittest
import warnings
from unittest.mock import patch

from listening.config import Config
from listening import eventlog


SAMPLE_HOME_AUDIO = "/".join(("", "Users", "Example User", "audio.mp3"))
SAMPLE_HOME_PREFIX = "/".join(("", "Users"))
SAMPLE_SERVER_IP = "192.0.2.8"


class EventLoggingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = logging.getLogger()
        self.previous_handlers, self.previous_level = self.root.handlers[:], self.root.level
        self.previous_event_level = eventlog.LOGGER.level
        self.previous_capture_warnings = logging._warnings_showwarning is not None
        self.previous_secrets = eventlog._secrets
        self.previous_throttles = eventlog._throttles.copy()
        self.output = io.StringIO()
        eventlog._throttles.clear()
        self.config = Config(ma_url="http://ma.test:8095", ma_token="fixture.credential-MA",
                             ha_url="http://ha.test:8123", public_url="http://listen.test:8098",
                             player_id="fixture-player", provider_id="filesystem-fixture",
                             data_dir=Path(self.temp.name) / "private", audio_root=Path(self.temp.name) / "audio",
                             mqtt={"username": "mqtt-private-user", "password": "mqtt-private-password"})

    def tearDown(self):
        for handler in self.root.handlers:
            if getattr(handler, "_eventlog_owned", False):
                handler.close()
        self.root.handlers[:] = self.previous_handlers
        self.root.setLevel(self.previous_level)
        eventlog.LOGGER.setLevel(self.previous_event_level)
        logging.captureWarnings(self.previous_capture_warnings)
        eventlog._secrets = self.previous_secrets
        eventlog._throttles.clear()
        eventlog._throttles.update(self.previous_throttles)

    def configure(self, **changes):
        for name, value in changes.items():
            setattr(self.config, name, value)
        with redirect_stdout(self.output):
            return eventlog.configure_logging(self.config)

    def records(self):
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def file_records(self):
        path = self.config.data_dir / "logs" / "listening.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()]

    def test_stdout_and_private_file_get_the_same_structured_record(self):
        self.configure()
        with eventlog.log_context(request_id="request-a", plan_id="plan_2", source="http"):
            eventlog.log_event("plan.saved", revision=9, enabled=False, elapsed_ms=12.5)
        record = self.records()[0]
        self.assertEqual(record["event"], "plan.saved")
        self.assertEqual(record["level"], "INFO")
        self.assertEqual(record["request_id"], "request-a")
        self.assertEqual(record["plan_id"], "plan_2")
        self.assertEqual(record["revision"], 9)
        self.assertIs(record["enabled"], False)
        self.assertEqual(record["elapsed_ms"], 12.5)
        self.assertEqual(self.file_records(), self.records())
        self.assertEqual(stat.S_IMODE((self.config.data_dir / "logs").stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.config.data_dir / "logs/listening.jsonl").stat().st_mode), 0o600)

    def test_structured_events_omit_constant_logger_without_shortening_ids(self):
        self.configure()
        request_id, message_id = "request-" + "a" * 64, "message-" + "b" * 64
        eventlog.log_event("plan.saved", request_id=request_id, ma_message_id=message_id, source="http")
        record = self.records()[0]
        self.assertNotIn("logger", record)
        self.assertEqual(record["request_id"], request_id)
        self.assertEqual(record["ma_message_id"], message_id)
        self.assertEqual(record["source"], "http")
        logging.getLogger("ordinary.library").info("Normal library message")
        self.assertEqual(self.records()[-1]["logger"], "ordinary.library")
        eventlog.LOGGER.info("Normal message on the event logger")
        self.assertEqual(self.records()[-1]["logger"], "listening.events")

    def test_null_correlation_scope_is_omitted_but_unknown_state_and_zero_remain(self):
        self.configure()
        eventlog.log_event("player.observed", request_id=None, plan_id=None, session_id=None,
                           player_id=None, job_id=None, ma_message_id=None, action=None,
                           source="background", available=None, state=None,
                           remaining_seconds=None, played_seconds=0, muted=False)
        record = self.records()[0]
        for key in ("request_id", "plan_id", "session_id", "player_id", "job_id", "ma_message_id", "action"):
            self.assertNotIn(key, record)
        for key in ("available", "state", "remaining_seconds"):
            self.assertIn(key, record)
            self.assertIsNone(record[key])
        self.assertEqual(record["played_seconds"], 0)
        self.assertIs(record["muted"], False)
        self.assertEqual(record["source"], "background")

    def test_context_accessor_returns_an_independent_shallow_sanitized_copy(self):
        before = eventlog.get_log_context()
        with eventlog.log_context(request_id="request-a", source="http", password="not-public"):
            copied = eventlog.get_log_context()
            self.assertEqual(copied["password"], "[redacted]")
            copied["request_id"] = "changed-outside-context"
            copied.pop("source")
            self.assertEqual(eventlog.get_log_context()["request_id"], "request-a")
            self.assertEqual(eventlog.get_log_context()["source"], "http")
            with eventlog.log_context(plan_id="plan_1"):
                self.assertEqual(eventlog.get_log_context()["plan_id"], "plan_1")
            self.assertNotIn("plan_id", eventlog.get_log_context())
        self.assertEqual(eventlog.get_log_context(), before)

    def test_reconfiguration_appends_persisted_records_without_duplicate_handlers(self):
        first = self.configure()
        eventlog.log_event("first.event")
        before = (self.config.data_dir / "logs/listening.jsonl").read_bytes()
        self.configure()
        eventlog.log_event("second.event")
        self.assertIsNone(first._fd)
        self.assertEqual([record["event"] for record in self.records()], ["first.event", "second.event"])
        self.assertEqual(len(self.root.handlers), 2)
        self.assertTrue((self.config.data_dir / "logs/listening.jsonl").read_bytes().startswith(before))
        self.assertEqual(len(self.file_records()), 2)

    def test_shutdown_then_emit_and_reconfigure_keep_original_private_file(self):
        self.configure()
        eventlog.log_event("before.shutdown")
        logging.shutdown()
        eventlog.log_event("after.shutdown")
        self.configure()
        eventlog.log_event("after.reconfigure")
        self.assertEqual([record["event"] for record in self.file_records()],
                         ["before.shutdown", "after.shutdown", "after.reconfigure"])
        self.assertEqual(len(self.root.handlers), 2)

    def test_root_writer_inherits_data_owner_for_existing_rotated_and_reopened_logs(self):
        self.config.data_dir.mkdir()
        logs = self.config.data_dir / "logs"
        logs.mkdir(mode=0o777)
        current, backup = logs / "listening.jsonl", logs / "listening.jsonl.1"
        current.write_text('{"event":"existing.current"}\n')
        backup.write_text('{"event":"existing.backup"}\n')
        parent = self.config.data_dir.stat()
        # Simulate a NAS mount owned by a different account without requiring
        # elevated test privileges or changing any actual filesystem owner.
        expected = (parent.st_uid + 37, parent.st_gid + 43)
        identity = lambda info: (info.st_dev, info.st_ino)
        owners = {identity(parent): expected}
        initial = {identity(path.stat()) for path in (logs, current, backup)}
        changed = []
        real_fstat = os.fstat

        def virtual_fstat(fd):
            info = real_fstat(fd)
            if identity(info) in owners:
                values = list(info)
                values[4], values[5] = owners[identity(info)]
                return os.stat_result(values)
            return info

        def virtual_fchown(fd, uid, gid):
            info = real_fstat(fd)
            changed.append((identity(info), uid, gid))
            owners[identity(info)] = (uid, gid)

        with patch("listening.eventlog.os.geteuid", return_value=0), \
                patch("listening.eventlog.os.fstat", side_effect=virtual_fstat), \
                patch("listening.eventlog.os.fchown", side_effect=virtual_fchown):
            handler = self.configure(log_max_bytes=1024)
            self.assertEqual(handler._owner, expected)
            self.assertTrue(initial <= {inode for inode, _, _ in changed})
            self.assertNotIn(identity(parent), {inode for inode, _, _ in changed})
            self.assertTrue(all((uid, gid) == expected for _, uid, gid in changed))

            changed.clear()
            handler._rotate()
            rotated_current = identity(current.stat())
            self.assertIn((rotated_current, *expected), changed)
            self.assertEqual(owners[identity(backup.stat())], expected)

            handler.close()
            # Ownership/mode drift between shutdown and reopen must be repaired.
            owners[identity(logs.stat())] = (0, 0)
            owners[rotated_current] = (0, 0)
            logs.chmod(0o777)
            current.chmod(0o666)
            changed.clear()
            eventlog.log_event("owner.reopened")
            self.assertIn((identity(logs.stat()), *expected), changed)
            self.assertIn((rotated_current, *expected), changed)

            self.configure()
            eventlog.log_event("owner.reconfigured")
            for path in logs.iterdir():
                self.assertEqual(owners[identity(path.stat())], expected)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(logs.stat().st_mode), 0o700)
            self.assertTrue(all((uid, gid) == expected for _, uid, gid in changed))

    def test_nonroot_writer_never_changes_ownership_on_open_rotation_or_reopen(self):
        with patch("listening.eventlog.os.geteuid", return_value=os.getuid() or 1), \
                patch("listening.eventlog.os.fchown") as chown:
            handler = self.configure(log_max_bytes=1024)
            eventlog.log_event("owner.nonroot")
            handler._rotate()
            handler.close()
            eventlog.log_event("owner.nonroot_reopened")
            self.configure()
            chown.assert_not_called()
        self.assertEqual(stat.S_IMODE((self.config.data_dir / "logs").stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.config.data_dir / "logs/listening.jsonl").stat().st_mode), 0o600)

    def test_rotation_retains_seven_total_files_with_exact_utf8_byte_limits(self):
        self.configure(log_max_bytes=1024)
        for sequence in range(90):
            eventlog.log_event("rotation.sample", sequence=sequence, detail="音" * 180)
        paths = list((self.config.data_dir / "logs").iterdir())
        self.assertEqual({path.name for path in paths}, {"listening.jsonl", *(f"listening.jsonl.{i}" for i in range(1, 7))})
        for path in paths:
            self.assertLessEqual(path.stat().st_size, 1024)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            for line in path.read_text().splitlines():
                self.assertEqual(json.loads(line)["event"], "rotation.sample")
        self.assertEqual(self.file_records()[-1]["sequence"], 89)
        oldest = [json.loads(line)["sequence"] for line in (self.config.data_dir / "logs/listening.jsonl.6").read_text().splitlines()]
        self.assertGreater(min(oldest), 0)

    def test_one_file_retention_and_reconfiguration_prune_old_numeric_backups(self):
        self.configure(log_max_bytes=1024)
        for sequence in range(30):
            eventlog.log_event("sample", sequence=sequence, detail="x" * 600)
        self.configure(log_files=1)
        for sequence in range(30, 35):
            eventlog.log_event("sample", sequence=sequence, detail="x" * 600)
        self.assertEqual([path.name for path in (self.config.data_dir / "logs").iterdir()], ["listening.jsonl"])
        self.assertEqual(self.file_records()[-1]["sequence"], 34)

    def test_known_credentials_and_sensitive_recursive_fields_are_redacted(self):
        self.configure()
        eventlog.log_event("redaction.sample", detail=" ".join((self.config.ma_token,
            self.config.mqtt["username"], self.config.mqtt["password"])),
            nested={"password": "unknown secret", "headers": {"Authorization": "Bearer unknown"},
                    "ma_token": "other secret", "config": {"any": "raw config"},
                    "items": [{"cookie": "session-cookie", "public_url": "http://private.test:123/path"}]},
            filename=SAMPLE_HOME_AUDIO, ma_message_id="request-7", command="player_queues/play_index")
        output = self.output.getvalue()
        for secret in (self.config.ma_token, *self.config.mqtt.values(), "unknown secret", "Bearer unknown",
                       "other secret", "raw config", "session-cookie", "private.test", "Example User"):
            self.assertNotIn(secret, output)
        record = self.records()[0]
        self.assertEqual(record["command"], "player_queues/play_index")
        self.assertEqual(record["ma_message_id"], "request-7")
        self.assertEqual(record["nested"]["password"], "[redacted]")

    def test_normal_logger_messages_and_exception_chains_are_sanitized(self):
        self.configure()
        logger = logging.getLogger("example.library")
        try:
            try:
                raise ValueError(f"Cannot open '{SAMPLE_HOME_AUDIO}'; Cookie: auth=unknown-cookie")
            except ValueError as error:
                raise RuntimeError(f"Backend https://user:password@{SAMPLE_SERVER_IP}:8095/api?secret=hidden " + self.config.ma_token) from error
        except RuntimeError:
            logger.exception("Ordinary logger C:\\Users\\Private\\audio.mp3 token=unknown-token\nFORGED ENTRY")
        record = self.records()[0]
        self.assertEqual(record["logger"], "example.library")
        self.assertEqual(record["event"], "log.message")
        self.assertEqual([entry["type"] for entry in record["exception"]["chain"]], ["RuntimeError", "ValueError"])
        self.assertTrue(record["exception"]["chain"][0]["frames"])
        self.assertEqual(record["exception"]["chain"][0]["frames"][-1]["file"], "test_eventlog.py")
        for secret in ("Example User", "Private\\\\audio", SAMPLE_SERVER_IP, self.config.ma_token, "unknown-cookie", "unknown-token"):
            self.assertNotIn(secret, self.output.getvalue())
        self.assertEqual(len(self.output.getvalue().splitlines()), 1)
        self.assertNotIn("\n", record["message"])
        self.assertNotIn("locals", self.output.getvalue())

    def test_exception_fields_keep_bounded_chain_and_basename_frames(self):
        self.configure()
        try:
            raise OSError("No access to /share/private/sound.mp3 password=private-password")
        except OSError as error:
            eventlog.log_event("operation.failed", level="ERROR", error=error, error_type=type(error).__name__)
        error = self.records()[0]["error"]["chain"][0]
        self.assertEqual(error["type"], "OSError")
        self.assertEqual(error["frames"][-1]["file"], "test_eventlog.py")
        self.assertNotIn("private-password", self.output.getvalue())
        self.assertNotIn("/share/private", self.output.getvalue())

    def test_explicit_exception_and_message_fields_remain_useful_and_sanitized(self):
        self.configure()
        try:
            raise RuntimeError("backend https://private.example/api?token=hidden")
        except RuntimeError as error:
            eventlog.log_event("operation.failed", level="ERROR", exception=error,
                               message="Read /private/household/file failed")
        record = self.records()[0]
        self.assertEqual(record["exception"]["chain"][0]["type"], "RuntimeError")
        self.assertEqual(record["message"], "Read [path] failed")
        self.assertNotIn("private.example", self.output.getvalue())

    def test_recursive_sanitizer_never_uses_object_repr_and_bounds_collections(self):
        class SecretObject:
            def __repr__(self):
                raise AssertionError("repr must not be evaluated")
        circular = ["normal"]
        circular.append(circular)
        value = eventlog.sanitize({"objects": [SecretObject(), Path("/private/file")], "cycle": circular,
                                   "numbers": [float("nan"), float("inf"), 2**4096],
                                   "many": list(range(100)), "too_long": "x" * 10000})
        self.assertEqual(value["objects"], ["<SecretObject>", "[path]"])
        self.assertEqual(value["cycle"], ["normal", "[circular]"])
        self.assertEqual(value["numbers"], [None, None, "[number out of range]"])
        self.assertLessEqual(len(value["many"]), eventlog.MAX_ITEMS + 1)
        self.assertLessEqual(len(value["too_long"]), eventlog.MAX_TEXT + 1)
        json.dumps(value, allow_nan=False)

    def test_records_are_bounded_even_with_large_unicode_and_nested_values(self):
        self.configure()
        eventlog.log_event("large.sample", request_id="r-1", plan_id="plan_1", revision=5,
                           payload={f"field-{i}": "音" * 10000 for i in range(100)})
        line = self.output.getvalue().encode()
        self.assertLessEqual(len(line), eventlog.MAX_RECORD_BYTES)
        record = self.records()[0]
        self.assertIs(record["truncated"], True)
        self.assertEqual(record["request_id"], "r-1")
        self.assertEqual(record["revision"], 5)

    def test_unicode_line_separators_and_surrogates_cannot_inject_or_break_json(self):
        self.configure()
        eventlog.log_event("unicode.sample", detail="one\u2028two\u2029three\x85four\udcff")
        self.assertEqual(len(self.output.getvalue().splitlines()), 1)
        self.assertEqual(self.records()[0]["detail"], "one two three four?")

    def test_malformed_third_party_record_falls_back_without_raw_traceback(self):
        self.configure()
        logging.getLogger("example").info("private body %s", self.config.ma_token,
                                          extra={"event_name": 7, "event_fields": object()})
        self.assertEqual(self.records()[0]["event"], "logging.format_failed")
        self.assertNotIn(self.config.ma_token, self.output.getvalue())
        self.assertNotIn("Traceback", self.output.getvalue())

    def test_ordinary_config_repr_is_removed_instead_of_dumping_settings(self):
        self.configure()
        logging.getLogger("example").info("Loaded %r", self.config)
        self.assertIn("[redacted configuration]", self.records()[0]["message"])
        self.assertNotIn("fixture-player", self.output.getvalue())
        self.assertNotIn("provider_id", self.output.getvalue())

    def test_broken_stdout_never_prints_raw_record_or_traceback_to_stderr(self):
        class BrokenStream(io.StringIO):
            def write(self, text):
                raise BrokenPipeError(f"Private {SAMPLE_HOME_AUDIO} and unknown-password")
        self.configure()
        self.root.handlers[0].setStream(BrokenStream())
        errors = io.StringIO()
        with redirect_stderr(errors):
            logging.getLogger("example").error("Raw secret %s", self.config.ma_token)
        diagnostic = json.loads(errors.getvalue())
        self.assertEqual(diagnostic["event"], "logging.stdout_failed")
        self.assertEqual(diagnostic["error_type"], "BrokenPipeError")
        self.assertNotIn(self.config.ma_token, errors.getvalue())
        self.assertNotIn(SAMPLE_HOME_PREFIX, errors.getvalue())
        self.assertEqual(self.file_records()[0]["message"], "Raw secret [redacted]")

    def test_python_warnings_use_json_logging_and_redact_paths(self):
        self.configure()
        errors = io.StringIO()
        with redirect_stderr(errors), warnings.catch_warnings():
            warnings.simplefilter("always")
            warnings.warn(f"Diagnostic {SAMPLE_HOME_AUDIO} token=warning-secret", RuntimeWarning)
        self.assertEqual(errors.getvalue(), "")
        record = self.records()[0]
        self.assertEqual(record["logger"], "py.warnings")
        self.assertEqual(record["level"], "WARNING")
        self.assertIn("RuntimeWarning", record["message"])
        self.assertNotIn(SAMPLE_HOME_AUDIO, self.output.getvalue())
        self.assertNotIn(str(Path(__file__).parent), self.output.getvalue())
        self.assertNotIn("warning-secret", self.output.getvalue())
        self.assertEqual(self.file_records(), self.records())

    def test_throttle_reports_suppressed_count_on_next_emitted_event(self):
        self.configure()
        for now in (0, 1, 2, 3, 11):
            with patch("listening.eventlog.time.monotonic", return_value=now):
                eventlog.log_event("ma.unavailable", level="WARNING", throttle_key="connection", throttle_seconds=10)
        records = self.records()
        self.assertEqual(len(records), 2)
        self.assertNotIn("suppressed_count", records[0])
        self.assertEqual(records[1]["suppressed_count"], 3)
        with patch("listening.eventlog.MAX_THROTTLE_KEYS", 4):
            for index in range(20):
                eventlog.log_event("unique.error", throttle_key=f"secret-key-{index}", throttle_seconds=10)
            self.assertLessEqual(len(eventlog._throttles), 4)
            self.assertNotIn("secret-key", str(eventlog._throttles))

    def test_context_isolated_between_concurrent_tasks_and_nested_scopes(self):
        self.configure()
        async def worker(name):
            with eventlog.log_context(request_id=name, plan_id="plan_1"):
                await asyncio.sleep(0)
                eventlog.log_event("task.event")
                with eventlog.log_context(plan_id="plan_2"):
                    eventlog.log_event("nested.event")
                eventlog.log_event("restored.event")
        async def run():
            await asyncio.gather(worker("task-a"), worker("task-b"))
        asyncio.run(run())
        eventlog.log_event("outside.event")
        for name in ("task-a", "task-b"):
            records = [record for record in self.records() if record.get("request_id") == name]
            self.assertEqual([record["plan_id"] for record in records], ["plan_1", "plan_2", "plan_1"])
        self.assertNotIn("request_id", self.records()[-1])

    def test_log_event_works_with_assertlogs_without_handler_configuration(self):
        with self.assertLogs("listening.events", level="INFO") as captured:
            with eventlog.log_context(request_id="without-configuration"):
                eventlog.log_event("assertlogs.event", password="never retained", outcome="ok")
        record = captured.records[0]
        self.assertEqual(record.event_name, "assertlogs.event")
        self.assertEqual(record.event_fields["request_id"], "without-configuration")
        self.assertEqual(record.event_fields["password"], "[redacted]")

    def test_configured_info_level_filters_debug_and_error_string_level_is_supported(self):
        self.configure()
        self.assertFalse(eventlog.log_event("debug.hidden", level="DEBUG"))
        child = logging.getLogger("third.party.debug")
        with patch.object(child, "level", logging.DEBUG):
            child.debug("A library configured its own debug verbosity")
        self.assertTrue(eventlog.log_event("error.visible", level="ERROR"))
        self.assertEqual([record["event"] for record in self.records()], ["error.visible"])
        self.configure(log_level="DEBUG")
        self.assertTrue(eventlog.log_event("debug.visible", level="DEBUG"))

    def test_opaque_ids_are_stable_without_containing_original_identity(self):
        value = "private-player://household/living-room"
        self.assertEqual(eventlog.opaque_id(value), eventlog.opaque_id(value))
        self.assertNotEqual(eventlog.opaque_id(value), eventlog.opaque_id(value + "-2"))
        self.assertRegex(eventlog.opaque_id(value), r"^id_[0-9a-f]{12}$")
        self.assertIsNone(eventlog.opaque_id(None))
        self.assertEqual(eventlog.sanitize({"token_ref": eventlog.opaque_id(value)})["token_ref"], eventlog.opaque_id(value))

    def test_log_directory_current_file_backup_and_hardlink_are_not_followed(self):
        for kind in ("directory", "current", "backup", "hardlink", "fifo"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temporary:
                self.config.data_dir = Path(temporary) / "state"
                self.config.data_dir.mkdir()
                target = Path(temporary) / "outside"
                if kind == "directory":
                    target.mkdir()
                    (self.config.data_dir / "logs").symlink_to(target, target_is_directory=True)
                else:
                    target.write_text("untouched")
                    logs = self.config.data_dir / "logs"
                    logs.mkdir()
                    name = logs / ("listening.jsonl.1" if kind == "backup" else "listening.jsonl")
                    if kind == "hardlink":
                        os.link(target, name)
                    elif kind == "fifo":
                        os.mkfifo(name)
                    else:
                        name.symlink_to(target)
                with self.assertRaises((OSError, ValueError)):
                    self.configure()
                if target.is_file():
                    self.assertEqual(target.read_text(), "untouched")
                else:
                    self.assertEqual(list(target.iterdir()), [])

    def test_open_is_nonblocking_if_a_file_becomes_a_fifo_after_initial_validation(self):
        handler = self.configure()
        original = os.open
        def check_flags(name, flags, *args, **kwargs):
            if name == "racing-fifo":
                self.assertTrue(flags & os.O_NONBLOCK, "Opening a replacement FIFO must not block")
                raise OSError("FIFO without a reader")
            return original(name, flags, *args, **kwargs)
        with patch("listening.eventlog.os.open", side_effect=check_flags):
            with self.assertRaises(OSError):
                handler._open("racing-fifo")


class LoggingConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "config.json"
        self.values = {"ma_url": "http://ma.test:8095", "ma_token": "fixture-token",
                       "public_url": "http://listen.test:8098", "provider_id": "fixture-provider",
                       "auth_mode": "local", "audio_root": "/media/audio", "data_dir": "/state"}

    def load(self, **changes):
        self.path.write_text(json.dumps({**self.values, **changes}))
        return Config.load(self.path, check_paths=False)

    def test_old_configs_keep_info_ten_mib_seven_total_files_without_new_fields(self):
        config = self.load()
        self.assertEqual((config.log_level, config.log_max_bytes, config.log_files), ("INFO", 10 * 1024 * 1024, 7))
        config = self.load(log_level="DEBUG", log_max_bytes=2048, log_files=2)
        self.assertEqual((config.log_level, config.log_max_bytes, config.log_files), ("DEBUG", 2048, 2))

    def test_log_settings_validate_types_levels_and_resource_bounds(self):
        for name, values in {"log_level": [None, False, 20, "info", "TRACE", [], {}],
                             "log_max_bytes": [None, False, "1024", 0, 1023, 100 * 1024 * 1024 + 1],
                             "log_files": [None, True, "7", 0, 31]}.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    with self.assertRaisesRegex(ValueError, name):
                        self.load(**{name: value})


if __name__ == "__main__":
    unittest.main()
