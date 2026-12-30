"""Immutable mapping between a virtual stream and its source PCM frames."""

from bisect import bisect_right
from dataclasses import dataclass, field
from itertools import accumulate
from typing import Literal


def _frames(value: int) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("Expected a non-negative integer frame count.")
    return value


@dataclass(frozen=True, slots=True)
class Clip:
    """A half-open range in one source, at the timeline's output sample rate."""

    source: str
    frames: int
    offset: int = 0

    def __post_init__(self):
        if not self.source or not _frames(self.frames):
            raise ValueError("A clip needs a source and at least one frame.")
        _frames(self.offset)


@dataclass(frozen=True, slots=True)
class Point:
    part: Literal["intro", "body", "outro"]
    index: int  # Occurrence within this part, even for identical source IDs.
    source: str
    frame: int  # Absolute offset within the source.


@dataclass(frozen=True, slots=True)
class Timeline:
    body: tuple[Clip, ...]
    rate: int
    intro: Clip | None = None
    outro: Clip | None = None
    _ends: tuple[int, ...] = field(init=False, repr=False)

    def __post_init__(self):
        if not _frames(self.rate) or not self.body or not isinstance(self.body, tuple):
            raise ValueError("Expected a positive sample rate and a non-empty tuple of clips.")
        object.__setattr__(self, "_ends", tuple(accumulate(c.frames for c in self.body)))

    @property
    def body_start(self) -> int:
        return self.intro.frames if self.intro else 0

    @property
    def body_end(self) -> int:
        return self.body_start + self._ends[-1]

    @property
    def frames(self) -> int:
        return self.body_end + (self.outro.frames if self.outro else 0)

    @property
    def fade_frames(self) -> int:
        # Short sessions reach full gain at the midpoint. A single frame stays audible.
        return min(3 * self.rate, self._ends[-1] // 2)

    @property
    def fade_start(self) -> int:
        return self.body_end - self.fade_frames

    def body_elapsed(self, boundary: int) -> int:
        """Number of body frames in [0, boundary), including at EOF."""
        if _frames(boundary) > self.frames:
            raise ValueError("Position beyond the stream.")
        return max(0, min(boundary, self.body_end) - self.body_start)

    def locate(self, frame: int) -> Point:
        """Map a playable stream frame. EOF is a boundary, never a sample."""
        if _frames(frame) >= self.frames:
            raise ValueError("No playable frame at this position.")
        if frame < self.body_start:
            return Point("intro", 0, self.intro.source, self.intro.offset + frame)
        if frame >= self.body_end:
            return Point("outro", 0, self.outro.source, self.outro.offset + frame - self.body_end)
        relative = frame - self.body_start
        index = bisect_right(self._ends, relative)
        clip = self.body[index]
        start = self._ends[index - 1] if index else 0
        return Point("body", index, clip.source, clip.offset + relative - start)

    def gain(self, frame: int) -> float:
        """Reference linear envelope for a renderer. Cues are always at unity."""
        if _frames(frame) >= self.frames:
            raise ValueError("No playable frame at this position.")
        if not self.body_start <= frame < self.body_end or not self.fade_frames:
            return 1.0
        return min(1.0, min(frame - self.body_start, self.body_end - frame) / self.fade_frames)
