"""Deployment validation and CLI checks never contact HA, MA or a speaker."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from listening import __version__
from listening.__main__ import main
from listening.app import create_app
from listening.config import Config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="listening-config-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / "audio").mkdir()
        self.path = self.root / "settings.json"
        self.values = {
            "ma_url": "http://ma.test:8095", "ma_token": "configured-ma-token",
            "ha_url": "http://ha.test:8123", "public_url": "http://listening.test:8098",
            "player_id": "fixture-player", "provider_id": "filesystem_local--fixture",
            "audio_root": "audio", "data_dir": "state", "mqtt": {},
        }

    def test_platform_defaults_and_callbacks_are_supplied_by_launcher(self):
        from cuckoocue.platform import Deployment

        native = Deployment(self.root / "state", self.root / "audio")
        values = {**self.values, "public_url": "http://localhost:19098", "ma_url": "http://managed-ma:8095"}
        values.pop("data_dir")
        values.pop("audio_root")
        desktop = self.load(dict(values, host="0.0.0.0"), deployment=native)
        container = self.load(values, check_paths=False)
        self.assertEqual(desktop.data_dir, native.data_dir)
        self.assertEqual(desktop.audio_root, native.audio_root)
        self.assertEqual(container.data_dir, Path("/data"))
        self.assertEqual(container.announcement_origin(), "http://listening-service:8098")
        self.assertEqual(desktop.announcement_origin("family.test"), "http://family.test:19098")
        self.assertIsNone(desktop.announcement_origin())
        private = self.load(values, deployment=native)
        self.assertIsNone(private.announcement_origin("family.test"))
        private.announcement_base_url = "http://host.docker.internal:19098"
        self.assertEqual(private.announcement_origin(), private.announcement_base_url)
        values["ma_url"] = "http://host.docker.internal:8095"
        self.assertEqual(self.load(values, check_paths=False).announcement_origin(), "http://host.docker.internal:19098")
        values["ma_url"] = "http://localhost:8095"
        self.assertEqual(self.load(values, deployment=native).announcement_origin("family.test"), values["public_url"])
        with self.assertRaises(ValueError):
            self.load(dict(values, _deployment="native"), deployment=native)

    def test_shared_household_snapshot_and_legacy_imports(self):
        from datetime import datetime, timezone
        from cuckoocue.platform import Deployment
        from cuckoocue.listening import progress, schedule, sessions, upgrade_policy
        from listening import engine, progress as legacy_progress, sessions as legacy_sessions
        from listening.upgrade_policy import upgrade_block_reason
        from listening.store import Store
        from test_engine import FakeMA

        self.assertIs(engine.next_start, schedule.next_start)
        self.assertIs(legacy_progress.new_progress, progress.new_progress)
        self.assertIs(legacy_sessions.account, sessions.account)
        self.assertIs(upgrade_block_reason, upgrade_policy.upgrade_block_reason)
        container = self.load()
        desktop = self.load(deployment=Deployment(self.root / "other", self.root / "other-audio"))
        self.assertEqual(container.data_dir, desktop.data_dir)
        store = Store(container.data_dir / "listening.sqlite3")
        self.addCleanup(store.close)
        now = datetime(2026, 1, 5, 10, tzinfo=timezone.utc)
        first = engine.Engine(store, FakeMA(), container.player_id, container.timezone, now=lambda: now)
        state = first._plans["plan_3"]
        state["config"].update(enabled=True, playlist_uri="library://playlist/1")
        state["progress"]["position"] = 27
        first._save(state)
        expected = first.get_plan("plan_3")
        second = engine.Engine(store, FakeMA(), desktop.player_id, desktop.timezone, now=lambda: now)
        observed = second.get_plan("plan_3")
        self.assertTrue(expected["next_run"])
        self.assertEqual(observed["next_run"], expected["next_run"])
        self.assertEqual(observed["progress"], expected["progress"])

    def load(self, values=None, **options):
        self.path.write_text(json.dumps(self.values if values is None else values), encoding="utf-8")
        return Config.load(self.path, **options)

    def test_required_deployment_settings_have_no_personal_defaults(self):
        config = self.load()
        self.assertEqual(config.timezone, "UTC")
        for key in ("ma_url", "ma_token", "ha_url", "public_url", "player_id", "provider_id"):
            with self.subTest(missing=key):
                values = {name: value for name, value in self.values.items() if name != key}
                with self.assertRaisesRegex(ValueError, key):
                    self.load(values)

    def test_relative_paths_are_based_on_config_location_not_working_directory(self):
        with patch("pathlib.Path.cwd", return_value=self.root / "different-working-directory"):
            config = self.load()
        self.assertEqual(config.audio_root, self.root / "audio")
        self.assertEqual(config.data_dir, self.root / "state")
        self.assertFalse(config.data_dir.exists(), "Validation must not create runtime state")

    def test_absolute_paths_and_explicit_existing_settings_remain_unchanged(self):
        values = {**self.values, "audio_root": str(self.root / "audio"), "data_dir": str(self.root / "state"),
                  "timezone": "Asia/Singapore", "mqtt": {"host": "broker.test", "port": 1883,
                  "username": "configured-user", "password": "configured-password"}}
        config = self.load(values)
        self.assertEqual(config.audio_root, self.root / "audio")
        self.assertEqual(config.timezone, values["timezone"])
        self.assertEqual(config.mqtt, values["mqtt"])
        self.assertNotIn("instance_id", config.mqtt)

    def test_setup_can_validate_container_paths_without_creating_host_directories(self):
        values = {**self.values, "audio_root": str(self.root / "unmounted-container-audio")}
        config = self.load(values, check_paths=False)
        self.assertFalse(config.audio_root.exists())
        self.assertFalse(config.data_dir.exists())
        with self.assertRaisesRegex(ValueError, "audio_root"):
            self.load(values)
        with self.assertRaisesRegex(ValueError, "ma_token"):
            self.load({**values, "ma_token": "REPLACE_WITH_A_SERVER_TOKEN"}, check_paths=False)

    def test_host_setup_does_not_resolve_container_paths_through_host_symlinks(self):
        link = self.root / "container-mount"
        link.symlink_to(self.root / "audio", target_is_directory=True)
        values = {**self.values, "audio_root": str(link)}
        self.assertEqual(self.load(values, check_paths=False).audio_root, link)
        self.assertEqual(self.load(values).audio_root, self.root / "audio")

    def test_invalid_json_shapes_and_unknown_fields_have_actionable_errors(self):
        for values in ([], None, "settings"):
            with self.subTest(values=values):
                self.path.write_text(json.dumps(values))
                with self.assertRaisesRegex(ValueError, "JSON object"):
                    Config.load(self.path)
        self.path.write_text("{")
        with self.assertRaisesRegex(ValueError, "UTF-8 JSON"):
            Config.load(self.path)
        with self.assertRaisesRegex(ValueError, "Unknown configuration fields: misspelled"):
            self.load({**self.values, "misspelled": "not-a-secret"})

    def test_urls_reject_invalid_types_inline_credentials_and_non_root_public_url(self):
        bad = [("ma_url", value) for value in (None, 1, "", "ftp://ma.test", "http://user:secret@ma.test", "http://ma.test:invalid", "http://ma.test:0", "http://ma.test/path?token=secret", "http://ma.test/#fragment", "http://ma. test", "http://<ma-host>:8095", "http://${MA_HOST}:8095")]
        bad += [("ha_url", "http://:secret@ha.test"), ("public_url", "https://listening.test/subpath")]
        for field, value in bad:
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                self.load({**self.values, field: value})
        config = self.load({**self.values, "ma_url": "http://ma.test/base/", "ha_url": "https://ha.test/",
                            "public_url": "http://[::1]:8098/"})
        self.assertEqual(config.ma_url, "http://ma.test/base")
        self.assertEqual(config.ha_url, "https://ha.test")
        self.assertEqual(config.public_url, "http://[::1]:8098")

    def test_secrets_and_identifiers_reject_placeholders_without_revealing_values(self):
        for field in ("ma_token", "player_id", "provider_id"):
            for value in (None, True, 3, "", "REPLACE_WITH_VALUE", "YOUR_VALUE", "<value>", "${VALUE}"):
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                    self.load({**self.values, field: value})
        with self.assertRaises(ValueError) as caught:
            self.load({**self.values, "ma_url": "http://user:PRIVATE_VALUE@ma.test"})
        self.assertNotIn("PRIVATE_VALUE", str(caught.exception))
        config = self.load({**self.values, "mqtt": {"username": "named-user", "password": "private-broker-value"}})
        self.assertNotIn("configured-ma-token", repr(config))
        self.assertNotIn("private-broker-value", repr(config))

    def test_timezones_ports_and_bind_settings_are_checked_before_startup(self):
        for field, value in (("timezone", "Not/AZone"), ("timezone", "../UTC"), ("timezone", None),
                             ("port", True), ("port", "8098"), ("port", 0), ("port", 65536),
                             ("host", ""), ("host", "http://bind.test")):
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                self.load({**self.values, field: value})
        for zone in ("UTC", "Europe/Berlin", "America/New_York"):
            with self.subTest(zone=zone):
                self.assertEqual(self.load({**self.values, "timezone": zone}).timezone, zone)

    def test_paths_require_valid_types_and_keep_private_state_outside_audio_library(self):
        for key in ("audio_root", "data_dir"):
            for value in (None, True, 3, "", [], "bad\x00path"):
                with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, key):
                    self.load({**self.values, key: value})
        for path in ("audio", "audio/private-state"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "data_dir must be outside"):
                self.load({**self.values, "data_dir": path}, check_paths=False)
        (self.root / "state-file").write_text("existing file")
        with self.assertRaisesRegex(ValueError, "data_dir"):
            self.load({**self.values, "data_dir": "state-file"})

    def test_mqtt_types_and_unsafe_namespace_values_are_rejected(self):
        for value in (None, [], "broker"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "mqtt"):
                self.load({**self.values, "mqtt": value})
        cases = [("port", value) for value in (True, "1883", 0, 65536)]
        cases += [("host", value) for value in ("", "mqtt://broker.test", "broker\ntest")]
        cases += [("prefix", value) for value in ("", "/root", "root/", "a//b", "a/#", "a/+", "a b")]
        cases += [("discovery_prefix", "a/#"), ("client_id", "two words")]
        cases += [("instance_id", value) for value in (None, "", "Upper", "bad/id", "bad-id", "_first", "a" * 49)]
        cases += [("username", "YOUR_USERNAME"), ("password", "REPLACE_WITH_PASSWORD")]
        for field, value in cases:
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "mqtt." + field):
                self.load({**self.values, "mqtt": {field: value}})
        with self.assertRaisesRegex(ValueError, "mqtt.username"):
            self.load({**self.values, "mqtt": {"password": "configured-password"}})

    def test_path_permissions_are_checked_as_the_running_user_without_writing(self):
        real_access = os.access
        modes = []
        def deny_audio(path, mode):
            modes.append(mode)
            return False if Path(path) == self.root / "audio" else real_access(path, mode)
        with patch("listening.config.os.access", side_effect=deny_audio), self.assertRaisesRegex(ValueError, "audio_root must be readable"):
            self.load()
        self.assertEqual(modes[0], os.R_OK | os.W_OK | os.X_OK)
        with patch("listening.config.os.access", side_effect=lambda path, mode: Path(path) != self.root), \
                self.assertRaisesRegex(ValueError, "data_dir or its nearest"):
            self.load({**self.values, "data_dir": "not-created/nested/state"})
        self.assertFalse((self.root / "not-created").exists())
        with patch("listening.config.os.access", return_value=False) as access:
            self.load(check_paths=False)
            access.assert_not_called()

    def test_explicit_mqtt_namespace_and_legacy_extra_options_are_preserved(self):
        mqtt = {"host": "broker.test", "port": 1884, "username": "configured-user",
                "password": "configured-password", "instance_id": "dev_1_test",
                "prefix": "home/development", "client_id": "explicit-client",
                "discovery_prefix": "custom_homeassistant", "future_option": "untouched"}
        config = self.load({**self.values, "mqtt": mqtt})
        self.assertEqual(config.mqtt, mqtt)
        self.assertIsNot(config.mqtt, mqtt, "JSON loading should not share the caller's object")

    def test_cli_check_uses_validation_without_starting_app_or_network(self):
        self.load()
        with patch("sys.argv", ["english-listening", "--config", str(self.path), "--check"]), \
                patch("listening.__main__.create_app") as create, \
                patch("listening.__main__.web.run_app") as serve, redirect_stdout(io.StringIO()) as output:
            main()
        self.assertIn("valid", output.getvalue())
        create.assert_not_called()
        serve.assert_not_called()
        self.assertFalse((self.root / "state").exists())
        self.path.write_text(json.dumps({**self.values, "timezone": "Not/AZone"}))
        with patch("sys.argv", ["english-listening", "--config", str(self.path), "--check"]), \
                redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit) as caught:
            main()
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("timezone", error.getvalue())
        self.assertNotIn("Traceback", error.getvalue())

    def test_cli_version_uses_the_package_version_without_loading_configuration(self):
        with patch("sys.argv", ["english-listening", "--version"]), \
                patch("listening.__main__.Config.load") as load, redirect_stdout(io.StringIO()) as output, \
                self.assertRaises(SystemExit) as caught:
            main()
        self.assertEqual(caught.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), __version__)
        load.assert_not_called()


class RuntimeValidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_config_objects_use_the_same_validation_before_side_effects(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = Config(ma_url="http://ma.test", ma_token="REPLACE_WITH_TOKEN",
                            ha_url="http://ha.test", public_url="http://app.test",
                            player_id="test-player", provider_id="test-provider",
                            audio_root=root / "audio", data_dir=root / "state")
            with patch("listening.app.aiohttp.ClientSession") as session, self.assertRaisesRegex(ValueError, "ma_token"):
                await create_app(config)
            session.assert_not_called()
            self.assertFalse(config.data_dir.exists())
