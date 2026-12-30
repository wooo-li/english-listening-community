"""Local MP3 random access. No playback, decoded files or implicit network sources."""

from array import array
from dataclasses import dataclass
from math import gcd
from pathlib import Path
import stat
import subprocess
from threading import Timer

from .bundled import command as audio_command


RATE = 44100
FRAME_BYTES = 4  # Interleaved signed 16-bit little-endian stereo.
_PREROLL = 16  # Prime the Layer III bit reservoir and synthesis filter.
_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_MAX_PACKETS = 1_000_000


class DecodeError(Exception):
    """The coordinator must not substitute silence for unconfirmed content."""


def _version(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise DecodeError("Expected a regular audio file.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _ceil(n, d):
    return (n + d - 1) // d


@dataclass(frozen=True, slots=True)
class _Index:
    offsets: array  # Packet starts, plus one end sentinel.
    rate: int
    packet: int
    skip: int
    samples: int

    @classmethod
    def parse(cls, lines):
        offsets = array("Q")
        end = duration = skip = padding = 0
        stream = None
        for line in lines:
            kind, *parts = line.strip().split(b"|")
            # FFprobe versions differ in the prefix for packet side data.
            fields = {k.rsplit(b":", 1)[-1]: v for k, _, v in
                      (part.partition(b"=") for part in parts)}
            if kind == b"stream":
                stream = fields
            if kind != b"packet":
                continue
            pos, size, ticks = (int(fields[key]) for key in (b"pos", b"size", b"duration"))
            if (len(offsets) >= _MAX_PACKETS or pos < 0 or not 0 < size <= 2048
                    or ticks <= 0 or (offsets and (pos != end or ticks != duration))):
                raise DecodeError("Unsupported or discontinuous MP3 packet sequence.")
            offsets.append(pos)
            end, duration = pos + size, ticks
            skip += int(fields.get(b"skip_samples", 0))
            padding += int(fields.get(b"discard_padding", 0))
        if (not offsets or not stream or stream[b"codec_name"] != b"mp3"
                or int(stream[b"channels"]) not in (1, 2)):
            raise DecodeError("Expected a mono or stereo MP3 stream.")
        rate = int(stream[b"sample_rate"])
        num, den = map(int, stream[b"time_base"].split(b"/"))
        packet, remainder = divmod(duration * num * rate, den)
        samples = len(offsets) * packet - skip - padding
        if (rate not in (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000)
                or remainder or packet not in (576, 1152)
                or min(skip, padding) < 0 or samples <= 0):
            raise DecodeError("Invalid MP3 sample counts.")
        offsets.append(end)
        return cls(offsets, rate, packet, skip, samples)


def _probe(path, timeout):
    command = [audio_command("ffprobe"), "-v", "error", "-protocol_whitelist", "file", "-f", "mp3",
               "-select_streams", "a:0", "-show_packets", "-show_entries",
               "packet=pos,size,duration:packet_side_data=skip_samples,discard_padding:"
               "stream=codec_name,sample_rate,channels,time_base", "-of", "compact", str(path)]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=_FLAGS) as process:
        timer = Timer(timeout, process.kill)
        timer.start()
        try:
            index = _Index.parse(process.stdout)
            if process.wait():
                raise DecodeError("MP3 index scan failed or timed out.")
            return index
        finally:
            timer.cancel()
            timer.join()
            if process.poll() is None:
                process.kill()


class MP3:
    """Read-only snapshot. Build once off the event loop, reuse across seeks."""

    def __init__(self, path: Path, *, probe_timeout=60, decode_timeout=10):
        self._decode_timeout = decode_timeout
        try:
            self.path = Path(path).resolve(strict=True)
            self.version = _version(self.path)
            self._index = _probe(self.path, probe_timeout)
            if self._index.offsets[-1] > self.version[2]:
                raise DecodeError("Truncated MP3.")
            self.validate()
            self.frames = self._index.samples
            if self._index.rate != RATE:
                # Resampler flushing can differ by a frame from the arithmetic
                # ceiling. Measure only the final window before advertising EOF.
                estimate = _ceil(self._index.samples * RATE, self._index.rate)
                start = max(0, estimate - RATE // 8)
                tail = self._window(start, estimate + 1)
                self.frames = start + len(tail) // FRAME_BYTES
                if not tail or len(tail) % FRAME_BYTES or abs(self.frames - estimate) > 1:
                    raise DecodeError("Unexpected resampled MP3 length.")
        except (OSError, ValueError, KeyError, OverflowError, ZeroDivisionError) as exc:
            raise DecodeError("Cannot index MP3. Check the file and FFprobe.") from exc

    @property
    def index_bytes(self):
        return len(self._index.offsets) * self._index.offsets.itemsize

    def validate(self):
        try:
            if _version(self.path) != self.version:
                raise DecodeError("Audio changed. Rebuild the timeline.")
        except OSError as exc:
            raise DecodeError("Audio is no longer available.") from exc

    def decode(self, start: int, count: int) -> bytes:
        """Read at most one second. Align the resampler to the original sample grid."""
        if (type(start) is not int or type(count) is not int or start < 0
                or not 0 < count <= RATE or start + count > self.frames):
            raise ValueError("Invalid MP3 read range.")
        self.validate()
        pcm = self._window(start, start + count)
        if len(pcm) != count * FRAME_BYTES:
            raise DecodeError("MP3 decoder returned an incomplete range.")
        return pcm

    def _window(self, start, end):
        idx = self._index
        target = start * idx.rate // RATE
        first = max(0, (target + idx.skip) // idx.packet - _PREROLL)
        # Preserve resampler phase even after seeking into a 48 kHz recording.
        period = idx.rate // gcd(idx.rate, RATE)
        origin = first * idx.packet - idx.skip
        aligned = _ceil(max(0, origin), period) * period
        drop = start - aligned * RATE // idx.rate
        # Keep the resampler's right-hand context, but exclude encoder padding.
        stop = min(idx.samples, _ceil(end * idx.rate, RATE) + 128)
        last = min(len(idx.offsets) - 1, max(first + 3, _ceil(stop + idx.skip, idx.packet)))
        size = idx.offsets[last] - idx.offsets[first]
        filters = (f"atrim=start_sample={aligned-origin}:end_sample={stop-origin},"
                   f"asetpts=N/SR/TB,aresample={RATE},atrim=start_sample={drop}:end_sample={drop+end-start}")
        command = [audio_command("ffmpeg"), "-v", "error", "-nostdin", "-protocol_whitelist", "pipe",
                   "-f", "mp3", "-i", "pipe:0", "-map", "0:a:0", "-af", filters,
                   "-ac", "2", "-f", "s16le", "pipe:1"]
        try:
            with self.path.open("rb") as source:
                source.seek(idx.offsets[first])
                packets = source.read(size)
            if len(packets) != size:
                raise DecodeError("Short read from MP3.")
            result = subprocess.run(command, input=packets, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=self._decode_timeout, check=True,
                                    creationflags=_FLAGS)
        except (OSError, subprocess.SubprocessError) as exc:
            raise DecodeError("Cannot decode MP3. Check the file and FFmpeg.") from exc
        self.validate()
        return result.stdout
