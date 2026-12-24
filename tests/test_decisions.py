"""Independent playback policies and read-side contracts."""
from copy import deepcopy
from datetime import datetime, UTC
import unittest

from listening import decisions, presentation
from listening.decisions import Pause
from listening.messages import describe_message
from listening.plans import default_plan
from listening.progress import new_progress


class Decisions(unittest.TestCase):
    def test_pause_codes_and_translations(self):
        self.assertEqual(set(presentation.PAUSE_STATUS), set(Pause))
        for cause, label in presentation.PAUSE_STATUS.items():
            message = describe_message(label)
            self.assertEqual(message["fallback"], label)
            self.assertTrue(message["translations"]["zh-Hans"])
        self.assertEqual(Pause.PAUSED.reason("pause"), "user_pause")
        self.assertEqual(Pause.PAUSED.reason("reset"), "progress_reset")
        self.assertEqual(Pause.SEEK_EXPIRED.reason(None), "seek_unconfirmed")
        self.assertEqual(Pause.EARLY_END.reason(None), "unexpected_queue_end")

    def test_opening_and_final_cues_are_exclusive(self):
        self.assertFalse(decisions.opening_cue(continuing=False, scheduled=False, resumable=True))
        self.assertFalse(decisions.opening_cue(continuing=True, scheduled=True, resumable=False))
        self.assertTrue(decisions.opening_cue(continuing=False, scheduled=True, resumable=True))
        self.assertIsNone(decisions.cue_language({"announcements": False}))
        self.assertEqual(decisions.cue_language({"page_language": "zh"}), "zh")
        self.assertEqual(decisions.cue_language({"announcement_language": "en", "page_language": "zh"}), "en")
        self.assertEqual(decisions.batch_result(True, 0), "complete")
        self.assertEqual(decisions.batch_result(False, 0), "end")
        self.assertEqual(decisions.batch_result(False, 1), "continue")

    def test_offline_samples_cannot_prove_foreign_playback(self):
        self.assertEqual(decisions.queue_state(dict(available=False, item_id="other"), ["ours"]), "unavailable")
        self.assertEqual(decisions.queue_state(dict(item_id="other"), ["ours"]), "foreign")
        self.assertEqual(decisions.queue_state(dict(item_id="ours"), ["ours"]), "owned")

    def test_seek_ignores_stale_reports_and_fails_closed(self):
        seek = dict(issued_at=42, started=100, target=10)
        sample = dict(elapsed_time=10, state="playing", elapsed_time_last_updated=41)
        self.assertEqual(decisions.seek_observation(seek, sample, True, 102), (None, None))
        sample.update(local_sample_time=43)
        self.assertEqual(decisions.seek_observation(seek, sample, True, 102), (None, 10))
        sample.update(local_sample_time=40, elapsed_time_last_updated=50)
        self.assertEqual(decisions.seek_observation(seek, sample, True, 102), (None, None))
        del sample["local_sample_time"]
        sample.update(elapsed_time_last_updated=42)
        self.assertEqual(decisions.seek_observation(seek, sample, True, 102), (None, 10))
        self.assertEqual(decisions.seek_observation(seek, sample, False, 102), (Pause.SEEK_EXPIRED, None))
        self.assertEqual(decisions.seek_observation(seek, sample, True, 111), (Pause.SEEK_EXPIRED, None))

    def test_local_rendering_decides_completion_even_after_long_wait(self):
        active = dict(entries=[dict(duration=10)], index=0)
        for rendered, complete in ((9.89, False), (9.91, True)):
            self.assertEqual(decisions.plausible_completion(
                active, 0, include_target=True, rendered=rendered, now=3600, drained_tail=True), complete)

    def test_public_view_leaves_plan_and_player_cache_intact(self):
        now = datetime(2026, 11, 9, 17, tzinfo=UTC)
        cfg = default_plan("plan_3", "room")
        state = dict(id="plan_3", config=cfg, draft=deepcopy(cfg), progress=new_progress("cursor"))
        original = deepcopy(state)
        players = {}
        view = presentation.plan_view(state, now, players, None, recovering=False)
        view["player"]["available"] = True
        view["config"]["enabled"] = True
        self.assertNotIn("snapshot", view["progress"])
        self.assertNotIn("cursor_id", view["progress"])
        self.assertEqual(players, {})
        self.assertEqual(state, original)
        self.assertEqual(view["actions"], ["play"])
