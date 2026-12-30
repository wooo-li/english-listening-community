"""Virtual resource listening rules. No player, audio output or wall-clock waits."""

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
import json
import unittest

from cuckoocue.audio_engine.timeline import Clip
from cuckoocue.listening import progress, sessions
from cuckoocue.listening.audio_session import AudioSession, Cursor, Occurrence


RATE = 44100
NOW = datetime(2026, 12, 30, 18, tzinfo=UTC)


def episode(seconds, track=0, repeat=0, rnd=0):
    return Occurrence(Clip(str(track), seconds * RATE), rnd, track, repeat)


def clock(seconds, origin=NOW):
    return dict(now=origin + timedelta(seconds=seconds), monotonic_ns=round(seconds * 10**9))


def create(*items, budget=20, plan_end=True, **kw):
    return AudioSession(items, rate=RATE, budget=budget * RATE, day=NOW.date(), plan_end=plan_end, **kw)


class AudioSessionTests(unittest.TestCase):
    def test_all_real_cue_lengths_and_prefetch(self):
        for intro, tail in ((237961, 229995), (237961, 391730), (189522, 193588), (189522, 331315)):
            with self.subTest(intro=intro, tail=tail):
                s = create(episode(25), intro=Clip("open", intro), outro=Clip("close", tail))
                end = s.timeline.frames
                self.assertEqual(s.observe(1, end, **clock(0)), 0)
                self.assertTrue(s.start(1, **clock(0)))
                self.assertEqual(s.observe(1, end, **clock(4)), 0)
                self.assertEqual(s.observe(1, intro + RATE, **clock(7)), RATE)
                self.assertEqual(s.observe(1, end - 1, **clock(36)), 19 * RATE)
                self.assertEqual((s.remaining, s.ended, s.completed), (0, False, False))
                self.assertEqual(s.checkpoint, Cursor(0, 0, 0, 17 * RATE))
                self.assertEqual(s.observe(1, end, **clock(37)), 0)
                self.assertTrue(s.ended)
                self.assertEqual(s.heard, 20 * RATE)

    def test_fifteen_minutes_preserves_history_but_restarts_at_1457(self):
        s = create(episode(1200), budget=900)
        s.start(1, **clock(0))
        self.assertEqual(s.observe(1, 900 * RATE, **clock(900)), 900 * RATE)
        self.assertEqual(s.checkpoint.frame, 897 * RATE)
        self.assertFalse(s.completed)
        self.assertTrue(s.ended)

    def test_resume_across_tracks_repeats_and_rounds(self):
        for second in (episode(18, track=1), episode(18, repeat=1), episode(18, rnd=1)):
            items = (episode(18), second)
            s = create(*items)
            s.start(1, **clock(0))
            s.observe(1, 18 * RATE, **clock(18))
            self.assertEqual(s.checkpoint, Cursor(second.round_index, second.track_index,
                                                  second.repeat_index, 0))
            s.observe(1, 20 * RATE, **clock(20))
            saved = Cursor(**json.loads(json.dumps(asdict(s.checkpoint))))
            self.assertEqual(saved, Cursor(0, 0, 0, 17 * RATE))
            resumed = create(*items, start=saved)
            self.assertEqual(resumed.timeline.body[0], Clip("0", RATE, 17 * RATE))
            self.assertEqual(resumed.timeline.locate(RATE).index, 1)
            self.assertEqual(resumed.heard, 0)

    def test_final_content_wins_even_when_budget_ends_at_same_frame(self):
        for seconds in (1, 5, 20):
            s = create(episode(seconds), complete=Clip("done", 9), outro=Clip("end", 6))
            s.start(1, **clock(0))
            self.assertEqual(s.timeline.outro.source, "done")
            s.observe(1, seconds * RATE, **clock(seconds))
            self.assertTrue(s.completed)
            self.assertIsNone(s.checkpoint)
            self.assertFalse(s.ended)
            s.observe(1, s.timeline.frames, **clock(seconds + 1))
            self.assertTrue(s.ended)
            self.assertEqual(s.heard, seconds * RATE)

    def test_pause_disconnect_and_resume_in_fade_ignore_old_generation(self):
        s = create(episode(50))
        s.start(1, **clock(0))
        s.observe(1, 18 * RATE, **clock(18))
        self.assertFalse(s.can_redirect)
        with self.assertRaises(ValueError):
            s.seek(0)
        with self.assertRaises(ValueError):
            s.skip()
        s.pause(1)
        self.assertEqual(s.observe(1, 20 * RATE, **clock(100)), 0)
        self.assertEqual(s.checkpoint.frame, 18 * RATE)
        self.assertAlmostEqual(s.timeline.gain(s.position), 2 / 3)
        self.assertFalse(s.start(1, **clock(100)))
        self.assertTrue(s.start(2, **clock(100)))
        s.pause(1)
        self.assertEqual(s.observe(1, 20 * RATE, **clock(101)), 0)
        self.assertEqual(s.observe(2, 20 * RATE, **clock(101)), RATE)
        s.observe(2, 20 * RATE, **clock(102))
        self.assertEqual(s.checkpoint.frame, 17 * RATE)

    def test_repeated_seek_replay_and_skip_use_only_confirmed_body(self):
        s = create(episode(60), episode(60, repeat=1), episode(40, track=1),
                   intro=Clip("in", RATE), outro=Clip("out", RATE))
        s.start(1, **clock(0))
        s.observe(1, 5 * RATE, **clock(5))
        s.seek(30 * RATE)
        s.seek(40 * RATE)
        self.assertFalse(s.start(2, **clock(6)))
        self.assertTrue(s.start(3, **clock(10)))
        self.assertIsNone(s.timeline.intro)
        self.assertEqual(s.observe(2, 9 * RATE, **clock(12)), 0)
        s.observe(3, 3 * RATE, **clock(13))
        self.assertEqual(s.checkpoint.frame, 43 * RATE)
        s.seek(2 * RATE)
        s.start(4, **clock(15))
        s.observe(4, 3 * RATE, **clock(18))
        s.skip()
        self.assertEqual(s.remaining, 10 * RATE)
        s.start(5, **clock(22))
        self.assertEqual(s.checkpoint, Cursor(0, 1, 0, 0))
        s.observe(5, 11 * RATE, **clock(33))
        self.assertEqual(s.heard, 20 * RATE)
        self.assertEqual(s.checkpoint, Cursor(0, 1, 0, 7 * RATE))

    def test_failed_controls_do_not_invalidate_current_resource(self):
        s = create(episode(20), intro=Clip("start", 1))
        s.start(1, **clock(0))
        with self.assertRaises(ValueError):
            s.seek(4)
        s.observe(1, 5, **clock(1))
        with self.assertRaises(ValueError):
            s.skip()
        with self.assertRaises(ValueError):
            s.seek(20 * RATE)
        self.assertEqual((s.generation, s.heard), (1, 4))
        self.assertEqual(s.observe(1, 6, **clock(2)), 1)

    def test_midnight_during_intro_or_body_never_charges_tomorrow(self):
        origin = NOW.replace(hour=23, minute=59, second=57)
        for intro, charged in ((1, 2), (5, 0)):
            s = create(episode(60), intro=Clip("in", intro * RATE))
            s.start(1, **clock(0, origin))
            self.assertEqual(s.observe(1, 8 * RATE, **clock(8, origin)), charged * RATE)
            self.assertTrue(s.expired)
            self.assertEqual(s.observe(1, 12 * RATE, **clock(12, origin)), 0)
            self.assertEqual(s.checkpoint.frame, charged * RATE)
            self.assertFalse(s.start(1, **clock(15, origin)))

    def test_clock_render_and_duplicate_guards(self):
        s = create(episode(50), intro=Clip("open", RATE))
        s.start(1, **clock(0))
        self.assertEqual(s.observe(1, 20 * RATE, **clock(2)), RATE)
        self.assertEqual(s.observe(1, 20 * RATE, **clock(3), rendered=2 * RATE + 1), 1)
        self.assertEqual(s.observe(1, 20 * RATE, **clock(2.9)), 0)
        self.assertEqual(s.observe(1, 2 * RATE, **clock(4)), 0)
        self.assertEqual(s.observe(1, 4 * RATE, **clock(4)), 2 * RATE - 1)
        self.assertEqual(s.observe(1, 4 * RATE, **clock(4)), 0)
        self.assertEqual(s.heard, 3 * RATE)

    def test_daily_budget_projection_is_idempotent_and_uses_core_rules(self):
        for scheduled, shared in ((True, True), (False, True), (False, False)):
            config = {"days": {"wed": {"minutes": 1}}, "manual_time_mode": "shared" if shared else "separate"}
            daily = sessions.daily_budget(None, config, NOW, initialize=True)
            daily["played_seconds"] = 40
            session, frozen = sessions.allocate(daily, config, NOW, "abc", scheduled=scheduled)
            s = create(episode(90), budget=int(session["remaining_seconds"]))
            s.start(1, **clock(0))
            s.observe(1, 5 * RATE, **clock(5))
            before = (session.copy(), daily.copy())
            remaining, changes = s.totals(session, frozen or daily)
            self.assertEqual((session, daily), before)
            self.assertEqual((remaining, changes), s.totals(session, frozen or daily))
            self.assertEqual(changes["listening_seconds"][session["kind"]], 5)
            self.assertEqual(remaining, 15 if shared else 55)
            self.assertEqual(changes.get("played_seconds"), 45 if shared else None)

    def test_core_batch_with_imprecise_metadata_and_overlapping_repeats(self):
        snapshot = [{"uri": "a", "duration": 12}, {"uri": "b", "duration": 21}]
        state = dict(progress.new_progress("c1"), snapshot=snapshot, round_index=2)
        config = dict(track_repeats=2, group_rounds=3, resume="position")
        _, entries, _ = progress.prepare_batch(state, config, continuing=True, limit=3)
        items = Occurrence.from_batch(entries, state["round_index"], {"a": 12 * RATE + 1, "b": 21 * RATE})
        s = create(*items, budget=25, plan_end=False)
        self.assertEqual(s.timeline.body[-1].frames, RATE - 2)
        s.start(1, **clock(0))
        s.observe(1, s.timeline.frames, **clock(25))
        self.assertEqual(s.checkpoint, Cursor(2, 0, 1, 10 * RATE - 1))
        self.assertFalse(s.completed)
        self.assertEqual(state["position"], 0)

    def test_partial_batch_cannot_mark_a_plan_complete_or_lose_remaining_time(self):
        with self.assertRaisesRegex(ValueError, "more occurrences"):
            create(episode(19), plan_end=False)
        s = create(episode(20), plan_end=False, complete=Clip("done", 1))
        s.start(1, **clock(0))
        with self.assertRaisesRegex(ValueError, "more occurrences"):
            s.seek(RATE)
        self.assertEqual(s.generation, 1)
        self.assertIsNone(s.timeline.outro)
        s.observe(1, 20 * RATE, **clock(20))
        self.assertFalse(s.completed)
        self.assertEqual(s.checkpoint.frame, 17 * RATE)

    def test_many_small_polls_match_a_single_observation(self):
        s = create(episode(100), intro=Clip("in", 101))
        s.start(1, **clock(0))
        charged = 0
        for i in range(1, 20001):
            tick = dict(now=NOW + timedelta(milliseconds=i), monotonic_ns=i * 1_000_000)
            boundary = i * RATE // 1000
            charged += s.observe(1, boundary, **tick)
            self.assertEqual(s.observe(1, boundary, **tick), 0)
        self.assertEqual(charged, RATE * 20 - 101)
        self.assertEqual(s.checkpoint.frame, charged)
        self.assertEqual(s.remaining, 101)

    def test_pause_before_midnight_does_not_resume_yesterday(self):
        s = create(episode(35))
        s.start(1, **clock(0))
        s.observe(1, 42, **clock(1))
        s.pause(1)
        self.assertFalse(s.start(2, **clock(86400)))
        self.assertTrue(s.expired)
        self.assertEqual(s.checkpoint.frame, 42)

    def test_short_session_timed_fade_and_unknown_saved_occurrence(self):
        for frames in (1, 3, 100, 5 * RATE):
            s = AudioSession((episode(10),), rate=RATE, budget=frames, day=NOW.date(), plan_end=True)
            s.start(1, **clock(0))
            s.observe(1, frames, **clock(5))
            self.assertEqual(s.heard, frames)
            self.assertEqual(s.checkpoint.frame, min(frames - 1, frames - frames // 2))
        with self.assertRaisesRegex(ValueError, "Unknown occurrence"):
            create(episode(60), start=Cursor(0, 0, 1, 12))

    def test_late_start_after_pausing_a_pending_seek_is_ignored(self):
        s = create(episode(60))
        s.start(1, **clock(0))
        s.observe(1, 2 * RATE, **clock(2))
        s.seek(35 * RATE)
        self.assertEqual(s.checkpoint.frame, 2 * RATE)
        s.pause(2)
        self.assertFalse(s.start(2, **clock(5)))
        self.assertEqual(s.observe(2, 6 * RATE, **clock(11)), 0)
        self.assertTrue(s.start(3, **clock(12)))
        self.assertEqual(s.observe(3, 3 * RATE, **clock(13)), RATE)
        self.assertEqual(s.checkpoint.frame, 3 * RATE)
        self.assertEqual(s.heard, 3 * RATE)

    def test_stall_credit_does_not_leak_past_midnight(self):
        s = create(episode(60))
        origin = NOW.replace(hour=23, minute=59, second=45)
        s.start(1, **clock(0, origin))
        s.observe(1, 0, **clock(14, origin))
        self.assertEqual(s.observe(1, 5 * RATE, **clock(19, origin)), RATE)
        self.assertTrue(s.expired)

    def test_failed_skip_after_drag_burst_restores_last_confirmed_resource(self):
        s = create(episode(80), episode(40, track=1), intro=Clip("in", RATE))
        initial = s.timeline
        s.start(1, **clock(0))
        s.observe(1, 6 * RATE, **clock(6))
        for target in range(40):
            s.seek(target * RATE)
        s.skip()
        s.pause(s.generation)
        self.assertIs(s.timeline, initial)
        self.assertEqual(s.position, 6 * RATE)
        self.assertEqual(s.checkpoint, Cursor(0, 0, 0, 5 * RATE))
        self.assertEqual(s.heard, 5 * RATE)

    def test_clock_and_budget_validation(self):
        s = create(episode(80))
        with self.assertRaises(ValueError):
            s.start(1, now=NOW.replace(tzinfo=None), monotonic_ns=0)
        s.start(1, **clock(0))
        for invalid in (-1, 1.5, True, None):
            with self.assertRaises(ValueError):
                s.observe(1, invalid, **clock(1))
        with self.assertRaises(ValueError):
            s.totals({"date": "2020-01-01"}, {})
        with self.assertRaises(ValueError):
            s.totals({"date": NOW.date().isoformat(), "remaining_seconds": 10}, {})

    def test_real_prompt_boundary_survives_nanosecond_clock_conversion(self):
        for intro in (237961, 189522):
            s = create(episode(60), intro=Clip("cue", intro))
            s.start(1, **clock(0))
            s.observe(1, intro + RATE * 4, **clock(intro / RATE + 4))
            s.pause(1)
            self.assertEqual(s.heard, RATE * 4)
            self.assertEqual(s.checkpoint.frame, RATE * 4)
