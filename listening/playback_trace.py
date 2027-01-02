"""Short, read-only playback traces. Never part of a checkpoint or a control decision."""

import asyncio
from collections import deque
import logging
import math

from cuckoocue.audio_engine.mp3 import RATE

from .eventlog import LOGGER, log_event, opaque_id


def reported_number(value):
    if type(value) in (int, float) and -1e12 < value < 1e12 and math.isfinite(value):
        return round(value, 3)
    return None


def _format(raw):
    if not isinstance(raw, dict) or not raw:
        return None
    result = {key: reported_number(raw.get(key)) for key in ("sample_rate", "channels", "bit_depth", "bit_rate")}
    for key in ("content_type", "codec_type"):
        value = raw.get(key)
        if value in ("mp3", "aac", "flac", "alac", "ogg", "opus", "vorbis", "wav", "aiff", "m4a",
                     "pcm", "s16le", "s24le", "s32le", "f32le", "f64le", "s16be", "s24be", "s32be"):
            result[key] = value
    return result


def _audio(raw):
    # Keep the allowlist at the logging boundary even for custom playback adapters.
    raw = raw if isinstance(raw, dict) else {}
    flow = raw.get("flow")
    return {"flow": flow if type(flow) is bool else None,
            "source": _format(raw.get("source")), "pcm": _format(raw.get("pcm")),
            "processing_speed": reported_number(raw.get("processing_speed")),
            "output": _format(raw.get("output"))}


def _state(value):
    return value if value in ("playing", "paused", "idle", "buffering", "stopped") else None


class PlaybackTrace:
    """Keep one bounded window for the engine's sole owned output."""

    def __init__(self, clock, read_player):
        self.clock = clock
        self.read_player = read_player
        self.key = None
        self.samples = deque(maxlen=24)
        self.until = -math.inf
        self.last_sample = -math.inf
        self.task = None
        self.closed = False
        self.next_probe = -math.inf
        self._reset_clocks()

    def _reset_clocks(self):
        self.epoch = object()
        self.previous = {}
        self.player = None
        self.fast_intervals = 0
        self.processing_fast = False

    def _bind(self, active):
        # A redirect can replace the virtual queue item within the same session.
        attempt = active.get("start_attempt_id") if active.get("virtual_audio") else None
        key = (active["plan_id"], active["session_id"], active.get("player_id"), attempt)
        if self.key != key:
            self.key = key
            self.context = dict(plan_id=key[0], session_id=key[1], player_id=opaque_id(key[2]))
            if attempt:
                self.context["start_attempt_id"] = attempt
            self.first_body = self.first_queue = None
            self.terminal_seen = self.end_report_seen = False
            self.last_summary = -math.inf
            self.samples.clear()
            self.last_sample = self.until = -math.inf
            self.item = None
            self.next_probe = -math.inf
            self._reset_clocks()

    def _take(self, now):
        before = [sample for at, sample in self.samples if now - 15 <= at <= now]
        self.samples.clear()
        return before

    def audio_sample(self, active, run, queue, now, mono, previous_heard, *, final=False):
        """Observe the already-accounted stream. Never probe MA or move a clock."""
        if self.closed or not LOGGER.isEnabledFor(logging.INFO):
            return
        self._bind(active)
        model = run.model
        phase = run.phase
        if self.first_queue is None:
            self.first_queue = self.last_summary = mono
        first_body = (self.first_body is None and phase in ("body", "fade")
                      and queue.get("state") == "playing" and not queue.get("ended"))
        if first_body:
            self.first_body = (mono, model.heard)
        summary = mono - self.last_summary >= 60
        terminal = ((model.ended and not self.terminal_seen)
                    or (queue.get("ended") and not self.end_report_seen))
        self.terminal_seen = model.ended
        self.end_report_seen = self.end_report_seen or bool(queue.get("ended"))
        if not (first_body or final or terminal or summary) and mono - self.last_sample < .9:
            return
        self.last_sample = mono
        reading = self._reading("queue", queue, mono, _state(queue.get("state")))
        reading["local_sample_time"] = reported_number(queue.get("local_sample_time"))
        reading["ended"] = bool(queue.get("ended"))
        sample = dict(monotonic=round(mono, 3), observed_at=round(now.timestamp(), 3),
                      queue=reading, phase=phase, remaining_frames=model.timeline.frames - model.position,
                      stream_seconds=round((model.position - run.offset) / RATE, 3),
                      intro_seconds=round(max(0, model.timeline.body_start - run.offset) / RATE, 3),
                      body_seconds=round(model.timeline.body_elapsed(model.position) / RATE, 3),
                      credited_seconds=round((model.heard - previous_heard) / RATE, 3),
                      heard_seconds=round(model.heard / RATE, 3))
        if reading["seconds"] is not None:
            sample["reported_lead"] = round(reading["seconds"] - sample["stream_seconds"], 3)
        if self.first_body is not None and model.position < model.timeline.body_end:
            at, heard = self.first_body
            elapsed, growth = mono - at, (model.heard - heard) / RATE
            sample.update(since_body_sample=round(elapsed, 3), body_growth=round(growth, 3),
                          gap_seconds=round(elapsed - growth, 3))
        if summary:
            self.last_summary = mono
        if final or terminal or first_body or summary or mono <= max(self.until, self.first_queue + 30):
            log_event("audio.clock", **self.context, **sample, final_sample=final,
                      first_body_sample=first_body)
        else:
            self.samples.append((mono, sample))

    def pause(self, active):
        """Attach the pre-pause history to the existing session event."""
        self._bind(active)
        # A virtual stream still has a final accounting read before the MA pause.
        # Retain its preceding reading to detect a repeated timestamp. The next
        # stream's start_attempt_id resets the clocks even within one session.
        if not active.get("virtual_audio"):
            self._reset_clocks()
        self.until = -math.inf
        return self._take(self.clock())

    def export_recent(self):
        if self.samples:
            now = self.clock()
            before = self._take(now)
            if before:
                log_event("playback.trace", **self.context, trigger="export",
                          monotonic=round(now, 3), before=before, follow_seconds=0)

    def trigger(self, active, reason):
        if not LOGGER.isEnabledFor(logging.INFO):
            return
        self._bind(active)
        now = self.clock()
        if reason in ("resume", "seek", "seek_confirmed", "reconnected"):
            self._reset_clocks()
            self.last_sample = -math.inf
        # Overlapping triggers extend the window without replaying already logged samples.
        before = self._take(now)
        self.until = now + 30
        log_event("playback.trace", **self.context, trigger=reason, monotonic=round(now, 3),
                  before=before, follow_seconds=30)

    def _reading(self, source, raw, now, state):
        seconds = reported_number(raw.get("elapsed_time"))
        updated = reported_number(raw.get("elapsed_time_last_updated"))
        data = dict(seconds=seconds, reported_at=updated, state=state)
        if seconds is None or state != "playing":
            self.previous.pop(source, None)
            return data

        last = self.previous.get(source)
        if last is not None and 0 < now - last[0] <= 30:
            prior_time, prior_seconds, prior_update = last
            # MA may return the same observation for several consecutive polls.
            # Keep the original baseline until a fresh report arrives.
            if updated is not None and prior_update is not None:
                if updated <= prior_update:
                    data["cached" if updated == prior_update else "out_of_order"] = True
                    return data
                elapsed = round(updated - prior_update, 3)
                if 0.25 <= elapsed <= 30:
                    data.update(interval=elapsed, interval_source="reported_at")
            elif updated is None and prior_update is None:
                elapsed = now - prior_time
                if 0.25 <= elapsed <= 10:
                    data.update(interval=round(elapsed, 3), interval_source="monotonic")
            if "interval" in data:
                data["rate"] = round((seconds - prior_seconds) / elapsed, 3)
        self.previous[source] = (now, seconds, updated)
        return data

    async def _probe(self, player_id, epoch):
        # A slow or failed player status call must never block a playback command.
        started = self.clock()
        try:
            async with asyncio.timeout(1.5):
                raw = await self.read_player(player_id)
            if epoch is not self.epoch or self.closed:
                return
            now = self.clock()
            if (not isinstance(raw, dict) or not raw.get("available", True)
                    or raw.get("player_id", player_id) != player_id):
                raise ValueError
            state = _state(raw.get("playback_state", raw.get("state")))
            data = self._reading("player", raw, now, state)
        except Exception as exc:
            if epoch is not self.epoch or self.closed:
                return
            now = self.clock()
            self.previous.pop("player", None)
            data = {"status": "timeout" if isinstance(exc, TimeoutError) else "unavailable"}
        self.player = (now, dict(data, latency=round(now-started, 3)))
        # Require two different fast intervals, not two polls of the same cached reply.
        if not data.get("cached") and not data.get("out_of_order"):
            self.fast_intervals = self.fast_intervals + 1 if data.get("rate", 0) >= 1.5 else 0

    def observe(self, active, index, queue, audio):
        if self.closed or not LOGGER.isEnabledFor(logging.INFO):
            return
        self._bind(active)
        now = self.clock()
        item = (active.get("round_index"), index, active["identifiers"][index])
        if item != self.item:
            self.item = item
            self._reset_clocks()
            self.last_sample = -math.inf
        if now - self.last_sample < 0.9:
            return
        self.last_sample = now
        state = _state(queue.get("state"))
        pending = bool(active.get("seek_pending") or active.get("availability_wait"))
        data = self._reading("queue", queue, now, None if pending else state)
        data.update(state=state, speed=reported_number(queue.get("playback_speed")), pending=pending)
        player = None
        if self.player and 0 <= now - self.player[0] <= 5:
            player = dict(self.player[1], age=round(now-self.player[0], 3))
        audio = _audio(audio)
        sample = dict(monotonic=round(now, 3), queue_index=index, round_index=item[0],
                      queue_item_id=opaque_id(item[2]),
                      queue=data, player=player, audio=audio)
        if now <= self.until:
            log_event("playback.trace_sample", **self.context, **sample)
        else:
            self.samples.append((now, sample))
            while self.samples and self.samples[0][0] < now - 15:
                self.samples.popleft()
        if not pending and state == "playing":
            fast = audio["processing_speed"] not in (None, 1)
            if fast and not self.processing_fast and data["speed"] in (None, 1):
                self.trigger(active, "processing_speed_changed")
            self.processing_fast = fast
            if player and self.fast_intervals == 2:
                self.trigger(active, "player_clock_fast")
                self.fast_intervals += 1
        if (not pending and state == "playing" and self.read_player and self.key[2]
                and now >= self.next_probe and (self.task is None or self.task.done())):
            self.next_probe = now + 3
            self.task = asyncio.create_task(self._probe(self.key[2], self.epoch))

    async def close(self):
        self.closed = True
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
