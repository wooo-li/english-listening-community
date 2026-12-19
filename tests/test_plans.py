"""Plan settings contracts that run with the standard library alone."""
from copy import deepcopy
import unittest

from listening.media_uri import split_uri
from listening.plans import (
    default_plan, draft_path, normalize_session_config, normalize_stored_configs, validate_config,
)


class PlanSettingsTests(unittest.TestCase):
    def setUp(self):
        self.plan = default_plan("plan_3", "desk")

    def test_new_plans_have_independent_days_and_optional_output(self):
        self.assertEqual(self.plan["name"], "Plan 3")
        self.assertFalse(self.plan["enabled"])
        self.assertTrue(self.plan["announcements"])
        self.assertEqual(self.plan["announcement_language"], "page")
        for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun"):
            weekend = day in ("sat", "sun")
            self.assertEqual(self.plan["days"][day], dict(
                enabled=True, start="09:00" if weekend else "18:00", minutes=45 if weekend else 30))
        self.plan["days"]["thu"]["minutes"] = 15
        self.assertEqual(self.plan["days"]["fri"]["minutes"], 30)
        other = default_plan("plan_3")
        self.assertEqual(other["days"]["thu"]["minutes"], 30)
        self.assertNotIn("player_id", other)

    def test_loading_an_incomplete_draft_keeps_edits_and_inherits_saved_output(self):
        state = {"config": dict(self.plan, volume=20), "draft": {"name": "", "custom": 4}}
        before = deepcopy(state)
        config, draft = normalize_stored_configs(state, "plan_3", "instance")
        self.assertEqual(config, self.plan)
        self.assertEqual(draft, dict(name="", custom=4, player_id="desk", manual_time_mode="separate",
                                     announcements=True, announcement_language="page", page_language="en"))
        self.assertEqual(state, before)
        self.assertEqual(normalize_stored_configs({"config": config, "draft": draft}, "plan_3", "instance"),
                         (config, draft))

    def test_missing_draft_starts_with_instance_defaults(self):
        config, draft = normalize_stored_configs({"config": self.plan}, "plan_3", "instance")
        self.assertEqual(draft, default_plan("plan_3", "instance"))
        config["days"]["mon"]["minutes"] = 20
        self.assertEqual(self.plan["days"]["mon"]["minutes"], 30)
        self.assertEqual(draft["days"]["mon"]["minutes"], 30)

    def test_session_snapshot_does_not_acquire_new_plan_settings(self):
        snapshot = dict(volume=30, track_repeats=3, days=self.plan["days"])
        result = normalize_session_config(snapshot, "speaker")
        self.assertEqual(result, dict(player_id="speaker", track_repeats=3,
                                      manual_time_mode="separate", days=self.plan["days"]))
        self.assertIn("volume", snapshot)
        self.assertIsNot(result["days"], snapshot["days"])

    def test_legacy_edit_inherits_only_omitted_compatibility_fields(self):
        saved = dict(self.plan, announcements=False, page_language="zh", announcement_language="en",
                     cover_illustration=32, manual_time_mode="shared")
        edit = dict(name="  Stories  ", enabled=False, playlist_uri="", resume="position",
                    track_repeats=20, group_rounds=100, days=self.plan["days"], volume=20, extra=3)
        before = deepcopy(edit)
        result = validate_config(edit, saved=saved)
        self.assertEqual(result, dict(saved, name="Stories", track_repeats=20, group_rounds=100,
                                      manual_time_mode="separate"))
        self.assertEqual(edit, before)
        self.assertIsNot(result["days"]["thu"], edit["days"]["thu"])
        self.assertEqual(validate_config(self.plan, saved=saved), self.plan)

    def test_invalid_edits_keep_error_text_and_priority(self):
        for fields, message in [
            ({"announcements": 1, "player_id": None}, "Choose valid voice announcement settings."),
            ({"cover_illustration": True}, "Choose a valid plan cover."),
            ({"player_id": "desk\n"}, "Choose a valid output device."),
            ({"name": " "}, "Enter a plan name containing 1–64 characters."),
            ({"enabled": 1}, "Plan enabled must be true or false."),
            ({"enabled": True}, "Choose a playlist before enabling this plan."),
            ({"playlist_uri": "library://track/2"}, "Select a valid Music Assistant playlist."),
            ({"track_repeats": True}, "Track repeats must be between 1 and 20."),
            ({"group_rounds": 101}, "Group rounds must be between 1 and 100."),
            ({"manual_time_mode": None}, "Choose a valid manual listening mode."),
            ({"resume": "start"}, "Choose a valid resume mode."),
            ({"days": {}}, "Configure all seven days independently."),
        ]:
            with self.subTest(fields=fields):
                with self.assertRaises(ValueError) as error:
                    validate_config(dict(self.plan, **fields), saved=self.plan)
                self.assertEqual(str(error.exception), message)

    def test_start_times_are_normalized_without_changing_the_input(self):
        for raw, expected in [("0:00", "00:00"), ("7:30", "07:30"), ("9:59", "09:59"),
                              ("07:30", "07:30"), ("10:00", "10:00"), ("23:59", "23:59")]:
            with self.subTest(raw=raw):
                edit = deepcopy(self.plan)
                edit["days"]["mon"]["start"] = raw
                result = validate_config(edit)
                self.assertEqual(result["days"]["mon"]["start"], expected)
                self.assertEqual(edit["days"]["mon"]["start"], raw)
                self.assertEqual(result["days"]["tue"], self.plan["days"]["tue"])

    def test_invalid_start_times_are_not_padded(self):
        for raw in ("7:3", "7:60", "25:00", "007:30", "730", "7:", "", None):
            with self.subTest(raw=raw):
                edit = deepcopy(self.plan)
                edit["days"]["mon"]["start"] = raw
                with self.assertRaisesRegex(ValueError, "valid start time for Mon"):
                    validate_config(edit)

    def test_invalid_weekday_does_not_modify_input(self):
        for field, value, message in [
            ("enabled", 1, "Invalid daily schedule."),
            ("start", "24:00", "Enter a valid start time for Thu (HH:MM)."),
            ("minutes", 121, "Session duration must be between 1 and 120 minutes."),
        ]:
            edit = deepcopy(self.plan)
            edit["days"]["thu"][field] = value
            before = deepcopy(edit)
            with self.assertRaises(ValueError) as error:
                validate_config(edit)
            self.assertEqual(str(error.exception), message)
            self.assertEqual(edit, before)

    def test_draft_edits_are_limited_to_individual_settings(self):
        self.assertEqual(draft_path("player_id"), ["player_id"])
        self.assertEqual(draft_path("days.thu.start"), ["days", "thu", "start"])
        for path in ("volume", "days", "days.thu", "days.unknown.start", "days.mon.extra"):
            with self.assertRaisesRegex(ValueError, "Unknown plan setting"):
                draft_path(path)

    def test_media_references_preserve_encoded_ids_in_settings(self):
        uri = "local://playlist/a%2Fb%20c"
        self.assertEqual(split_uri(uri), ("local", "a/b c"))
        self.assertEqual(split_uri("library://track/1", "track"), ("library", "1"))
        self.assertEqual(validate_config(dict(self.plan, playlist_uri=uri))["playlist_uri"], uri)
