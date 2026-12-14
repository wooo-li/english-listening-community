"""Plan transitions without storage or speakers."""
from copy import deepcopy
import unittest

from listening import lifecycle
from listening.plans import default_plan


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.id = "plan_" + "f" * 32
        config = dict(default_plan("plan_3", "desk"), playlist_uri="library://playlist/1", enabled=True)
        self.state = lifecycle.new_plan(self.id, config, {"position": 15})
        self.state["daily"] = dict(scheduled_pending=True, pending_config=config)

    def test_creation_retry_requires_original_revision_and_settings(self):
        config = lifecycle.creation_config(self.id, self.state["config"])
        lifecycle.check_creation_retry(self.state, config)
        for changes in ({"revision": 1}, {"config": dict(config, name="Other")}):
            with self.assertRaisesRegex(ValueError, "already exists"):
                lifecycle.check_creation_retry(dict(self.state, **changes), config)
        for revision in (True, False, 1, "0"):
            with self.assertRaisesRegex(ValueError, "another device"):
                lifecycle.check_revision(self.state, revision)

    def test_cancel_copy_has_fresh_progress_and_preserves_archive(self):
        catalog = [dict(name="Stories", uri="library://playlist/1")]
        with self.assertRaisesRegex(ValueError, "past plan"):
            lifecycle.inherits_output(self.state, self.state["config"])
        self.state.update(lifecycle.archive(self.state, "cancelled", "2026-12-14", catalog))
        self.assertEqual(self.state["status"], "Cancelled")
        self.assertEqual(self.state["archived"]["playlist"], "Stories")
        with self.assertRaisesRegex(ValueError, "read-only"):
            lifecycle.check_editable(self.state)
        before = deepcopy(self.state)
        new_id = "plan_" + "0" * 32
        config = lifecycle.creation_config(new_id, self.state["config"])
        self.assertTrue(lifecycle.inherits_output(self.state, config))
        self.assertFalse(lifecycle.inherits_output(self.state, dict(config, player_id="other")))
        clone = lifecycle.new_plan(new_id, config, {"position": 0})
        clone["draft"]["days"]["thu"]["start"] = "17:00"
        self.assertEqual(clone["config"]["days"]["thu"]["start"], "18:00")
        self.assertEqual((clone["revision"], clone["progress"]["position"]), (0, 0))
        self.assertNotIn("archived", clone)
        self.assertEqual(self.state, before)

    def test_disable_removes_pending_work_without_ending_session(self):
        self.state["session"] = dict(status="paused", remaining_seconds=30)
        before = deepcopy(self.state)
        changes = lifecycle.schedule_change(self.state, False)
        self.assertEqual(self.state, before)
        self.state.update(changes)
        self.assertEqual(self.state["daily"], dict(scheduled_pending=False))
        self.assertFalse(self.state["draft"]["enabled"])
        self.assertEqual(self.state["session"], before["session"])

    def test_output_only_save_keeps_an_independent_draft(self):
        self.state.update(lifecycle.edit_draft(self.state, "player_id", "bedroom"))
        self.state.update(lifecycle.edit_draft(self.state, "player_id", "bedroom"))
        self.assertEqual(self.state["revision"], 1)
        candidate = dict(self.state["config"], player_id="kitchen")
        self.state.update(lifecycle.saved_settings(self.state, candidate, output_only=True, transferred=True))
        self.assertEqual(self.state["draft"]["player_id"], "bedroom")
        self.state.update(lifecycle.discard_draft(self.state))
        self.assertEqual(self.state["draft"]["player_id"], "kitchen")
        self.assertEqual(self.state["revision"], 3)

    def test_playlist_reset_and_completion(self):
        with self.assertRaisesRegex(ValueError, "Confirm Save and reset"):
            lifecycle.playlist_changed(self.state, {"playlist_uri": "library://playlist/2"}, False)
        changes = lifecycle.archive(self.state, "completed", "2026-12-13", [])
        self.assertNotIn("status", changes)
        self.assertEqual(changes["archived"], dict(reason="completed", at="2026-12-13", playlist=""))
