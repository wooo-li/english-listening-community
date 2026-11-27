"""Standalone first-run defaults, config migration and normal scheduling."""

import copy
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from zoneinfo import ZoneInfo

from listening.config import Config
from listening.engine import Engine
from listening.store import Store
from test_engine import FakeMA


class StandaloneConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "settings.json"
        self.values = {"ma_url": "http://music.internal:8095", "ma_token": "test-token",
                       "public_url": "http://listen.internal:8099", "provider_id": "filesystem",
                       "audio_root": "/media/audio", "data_dir": "/state", "auth_mode": "local"}

    def load(self, **changes):
        values = {**self.values, **changes}
        self.path.write_text(json.dumps(values), encoding="utf-8")
        return Config.load(self.path, check_paths=False)

    def test_local_first_run_needs_neither_home_assistant_nor_selected_output(self):
        config = self.load()
        self.assertEqual(config.ha_url, "")
        self.assertEqual(config.player_id, "")
        self.assertEqual(config.auth_mode, "local")
        self.assertFalse(hasattr(config, 'dev_mode'))
        self.assertFalse(hasattr(config, 'dev_player_ids'))

    def test_ha_mode_still_requires_home_assistant_and_output(self):
        self.values.pop("auth_mode")
        with self.assertRaisesRegex(ValueError, "ha_url.*player_id"):
            self.load()
        config = self.load(ha_url="http://home.internal:8123", player_id="existing-speaker")
        self.assertEqual(config.auth_mode, "ha")
        self.assertEqual(config.player_id, "existing-speaker")

    def test_local_mode_validates_supplied_optional_fields_instead_of_coercing(self):
        for field in ("ha_url", "player_id"):
            for value in (None, False, 0, " ", "\n"):
                with self.subTest(field=field, value=value):
                    with self.assertRaisesRegex(ValueError, field):
                        self.load(**{field: value})
        with self.assertRaisesRegex(ValueError, "ha_url"):
            self.load(ha_url="file:///tmp/home")

    def test_auth_mode_remains_strict(self):
        for value in ("standalone", "HA", None, False, [], {}):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "auth_mode|Missing required"):
                    self.load(auth_mode=value)

    def test_legacy_json_development_fields_are_ignored_without_rewriting_file(self):
        for changes in ({'dev_mode':True}, {'dev_player_ids':['old-web']},
                        {'dev_mode':True,'dev_player_ids':['old-web']},
                        {'dev_mode':False,'dev_player_ids':[]}):
            with self.subTest(changes=changes):
                config = self.load(player_id='network-speaker', **changes)
                original = self.path.read_bytes()
                reloaded = Config.load(self.path, check_paths=False)
                self.assertEqual(self.path.read_bytes(), original)
                self.assertEqual(config.player_id, 'network-speaker')
                self.assertEqual(reloaded.player_id, 'network-speaker')
                self.assertFalse(hasattr(reloaded, 'dev_mode'))
                self.assertFalse(hasattr(reloaded, 'dev_player_ids'))

    def test_legacy_fields_do_not_change_ha_or_mqtt_compatibility(self):
        config = self.load(auth_mode='ha',ha_url='http://home.internal:8123',
            player_id='network-speaker',mqtt={'host':'broker.internal'},
            dev_mode=True,dev_player_ids=['old-web'])
        self.assertEqual(config.auth_mode, 'ha')
        self.assertEqual(config.mqtt, {'host':'broker.internal'})
        self.assertEqual(config.player_id, 'network-speaker')

    def test_retiring_known_fields_does_not_ignore_other_configuration_mistakes(self):
        with self.assertRaisesRegex(ValueError, 'Unknown configuration fields: misspelled'):
            self.load(dev_mode=True,dev_player_ids=[],misspelled='fixture')


class ObservedMA(FakeMA):
    """Record reads too: a safe first-run state must not contact MA at all."""
    def __init__(self):
        super().__init__()
        self.reads = []

    async def queue(self, player_id):
        self.reads.append(("queue", player_id))
        return await super().queue(player_id)

    async def playlist_tracks(self, uri):
        self.reads.append(("playlist_tracks", uri))
        return await super().playlist_tracks(uri)

    async def player(self, player_id):
        self.reads.append(("player", player_id))
        return {"available": True, "volume_level": 26}


class StandaloneEngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "plans.sqlite")
        self.ma = ObservedMA()
        self.now = datetime(2026, 11, 9, 18, 1, tzinfo=ZoneInfo("UTC"))

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    def engine(self, player_id="", **kwargs):
        return Engine(self.store, self.ma, player_id, now=lambda: self.now, **kwargs)

    def assert_no_ma(self):
        self.assertEqual(self.ma.reads, [])
        self.assertEqual(self.ma.calls, [])

    async def test_unselected_first_run_is_unavailable_without_ma_reads(self):
        engine = self.engine()
        for plan in engine.states():
            self.assertEqual(plan["player"]["player_id"], "")
            self.assertIs(plan["player"]["available"], False)
        for plan_id in (None, "plan_1", "plan_2", "plan_3"):
            player = await engine.player_state(plan_id)
            self.assertEqual(player, {"player_id": "", "available": False,
                                      "volume_level": None, "muted": False})
        await engine.tick()
        self.assert_no_ma()

    async def test_unselected_play_and_volume_fail_clearly_without_ma(self):
        engine = self.engine()
        with self.assertRaisesRegex(ValueError, "Select an output device"):
            await engine.command("plan_1", "play")
        for plan_id in (None, "plan_1"):
            with self.assertRaisesRegex(ValueError, "Select an output device"):
                await engine.set_volume(20, plan_id)
        self.assertIn("Select an output device", engine.get_plan("plan_1")["error"])
        self.assertIsNone(engine.get_plan("plan_1")["session"])
        self.assert_no_ma()

    async def test_explicit_empty_plan_does_not_fall_back_to_deployment_output(self):
        engine = self.engine("living-room")
        engine._state("plan_1")["config"]["player_id"] = ""
        self.assertEqual((await engine.player_state("plan_1"))["player_id"], "")
        with self.assertRaisesRegex(ValueError, "Select an output device"):
            await engine.command("plan_1", "play")
        self.assertEqual(engine._active_player({"player_id": "", "config": {}}), "")
        self.assert_no_ma()

    async def test_direct_start_and_preflight_do_not_contact_ma_without_output(self):
        engine = self.engine()
        with self.assertRaisesRegex(ValueError, "Select an output device"):
            await engine._start("plan_1")
        with self.assertRaisesRegex(ValueError, "Select an output device"):
            await engine._preflight_start(engine._state("plan_1"))
        self.assert_no_ma()

    async def test_no_output_recovery_does_not_fall_back_or_send_ma_requests(self):
        self.store.set("engine:active", {"plan_id": "plan_1", "player_id": "", "config": {"player_id": ""}})
        engine = self.engine("living-room")
        await engine.tick()
        self.assertIsNotNone(engine._pending_recovery)
        self.assertIn("unavailable", engine.get_plan("plan_1")["error"])
        self.assert_no_ma()

    async def test_manual_play_on_selected_output_remains_available(self):
        engine = self.engine("web-test")
        await engine.update_draft("plan_1", "playlist_uri", "library://playlist/1")
        await engine.save_plan("plan_1")
        await engine.command("plan_1", "play")
        state = engine.get_plan("plan_1")
        self.assertEqual(state["playback_state"], "Playing")
        self.assertEqual(state["session"]["kind"], "manual")
        self.assertTrue(any(command == "player_queues/play_index" for command, args in self.ma.calls))
        self.assertTrue(all(args.get("queue_id", "web-test") == "web-test" for command, args in self.ma.calls))

    async def test_enabled_schedule_persists_and_starts_at_due_time_with_fake_ma(self):
        self.now = self.now.replace(hour=17, minute=59)
        engine = self.engine("web-test")
        await engine.update_draft("plan_1", "playlist_uri", "library://playlist/1")
        await engine.update_draft("plan_1", "enabled", True)
        await engine.save_plan("plan_1")
        self.assertEqual(engine.get_plan('plan_1')['next_run'], '2026-11-09T18:00:00+00:00')
        self.assertTrue(self.store.get('plan:plan_1')['config']['enabled'])
        await engine.tick()
        self.assertEqual(self.ma.calls, [])
        self.now = self.now.replace(hour=18, minute=1)
        await engine.tick()
        self.assertEqual(engine.get_plan("plan_1")["playback_state"], "Playing")
        self.assertEqual(engine.get_plan("plan_1")["session"]["kind"], "scheduled")
        self.assertEqual(self.ma.current['state'], 'playing')
        starts = [args for command,args in self.ma.calls if command == 'player_queues/play_index']
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0]['queue_id'], 'web-test')

    async def test_disabling_saved_plan_prevents_due_time_playback(self):
        self.now = self.now.replace(hour=17,minute=59)
        engine = self.engine('web-test')
        config = copy.deepcopy(engine.get_plan('plan_1')['config'])
        config.update(enabled=True,playlist_uri='library://playlist/1')
        await engine.save_plan('plan_1', config=config)
        config['enabled'] = False
        await engine.save_plan('plan_1', config=config)
        self.now += timedelta(minutes=2)
        await engine.tick()
        self.assertIsNone(engine._active)
        self.assertIsNone(engine.get_plan('plan_1')['next_run'])
        self.assertFalse(self.store.get('plan:plan_1')['config']['enabled'])
        self.assertEqual(self.ma.calls, [])

    async def test_saved_plan_enable_flags_survive_restart_unchanged(self):
        self.now = self.now.replace(hour=17,minute=0)
        engine = self.engine('web-test')
        flags = [True,False,True]
        for index,enabled in enumerate(flags,1):
            plan_id = f'plan_{index}'
            config = copy.deepcopy(engine.get_plan(plan_id)['config'])
            config.update(enabled=enabled,playlist_uri='library://playlist/1')
            await engine.save_plan(plan_id, config=config)
        reloaded = self.engine('web-test')
        self.assertEqual([state['config']['enabled'] for state in reloaded.states()],flags)
        self.assertEqual([state['draft']['enabled'] for state in reloaded.states()],flags)
        self.assertEqual(self.ma.calls, [])


if __name__ == "__main__":
    unittest.main()
