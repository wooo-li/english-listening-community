"""Learning cursor boundaries, independent of queue transport and timers."""
import unittest

from listening import progress


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.tracks = [dict(name=name, uri=f"library://track/{name}", duration=10) for name in ("a", "b")]
        self.config = dict(track_repeats=2, group_rounds=2, resume="position")
        self.cursor = dict(progress.new_progress("cursor"), snapshot=self.tracks)

    def test_batch_boundaries_do_not_change_the_sequence(self):
        for limit in (1, 2, 3, 128):
            with self.subTest(limit=limit):
                cursor = self.cursor.copy()
                observed = []
                while not cursor["completed"] and len(observed) < 10:
                    if not cursor["snapshot"]:
                        cursor["snapshot"] = self.tracks[::-1]
                    changes, entries, _ = progress.prepare_batch(cursor, self.config, continuing=True, limit=limit)
                    self.assertLessEqual(len(entries), limit)
                    observed.extend((e["name"], e["repeat_index"]) for e in entries)
                    cursor.update(changes)
                    cursor.update(progress.advance(cursor, entries[-1], self.config))
                self.assertEqual(observed, [(name, repeat) for name in "abba" for repeat in range(2)])
                self.assertEqual((cursor["round_index"], cursor["snapshot"]), (2, []))

    def test_saved_end_is_clamped_and_manual_seek_overrides_restart(self):
        self.config["resume"] = "restart_track"
        self.cursor["position"] = 10
        for continuing, override, expected in [(False, False, 0), (False, True, 9), (True, False, 9)]:
            edited = dict(self.cursor, seek_position_override=override)
            changes, _, _ = progress.prepare_batch(edited, self.config, continuing=continuing, limit=1)
            self.assertEqual(changes["position"], expected)
            self.assertEqual(edited["position"], 10)

    def test_token_identifies_occurrence_and_survives_position_changes(self):
        state = dict(id="plan_3", progress=self.cursor, session={"id": "session"})
        original = progress.seek_info(state)
        token = original["track_token"]
        self.cursor.update(position=7)
        self.assertEqual(progress.seek_info(state)["track_token"], token)
        self.assertEqual(progress.seek_target(dict(original, available=True), token, 10), 9)
        for field in ("cursor_id", "track_index", "repeat_index", "round_index"):
            changed = dict(state, progress=dict(self.cursor, **{field: 1}))
            with self.assertRaisesRegex(ValueError, "track changed"):
                progress.seek_target(progress.seek_info(changed), token, 1)

    def test_terminal_zero_preserves_only_the_same_occurrence(self):
        _, entries, _ = progress.prepare_batch(self.cursor, self.config, continuing=True, limit=2)
        active = dict(entries=entries, account_index=0, account_position=8)
        self.assertEqual(progress.checkpoint(active, 0, 0, None)["position"], 8)
        self.assertEqual(progress.checkpoint(active, 1, 0, None)["position"], 0)
