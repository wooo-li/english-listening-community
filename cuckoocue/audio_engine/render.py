"""Bounded PCM reads on a worker thread. This module never advances a session."""

from array import array
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from pathlib import Path
import sys
from threading import Lock

from .mp3 import DecodeError, FRAME_BYTES, MP3, RATE
from .timeline import Timeline


def _envelope(timeline: Timeline, start: int, pcm: bytes) -> bytes:
    """Apply gain *after* slicing, so a seek can reuse an unmodified page."""
    end = start + len(pcm) // FRAME_BYTES
    if not timeline.fade_frames or (start >= timeline.body_start + timeline.fade_frames
                                    and end <= timeline.fade_start):
        return pcm
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    for i in range(0, len(samples), 2):
        gain = timeline.gain(start + i // 2)
        samples[i] = round(samples[i] * gain)
        samples[i + 1] = round(samples[i + 1] * gain)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


class Renderer:
    """One immutable source registry per snapshot, shared across timeline revisions.

    Only caller-approved local files are mapped. An opaque source ID from a
    timeline is never resolved as a filename or URL. Concurrent misses serialize
    to keep at most one probe or decoder in flight per renderer.
    """

    def __init__(self, sources: Mapping[str, Path], *, pages=48, index_bytes=8 * 1024**2):
        if type(pages) is not int or pages < 1 or type(index_bytes) is not int or index_bytes < 1:
            raise ValueError("Invalid audio cache limits.")
        self._sources = dict(sources)
        self._versions = {}
        self._indices = OrderedDict()
        self._pages = OrderedDict()
        self._max_pages = pages
        self._max_index_bytes = index_bytes
        self._lock = Lock()
        self.index_bytes = 0
        self.pcm_bytes = 0

    def _source(self, key: str) -> MP3:
        if key not in self._sources:
            raise DecodeError("Unknown audio source.")
        if key in self._indices:
            source = self._indices[key]
            source.validate()
            self._indices.move_to_end(key)
            return source
        source = MP3(self._sources[key])
        if self._versions.setdefault(key, source.version) != source.version:
            raise DecodeError("Audio changed. Rebuild the timeline.")
        if source.index_bytes > self._max_index_bytes:
            raise DecodeError("MP3 packet index exceeds the cache limit.")
        while self.index_bytes + source.index_bytes > self._max_index_bytes:
            _, old = self._indices.popitem(last=False)
            self.index_bytes -= old.index_bytes
        self._indices[key] = source
        self.index_bytes += source.index_bytes
        return source

    def frames(self, key: str) -> int:
        """Pin source identity and return the decoded length, excluding MP3 padding."""
        with self._lock:
            return self._source(key).frames

    def _page(self, key: str, start: int, clip_end: int) -> bytes:
        with self._lock:
            source = self._source(key)
            if clip_end > source.frames:
                raise DecodeError("Clip extends beyond the source.")
            page = (key, start)
            if page in self._pages:
                self._pages.move_to_end(page)
                return self._pages[page]
            data = source.decode(start, min(RATE, source.frames - start))
            if len(self._pages) >= self._max_pages:
                _, old = self._pages.popitem(last=False)
                self.pcm_bytes -= len(old)
            self._pages[page] = data
            self.pcm_bytes += len(data)
            return data

    def chunks(self, timeline: Timeline, start: int, stop: int) -> Iterator[bytes]:
        """Yield [start, stop) in stream order, in blocks of at most one second."""
        if (timeline.rate != RATE or type(start) is not int or type(stop) is not int
                or not 0 <= start <= stop <= timeline.frames):
            raise ValueError("Unsupported rate or stream range.")
        while start < stop:
            point = timeline.locate(start)
            if point.part == "body":
                clip = timeline.body[point.index]
            else:
                clip = timeline.intro if point.part == "intro" else timeline.outro
            clip_end = clip.offset + clip.frames
            offset = point.frame % RATE
            page = self._page(point.source, point.frame - offset, clip_end)
            count = min(stop - start, clip_end - point.frame, RATE - offset)
            data = page[offset * FRAME_BYTES:(offset + count) * FRAME_BYTES]
            yield _envelope(timeline, start, data) if point.part == "body" else data
            start += count
