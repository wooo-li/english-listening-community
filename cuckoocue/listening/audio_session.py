"""Listening rules for a frame-addressable resource, independent of any player.

The coordinator supplies ordered occurrences, confirmed output positions and clocks.
A generation belongs to one session. Transport IDs must also match that session.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from cuckoocue.audio_engine.timeline import Clip, Timeline

from .sessions import apply_charge


@dataclass(frozen=True, slots=True)
class Occurrence:
    clip: Clip
    round_index: int
    track_index: int
    repeat_index: int

    @classmethod
    def from_batch(cls, entries, round_index, source_frames):
        """Preserve prepare_batch order. Decoded lengths take priority over rounded metadata."""
        return tuple(cls(Clip(e["uri"], source_frames[e["uri"]]), round_index,
                         e["track_index"], e["repeat_index"]) for e in entries)


@dataclass(frozen=True, slots=True)
class Cursor:
    """A serializable source position. Indices refer to the frozen playlist."""

    round_index: int
    track_index: int
    repeat_index: int
    frame: int


def _midnight_ns(wall: datetime) -> int:
    midnight = datetime.combine(wall.date() + timedelta(days=1), time.min, wall.tzinfo)
    # UTC elapsed time, including when the local clock repeats an hour.
    return (midnight.astimezone(UTC) - wall.astimezone(UTC)) // timedelta(microseconds=1) * 1000


class AudioSession:
    """One dated budget, possibly spanning several seek/skip resources.

    Supply enough occurrences for the remaining budget, or mark a known plan end.
    A partial batch must never signal plan completion.
    """

    def __init__(self, occurrences: tuple[Occurrence, ...], *, rate: int, budget: int,
                 day: date, plan_end: bool, intro: Clip | None = None, outro: Clip | None = None,
                 complete: Clip | None = None, start: Cursor | None = None):
        self._items = tuple(occurrences)
        if not self._items or type(budget) is not int or budget <= 0:
            raise ValueError("Expected occurrences and a positive frame budget.")
        self._plan_end = plan_end
        self._rate = rate
        self._budget = budget
        self._day = day
        self._outro = outro
        self._complete = complete
        self.heard = 0
        self.generation = 0
        self._fallback = None
        self._playing = False
        self.expired = False
        index, frame = 0, self._items[0].clip.offset
        if start is not None:
            index = next((i for i, item in enumerate(self._items)
                          if (item.round_index, item.track_index, item.repeat_index)
                          == (start.round_index, start.track_index, start.repeat_index)), -1)
            if index < 0:
                raise ValueError("Unknown occurrence in saved position.")
            frame = start.frame
        self._replace(index, frame, intro)

    def _replace(self, index: int, frame: int, intro: Clip | None = None):
        """Prepare a target. Only a matching playback confirmation commits it."""
        left = self.remaining
        body = []
        for i in range(index, len(self._items)):
            clip = self._items[i].clip
            offset = frame if i == index else clip.offset
            if type(offset) is not int or not clip.offset <= offset < clip.offset + clip.frames:
                raise ValueError("Invalid source position.")
            available = clip.offset + clip.frames - offset
            take = min(available, left)
            body.append(Clip(clip.source, take, offset))
            left -= take
            if not left:
                break
        if left and not self._plan_end:
            raise ValueError("Need more occurrences to cover the listening budget.")
        final = self._plan_end and i == len(self._items) - 1 and take == available
        timeline = Timeline(tuple(body), self._rate, intro, self._complete if final else self._outro)
        if self.generation and self._fallback is None:
            # Keep just the last confirmed resource, even during a burst of seeks.
            self._fallback = (self.timeline, self._first, self._final, self.position, self.checkpoint)
        self.timeline = timeline
        self._final = final
        self._first = index
        self.position = 0
        self._playing = False
        self.generation += 1

    @property
    def remaining(self) -> int:
        return self._budget - self.heard

    @property
    def completed(self) -> bool:
        return self._final and self.position >= self.timeline.body_end

    @property
    def ended(self) -> bool:
        """Keep the resource alive through the last frame of the closing cue."""
        return self.expired or self.position == self.timeline.frames

    @property
    def can_redirect(self) -> bool:
        return not self.ended and self.timeline.body_start <= self.position < self.timeline.fade_start

    def _source(self, position: int) -> tuple[int, int]:
        point = self.timeline.locate(position)
        return self._first + point.index, point.frame

    @property
    def checkpoint(self) -> Cursor | None:
        """Before cutoff save confirmed movement. At a timed cutoff replay the fade."""
        if self._fallback is not None:
            return self._fallback[-1]
        if self.completed:
            return None
        frame = max(self.position, self.timeline.body_start)
        if frame >= self.timeline.body_end:
            frame = min(self.timeline.fade_start, self.timeline.body_end - 1)
        index, offset = self._source(frame)
        item = self._items[index]
        return Cursor(item.round_index, item.track_index, item.repeat_index, offset)

    def seek(self, frame: int):
        if not self.can_redirect:
            raise ValueError("Cannot seek during a cue, fade-out or after stopping.")
        index, _ = self._source(self.position)
        self._replace(index, frame)

    def skip(self):
        if not self.can_redirect:
            raise ValueError("Cannot skip during a cue, fade-out or after stopping.")
        index, _ = self._source(self.position)
        current = self._items[index]
        for i in range(index + 1, len(self._items)):
            item = self._items[i]
            if (item.round_index, item.track_index) != (current.round_index, current.track_index):
                self._replace(i, item.clip.offset)
                return
        raise ValueError("No next track.")

    def start(self, generation: int, *, now: datetime, monotonic_ns: int) -> bool:
        """Arm only on confirmed start/resume, never on a download or play request."""
        if generation != self.generation or self.ended or self._playing:
            return False
        if now.utcoffset() is None:
            raise ValueError("Use a timezone-aware session clock.")
        if now.date() != self._day:
            self.expired = True
            return False
        self._fallback = None
        self._anchor = self.position
        self._started = self._observed = monotonic_ns
        self._wall = now
        self._playing = True
        return True

    def pause(self, generation: int):
        """Freeze at the last confirmed boundary, also on disconnect."""
        # Invalidate a late start acknowledgement even while a seek is loading.
        if generation == self.generation and not self.ended:
            if self._fallback is not None:
                self.timeline, self._first, self._final, self.position, _ = self._fallback
                self._fallback = None
            self._playing = False
            self.generation += 1

    def observe(self, generation: int, boundary: int, *, now: datetime,
                monotonic_ns: int, rendered: int | None = None) -> int:
        """Return newly heard body frames. Both positions are absolute stream boundaries."""
        if (not self._playing or generation != self.generation or self.ended
                or monotonic_ns < self._observed):
            return 0
        if now.utcoffset() is None:
            raise ValueError("Use a timezone-aware session clock.")
        if (type(boundary) is not int or boundary < 0
                or rendered is not None and (type(rendered) is not int or rendered < 0)):
            raise ValueError("Invalid output frame count.")
        # Both monotonic endpoints were rounded to nanoseconds. Recover an exact
        # frame boundary that fell less than one ns short, never a full extra frame.
        elapsed = monotonic_ns - self._started
        allowed = self._anchor + (elapsed * self._rate + self._rate - 1) // 1_000_000_000
        if now.date() != self._day:
            # Unused time while stalled must not fund playback on the following day.
            left = _midnight_ns(self._wall) if now.date() > self._day else 0
            allowed = min(allowed, self.position + left * self._rate // 1_000_000_000)
            self.expired = True
        confirmed = min(boundary, allowed, self.timeline.frames)
        if rendered is not None:
            confirmed = min(confirmed, rendered)
        self._observed, self._wall = monotonic_ns, now
        previous = self.position
        self.position = max(previous, confirmed)
        delta = self.timeline.body_elapsed(self.position) - self.timeline.body_elapsed(previous)
        self.heard += delta
        return delta

    def totals(self, session, daily):
        """Project from the original budget snapshot, so replaying a poll is idempotent."""
        if session["date"] != self._day.isoformat():
            raise ValueError("Incorrect session date.")
        if self._budget > round(session["remaining_seconds"] * self._rate):
            raise ValueError("Expected the original session budget.")
        return apply_charge(session, daily, self.heard / self._rate)
