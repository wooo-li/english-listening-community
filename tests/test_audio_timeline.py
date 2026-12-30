"""PCM frame boundaries, with a deliberately small rate for exhaustive checks."""

from dataclasses import FrozenInstanceError
import unittest

from cuckoocue.audio_engine.timeline import Clip, Point, Timeline


class TimelineTests(unittest.TestCase):
    def test_half_open_mapping_including_repeats_and_partial_cues(self):
        timeline = Timeline((Clip("a", 3, 10), Clip("a", 2), Clip("b", 1, 12)), rate=4,
                            intro=Clip("in", 2, 1), outro=Clip("out", 2, 3))
        expected = [
            Point("intro", 0, "in", 1), Point("intro", 0, "in", 2),
            Point("body", 0, "a", 10), Point("body", 0, "a", 11), Point("body", 0, "a", 12),
            Point("body", 1, "a", 0), Point("body", 1, "a", 1), Point("body", 2, "b", 12),
            Point("outro", 0, "out", 3), Point("outro", 0, "out", 4),
        ]
        self.assertEqual([timeline.locate(f) for f in range(timeline.frames)], expected)
        for start in range(timeline.frames + 1):
            for end in range(start, timeline.frames + 1):
                count = sum(p.part == "body" for p in expected[start:end])
                self.assertEqual(timeline.body_elapsed(end) - timeline.body_elapsed(start), count)

    def test_fade_crosses_episode_boundary_without_touching_cues(self):
        rate = 44100
        timeline = Timeline((Clip("a", 18*rate), Clip("b", 2*rate)), rate,
                            intro=Clip("en-start", 237961), outro=Clip("en-end", 229995))
        self.assertEqual(timeline.frames, 1349956)
        self.assertEqual(timeline.gain(0), 1)
        self.assertEqual(timeline.gain(timeline.body_end), 1)
        self.assertEqual(timeline.gain(timeline.frames - 1), 1)
        for frame in range(20*rate):
            expected = min(1, frame / (3*rate), (20*rate - frame) / (3*rate))
            if timeline.gain(timeline.body_start + frame) != expected:
                self.fail(f"Incorrect gain at body frame {frame}")

    def test_short_body_reaches_full_gain(self):
        for duration in range(1, 65):
            stream = Timeline((Clip("x", duration),), 10)
            gains = [stream.gain(f) for f in range(duration)]
            self.assertEqual(max(gains), 1.0)
            self.assertEqual(stream.fade_frames, min(30, duration // 2))
            self.assertTrue(all(0 <= g <= 1 for g in gains))

    def test_invalid_ranges_and_mutation(self):
        for value in (-1, True, 0, 0.5, float("inf")):
            with self.assertRaises(ValueError):
                Clip("x", value)
        with self.assertRaises(ValueError):
            Clip("x", 1, -1)
        with self.assertRaises(ValueError):
            Timeline((), 1)
        timeline = Timeline((Clip("x", 4),), 1)
        with self.assertRaises(FrozenInstanceError):
            timeline.body[0].offset = 2
        for value in (-1, 4, 5, 1.1):
            for method in (timeline.gain, timeline.locate):
                with self.assertRaises(ValueError):
                    method(value)
        self.assertEqual(timeline.body_elapsed(4), 4)
        with self.assertRaises(ValueError):
            timeline.body_elapsed(5)
