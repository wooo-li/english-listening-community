"""Translate a single queue item's output clock to the plan's original occurrences."""

import asyncio
import math
from copy import deepcopy
from datetime import date

from cuckoocue.audio_engine.mp3 import RATE, DecodeError
from cuckoocue.audio_engine.render import Renderer
from cuckoocue.audio_engine.timeline import Clip
from cuckoocue.listening.audio_session import AudioSession, Cursor, Occurrence

from .audio_stream import AudioStreams
from .decisions import cue_language


class VirtualAudio:
    """In-memory only. Persist source checkpoints and MA ownership, never the URL."""

    def __init__(self, resolve, origin, cues, refresh=None):
        self.resolve = resolve
        self.origin = origin
        self.cues = cues
        self.refresh = refresh
        self.streams = AudioStreams()
        self.run = None
        self._key = None
        self._renderer = None
        self._paths = {}

    def _build(self, entries, progress, session, daily, opening, position):
        config = session["config"]
        lang = cue_language(config)
        if lang not in (None, "zh", "en"):
            raise DecodeError("Unsupported language.")
        sources = {}
        for item in entries:
            key = item["uri"]
            if key in sources:
                continue
            try:
                path = self.resolve(item.get("audio_uri") or key)
            except (OSError, ValueError):
                break
            if path.suffix.lower() != ".mp3":
                break
            sources[key] = path
        if lang:
            for name in ("start", "end", "complete"):
                sources[name] = self.cues / f"{lang}-{name}.mp3"
        # Source keys remain opaque. A changed file invalidates the whole snapshot.
        key = (session["id"], lang, progress["round_index"])
        if key != self._key or not all(self._paths.get(k) == v for k, v in sources.items()):
            self._renderer = Renderer(sources)
            self._key, self._paths = key, sources
        reader = self._renderer

        def cue(name):
            if lang:
                return Clip(name, reader.frames(name))
            return None

        budget = round(session["remaining_seconds"] * RATE)
        start = round(position * RATE)
        needed = budget + start
        lengths = {}
        for index, entry in enumerate(entries):
            uri = entry["uri"]
            if uri not in sources:
                raise DecodeError("Unsupported source in playback window.")
            if uri not in lengths:
                lengths[uri] = reader.frames(uri)
            needed -= lengths[uri]
            if needed <= 0:
                break
        batch = entries[: index + 1]
        last = batch[-1]
        rnd = progress["round_index"]
        final = (
            last["track_index"] + 1 == len(progress["snapshot"])
            and last["repeat_index"] + 1 == config["track_repeats"]
            and rnd + 1 == config["group_rounds"]
        )
        items = Occurrence.from_batch(batch, rnd, lengths)
        cursor = Cursor(rnd, items[0].track_index, items[0].repeat_index, start)
        model = AudioSession(
            items,
            rate=RATE,
            budget=budget,
            day=date.fromisoformat(session["date"]),
            plan_end=final,
            intro=cue("start") if opening else None,
            outro=cue("end"),
            complete=cue("complete"),
            start=cursor,
        )
        # Fail before touching the queue if even the first body block cannot decode.
        next(reader.chunks(model.timeline, model.timeline.body_start, model.timeline.body_start + 1))
        return Run(model, reader, session, daily, batch)

    async def prepare(self, entries, progress, session, daily, opening, position):
        origin = self.origin()
        if not origin:
            raise DecodeError("No player callback address.")
        run = self.run
        if run and not opening and run.matches(session, progress, position):
            await asyncio.to_thread(run.reader.frames, run.model.timeline.locate(run.model.position).source)
            run.offset = run.model.position
            run.started = False
        else:
            if self.refresh and any(
                "audio_uri" not in e and e["uri"].startswith("library://") for e in entries
            ):
                # Older snapshots have only MA library IDs. Resolve exact IDs without
                # replacing the snapshot's order, repeat numbers or names.
                current = await self.refresh(session["config"]["playlist_uri"])
                paths = {e["uri"]: e.get("audio_uri") for e in current}
                entries = [dict(e, audio_uri=e.get("audio_uri") or paths.get(e["uri"])) for e in entries]
            run = await asyncio.to_thread(self._build, entries, progress, session, daily, opening, position)
        uri = self.streams.publish(origin, run.reader, run.model.timeline, run.offset)
        self.run = run
        return uri

    def stop(self, *, retain=False):
        self.streams.revoke()
        if self.run and retain:
            self.run.model.pause(self.run.model.generation)
        else:
            self.run = None


class Run:
    def __init__(self, model, reader, session, daily, entries):
        self.model, self.reader = model, reader
        self.session, self.daily = deepcopy(session), deepcopy(daily)
        self.entries = entries
        self.offset = 0
        self.started = False

    def matches(self, session, progress, position):
        saved = self.model.checkpoint
        return (
            not self.model.ended
            and self.session["id"] == session["id"]
            and saved
            and saved
            == Cursor(
                progress["round_index"],
                progress["track_index"],
                progress["repeat_index"],
                round(position * RATE),
            )
            and not progress.get("seek_position_override")
        )

    @property
    def phase(self):
        stream = self.model.timeline
        if not self.started:
            return "preparing"
        if self.model.position < stream.body_start:
            return "intro"
        if self.model.position >= stream.body_end:
            return "outro"
        return "fade" if self.model.position >= stream.fade_start else "body"

    def observe(self, state, active, queue, now, mono):
        model = self.model
        stream = model.timeline
        if queue.get("state") == "buffering" and not queue.get("ended"):
            if self.started:
                model.pause(model.generation)
                self.started = False
            active["account_observed"] = mono
            return
        try:
            elapsed = float(queue.get("elapsed_time") or 0)
        except (TypeError, ValueError, OverflowError):
            return
        if not math.isfinite(elapsed) or elapsed < 0 or elapsed > stream.frames / RATE + 5:
            return
        if not self.started:
            if queue.get("state") != "playing" or queue.get("ended"):
                return
            anchor = max(
                active["account_observed"], mono - max(0, elapsed - (model.position - self.offset) / RATE)
            )
            self.started = model.start(model.generation, now=now, monotonic_ns=round(anchor * 1e9))
        boundary = self.offset + round(elapsed * RATE)
        # A terminal queue report may reset its position to zero. Require a
        # previously confirmed near-end position, never just a prefetch or EOF.
        if queue.get("ended") and model.position > self.offset and stream.frames - model.position <= 2 * RATE:
            boundary = stream.frames
        model.observe(model.generation, boundary, now=now, monotonic_ns=round(mono * 1e9))
        remaining, changes = model.totals(self.session, self.daily)
        state["daily"].update(changes)
        progress = state["progress"]
        if model.completed or not model.remaining:
            remaining = 0.0
        state["session"]["remaining_seconds"] = progress["session_remaining"] = remaining
        saved = model.checkpoint
        if saved is not None:
            track = progress["snapshot"][saved.track_index]
            progress.update(
                track_index=saved.track_index,
                repeat_index=saved.repeat_index,
                track_name=track["name"],
                position=saved.frame / RATE,
            )
        else:
            last = self.entries[-1]
            progress.update(
                track_index=last["track_index"],
                repeat_index=last["repeat_index"],
                track_name=last["name"],
                position=last["duration"],
            )
        active.update(
            account_position=progress["position"],
            last_position=progress["position"],
            account_observed=mono,
            account_wall=now,
        )
