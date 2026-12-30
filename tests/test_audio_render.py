"""Timeline rendering, cache bounds, source invalidation and MP3 seek regressions."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cuckoocue.audio_engine.mp3 import DecodeError, MP3, RATE, _Index
from cuckoocue.audio_engine.render import Renderer
from cuckoocue.audio_engine.timeline import Clip, Timeline


class FakeMP3:
    versions = {}
    reads = []

    def __init__(self, name):
        self.name = name
        self.version = self.versions.get(name, 0)
        self.frames = RATE * 20 + 7
        self.index_bytes = 64

    def validate(self):
        if self.version != self.versions.get(self.name, 0):
            raise DecodeError("Changed")

    def decode(self, start, count):
        self.reads.append((self.name, start, count))
        return struct.pack("<hh", 12000, -12000) * count


class RenderTests(unittest.TestCase):
    def setUp(self):
        FakeMP3.reads.clear()
        FakeMP3.versions.clear()
        self.enterContext(patch("cuckoocue.audio_engine.render.MP3", FakeMP3))
        self.renderer = Renderer({"a": "a", "b": "b"}, pages=2, index_bytes=64)
        self.timeline = Timeline((Clip("a", 20 * RATE),), RATE)

    def read(self, start, stop, timeline=None):
        return b"".join(self.renderer.chunks(timeline or self.timeline, start, stop))

    def test_lazy_read_eviction_and_final_partial_page(self):
        blocks = self.renderer.chunks(self.timeline, 5 * RATE + 1, 19 * RATE)
        self.assertFalse(FakeMP3.reads)
        self.assertEqual(len(next(blocks)), (RATE - 1) * 4)
        self.assertEqual(FakeMP3.reads, [("a", 5 * RATE, RATE)])
        blocks.close()
        for second in [6, 5, 7, 6]:
            self.read(second * RATE, second * RATE + 1)
        self.assertEqual([s // RATE for _, s, _ in FakeMP3.reads], [5, 6, 7, 6])
        self.assertEqual(self.renderer.pcm_bytes, 2 * RATE * 4)
        self.read(0, 7, Timeline((Clip("a", 7, 20 * RATE),), RATE))
        self.assertEqual(FakeMP3.reads[-1], ("a", 20 * RATE, 7))
        self.assertEqual(self.renderer.pcm_bytes, (RATE + 7) * 4)

    def test_cache_contains_only_dry_pcm(self):
        pos = 10 * RATE
        raw = self.read(pos, pos + 1)
        self.assertEqual(struct.unpack("<hh", raw), (12000, -12000))
        short = Timeline((Clip("a", 11 * RATE),), RATE)
        self.assertEqual(struct.unpack("<hh", self.read(pos, pos + 1, short)), (4000, -4000))
        self.assertEqual(self.read(pos, pos + 1), raw)
        self.assertEqual(len(FakeMP3.reads), 1)

    def test_ranges_cross_cues_and_sources_without_restarting_gain(self):
        timeline = Timeline((Clip("a", 3, RATE - 2), Clip("b", 5)), RATE,
                            intro=Clip("b", 2), outro=Clip("a", 1))
        whole = self.read(0, timeline.frames, timeline)
        self.assertEqual(struct.unpack("<22h", whole)[::2],
                         (12000, 12000, 0, 3000, 6000, 9000, 12000, 9000, 6000, 3000, 12000))
        for start in range(timeline.frames + 1):
            self.assertEqual(self.read(start, timeline.frames, timeline), whole[start * 4:])

    def test_changed_source_refuses_cached_audio_even_after_index_eviction(self):
        self.read(0, 1)
        FakeMP3.versions["a"] = 1
        with self.assertRaises(DecodeError):
            self.read(0, 1)
        self.renderer.frames("b")
        self.assertEqual(self.renderer.index_bytes, 64)
        with self.assertRaises(DecodeError):
            self.read(0, 1)
        self.assertEqual(len(FakeMP3.reads), 1)

    def test_decoder_failure_is_not_cached_as_silence(self):
        with patch.object(FakeMP3, "decode", side_effect=DecodeError("failed")):
            with self.assertRaises(DecodeError):
                self.read(0, 100)
        self.assertEqual(self.renderer.pcm_bytes, 0)
        self.assertEqual(len(self.read(0, 100)), 400)
        self.assertEqual(len(FakeMP3.reads), 1)

    def test_concurrent_readers_share_one_decode(self):
        with ThreadPoolExecutor(4) as pool:
            blocks = list(pool.map(lambda _: self.read(0, 21), range(15)))
        self.assertEqual(len(FakeMP3.reads), 1)
        self.assertEqual(len(set(blocks)), 1)

    def test_bounds_and_unknown_sources(self):
        with self.assertRaises(DecodeError):
            self.renderer.frames("/not-in-registry")
        with self.assertRaises(DecodeError):
            Renderer({"a": "a"}, index_bytes=63).frames("a")
        with self.assertRaises(DecodeError):
            self.read(0, 1, Timeline((Clip("a", 1, RATE * 21),), RATE))
        for start, end in [(-1, 0), (5, 4), (1.2, 3), (0, self.timeline.frames + 1)]:
            with self.assertRaises(ValueError):
                self.read(start, end)
        self.assertEqual(self.read(0, 0), b"")
        self.assertFalse(FakeMP3.reads)


class PacketTests(unittest.TestCase):
    def test_parse_side_data_variants_and_invalid_sequences(self):
        first = b"packet|duration=368640|size=417|pos=50|side_data|skip_samples=1105"
        last = b"packet|duration=368640|size=419|pos=467|side_datum/skip_samples:discard_padding=18"
        end = b"stream|codec_name=mp3|sample_rate=44100|channels=2|time_base=1/14112000"
        idx = _Index.parse([first, last, end])
        self.assertEqual((idx.samples, list(idx.offsets)), (1181, [50, 467, 886]))
        for bad in [last.replace(b"467", b"468"), last.replace(b"419", b"0"),
                    last.replace(b"368640", b"368639"), last.replace(b"18", b"2304")]:
            with self.assertRaises(DecodeError):
                _Index.parse([first, bad, end])

    def test_range_bound_and_short_or_timed_out_decoder(self):
        # The mocked index deliberately contains no MP3 payload.
        index = _Index.parse([b"packet|duration=368640|size=417|pos=0",
                              b"stream|codec_name=mp3|sample_rate=44100|channels=2|time_base=1/14112000"])
        with patch("cuckoocue.audio_engine.mp3._probe", return_value=index):
            audio = MP3(Path(__file__))
        for bounds in [(-1, 10), (0, 0), (0, RATE + 1), (1152, 1)]:
            with self.assertRaises(ValueError):
                audio.decode(*bounds)
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"")):
            with self.assertRaisesRegex(DecodeError, "incomplete"):
                audio.decode(0, 1)
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("ffmpeg", 10)):
            with self.assertRaises(DecodeError):
                audio.decode(0, 1)

    def test_missing_probe_does_not_create_an_empty_source(self):
        with patch("subprocess.Popen", side_effect=FileNotFoundError):
            with self.assertRaises(DecodeError):
                MP3(Path(__file__))


CUES = Path(__file__).resolve().parents[1] / "listening/static/announcements"


def sequential(path):
    return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
                                    "-ar", str(RATE), "-ac", "2", "-f", "s16le", "pipe:1"])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg and FFprobe")
class RealMP3Tests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))

    def test_all_packaged_cues_match_sequential_decode_including_last_frame(self):
        for language in ("en", "zh"):
            for cue in ("start", "end", "complete"):
                path = CUES / f"{language}-{cue}.mp3"
                with self.subTest(name=path.name):
                    audio = MP3(path)
                    reference = sequential(path)
                    self.assertEqual(audio.frames * 4, len(reference))
                    for pos in [0, RATE + 127, audio.frames - 803]:
                        self.assertEqual(audio.decode(pos, 803), reference[4 * pos:4 * (pos + 803)])

    def test_cbr_vbr_121_seconds_and_non_integer_resampling(self):
        for name, rate, options in (("cbr", 44100, ["-b:a", "128k"]),
                                    ("vbr", 44100, ["-q:a", "4"]), ("mono", 48000, ["-ac", "1", "-q:a", "5"])):
            with self.subTest(name=name):
                path = self.directory / (name + ".mp3")
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-stream_loop", "-1",
                                "-i", str(CUES / "en-start.mp3"), "-t", "125", "-ar", str(rate),
                                "-c:a", "libmp3lame", *options, str(path)], check=True)
                reference = sequential(path)
                audio = MP3(path)
                self.assertEqual(audio.frames, len(reference) // 4)
                for pos in [121 * RATE, 3 * RATE + 17, 121 * RATE + 379, audio.frames - RATE]:
                    self.assertEqual(audio.decode(pos, RATE), reference[pos * 4:(pos + RATE) * 4])

    def test_real_file_replaced_deleted_or_not_decodable(self):
        path = self.directory / "sample.mp3"
        shutil.copy(CUES / "en-start.mp3", path)
        renderer = Renderer({"a": path})
        timeline = Timeline((Clip("a", renderer.frames("a")),), RATE)
        self.assertTrue(next(renderer.chunks(timeline, 0, 5)))
        path.write_bytes(b"not audio")
        with self.assertRaises(DecodeError):
            next(renderer.chunks(timeline, 0, 5))
        with self.assertRaises(DecodeError):
            MP3(path)
        path.unlink()
        with self.assertRaises(DecodeError):
            renderer.frames("a")

    def test_actual_prompt_and_cross_track_render_is_identical_after_eviction(self):
        paths = {name: CUES / (name + ".mp3") for name in ("zh-start", "en-complete", "zh-complete", "en-end")}
        renderer = Renderer(paths, pages=2)
        intro, a, b, outro = (Clip(name, renderer.frames(name)) for name in paths)
        timeline = Timeline((a, Clip(b.source, 2 * RATE, 31)), RATE, intro, outro)
        output = b"".join(renderer.chunks(timeline, 0, timeline.frames))
        self.assertEqual(len(output), timeline.frames * 4)
        self.assertEqual(output[:intro.frames * 4], sequential(paths[intro.source]))
        self.assertEqual(output[-outro.frames * 4:], sequential(paths[outro.source]))
        # Check both sides of the transition, using independent sequential samples.
        split = timeline.body_start + a.frames
        raw = sequential(paths[a.source])[-80:] + sequential(paths[b.source])[31 * 4:51 * 4]
        actual = output[(split - 20) * 4:(split + 20) * 4]
        for i, (left, right) in enumerate(struct.iter_unpack("<hh", raw)):
            gain = (2 * RATE + 20 - i) / (3 * RATE)
            self.assertEqual(struct.unpack_from("<hh", actual, 4 * i),
                             (round(left * gain), round(right * gain)))
        self.assertEqual(b"".join(renderer.chunks(timeline, split - 20, split + 20)), actual)
        self.assertLessEqual(renderer.pcm_bytes, 2 * RATE * 4)
