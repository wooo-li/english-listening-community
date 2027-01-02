"""Persistent listening plans; HA and HTTP are thin clients of this engine."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager
import copy
from datetime import date, datetime, timedelta
import json
import math
from pathlib import Path
import re
import time
import uuid
from zoneinfo import ZoneInfo

from cuckoocue.audio_engine.mp3 import DecodeError

from . import bootstrap, decisions, presentation, queries, lifecycle, progress as cursor, recovery, sessions
from .checkpoints import CheckpointStore, CheckpointWriter, queue_snapshot
from .compat import legacy_playback
from .decisions import Pause
from .media_uri import item_matches_uri
from .playback import Playback, PlaybackError
from .playback_transition import PlaybackTransition
from .eventlog import capture_ma_timings, get_log_context, log_event, log_context, opaque_id
from .playback_trace import PlaybackTrace, reported_number
from .managed_outputs import ManagedOutputs

# Keep the original imports available to older integrations and pre-upgrade scripts.
from .plans import (
    ANNOUNCEMENT_DEFAULTS, PLAN_COVER_COUNT, default_plan,
    normalize_session_config, normalize_stored_configs, validate_config,
)
from .schedule import DAYS, calendar_start, consumable_start, due_start, next_start


BATCH_SIZE = 128
# A single MA request may take 60 seconds. Allow for multi-step queue changes.
SLOW_TICK_SECONDS = 5
STALE_TICK_SECONDS = 120
TICK_TIMEOUT_SECONDS = 300
ANNOUNCEMENT_DIR = Path(__file__).parent / "static" / "announcements"
class OutputOffline(PlaybackError):
    """The selected output cannot accept a new playback request."""


def new_progress():
    return cursor.new_progress(uuid.uuid4().hex)


class Engine:
    def __init__(self, store: CheckpointStore, ma=None, player_id: str = "", timezone="UTC", *, now=None, monotonic=None, plan_management=False,
                 playback: Playback | None = None):
        self.store, self.player_id = store, player_id
        self.playback: Playback = playback if playback is not None else legacy_playback(ma)
        self.plan_management = plan_management
        self.timezone = ZoneInfo(timezone)
        if now is not None:
            self._now = now
        if monotonic is not None:
            self._monotonic = monotonic
        self._lock = asyncio.Lock()
        self._plans, self._active = {}, None
        startup = bootstrap.load(store, player_id, self._now())
        self.history_since = startup.history_since
        self._pending_recovery = startup.pending
        self._automatic_hold = startup.hold
        self._closed = False
        self._last_tick = None
        self._checkpoints = CheckpointWriter(store)
        self._players = {}
        self._playback_transitions: dict[str, PlaybackTransition] = {}
        self._control_requests: dict[str, str] = {}
        # Installed by application composition before the engine runner starts.
        # Durable managed mappings must already be loaded by that adapter.
        self.managed_outputs: ManagedOutputs | None = None
        self.audio = None
        # Diagnostic state never participates in playback decisions/accounting.
        self._trace = PlaybackTrace(self._monotonic, getattr(self.playback, "player", None))
        self._library_operation = None
        self._library_keys = frozenset()
        self._validations = {}
        self.cutover = None
        self._tick_stage = "idle"
        self._log_transitions = OrderedDict()
        self._log_schedule_seen = OrderedDict()
        self._last_schedule_scan = None
        self._log_start_attempts = {}
        self._log_latest_attempts = {}
        for prepared in startup.plans(self.plan_management, new_progress):
            state = prepared.state
            self._plans[state["id"]] = state
            if prepared.archived:
                continue
            if prepared.completed:
                self._archive(state, "completed", at=prepared.completed_at)
            else:
                self._ensure_day(state)
            self._save(state)
            if prepared.restored:
                self._event("session_restored", state, reason="service_restart", playback_state="paused")
        if self._pending_recovery:
            recovered_state = self._plans.get(self._pending_recovery.get("plan_id"))
            self._event("recovery_pending", recovered_state, active=self._pending_recovery,
                        reason="previous_active_output_requires_check")
        elif startup.hold_paused(self._plans.values()):
            self._hold_automatic()
            for state in self._plans.values():
                if bootstrap.paused(state):
                    self._consume_current_window(state)
                    self._save(state)

    def _now(self):
        return datetime.now(self.timezone)

    def _monotonic(self):
        return time.monotonic()

    def _managed(self, player_id):
        return bool(self.managed_outputs and self.managed_outputs.is_managed(player_id))

    def _require_managed_ready(self, player_id):
        if self._managed(player_id) and not self.managed_outputs.ready(player_id):
            raise OutputOffline("Open the local receiver and enable audio before starting playback.")

    def _managed_rendered(self, active):
        """Cap untrusted/future renderer reports to this attempt's elapsed time."""
        if not active.get("managed_generation"):
            return None
        if "managed_final_rendered" in active:
            return active["managed_final_rendered"]
        player_id = self._active_player(active)
        if (not self.managed_outputs
                or not self.managed_outputs.ready(player_id, active["managed_generation"])):
            return 0.0
        amount = self.managed_outputs.rendered_seconds(
            player_id, active["managed_generation"], active["managed_permit_id"])
        if type(amount) not in (int, float) or not math.isfinite(amount) or amount < 0:
            return 0.0
        elapsed = max(0.0, self._monotonic()-active["managed_started"])
        return min(float(amount), elapsed)

    def _managed_position(self, active, index, position):
        rendered = self._managed_rendered(active)
        if rendered is None:
            return position
        start = decisions.managed_distance(active, index)
        return min(position, max(0.0, rendered-start))

    def _managed_drained_tail(self, active, queue, index):
        """Permit only a small metadata rounding tail at confirmed final EOF.

        Decoded audio can be a few milliseconds shorter than rounded library
        durations. At least 99% of the remaining queued media must be rendered,
        with an absolute 250 ms ceiling. This is completion evidence, never
        additional time credit; _account still uses actual render evidence.
        """
        if (not active.get("managed_generation") or not queue.get("ended")
                or index != len(active["entries"])-1 or not self._owned(queue)):
            return False
        rendered = self._managed_rendered(active)
        boundary = decisions.managed_distance(active, index, float(active["entries"][index]["duration"]))
        tolerance = min(decisions.MANAGED_EOF_METADATA_TOLERANCE, max(0.0, boundary)*decisions.MANAGED_EOF_METADATA_FRACTION)
        if rendered is None or rendered <= 0 or not 0 <= boundary-rendered <= tolerance:
            return False
        drained = getattr(self.managed_outputs, "drained", None)
        return bool(drained and drained(self._active_player(active),
            active["managed_generation"], active["managed_permit_id"]) is True)

    async def _revoke_managed(self, active):
        if not active or not active.get("managed_generation"):
            return
        # Keep the last trusted evidence through the following queue/pause await.
        # Registry revocation may immediately discard its old permit telemetry.
        active["managed_final_rendered"] = self._managed_rendered(active)
        if self.managed_outputs:
            await self.managed_outputs.revoke(self._active_player(active),
                active["managed_generation"], active["managed_permit_id"])

    def _retain_managed_stop(self, state, active):
        active["managed_loss"] = True
        self._retain_output_recovery(state, active)
        state["status"] = "Receiver stop awaiting confirmation"
        self._save(state)

    async def managed_output_lost(self, player_id, generation, reason="disconnected"):
        """Fence a lost receiver without exposing private engine state to it."""
        async with self._lock:
            return await self._managed_output_lost(player_id, generation, reason)

    async def managed_stream_authorized(self, player_id, generation, permit_id):
        """Admit a new renderer stream against a fresh owned-queue snapshot.

        The client holds its first decoded chunks until this check returns. A
        registry lease or prepared renderer alone cannot authorize a replacement
        stream started through another controller of the shared MA instance.
        This method reads MA only; it never starts playback or changes a plan.
        """
        async with self._lock:
            active = self._active
            if (not active or self._pending_recovery
                    or self._active_player(active) != player_id
                    or active.get("managed_generation") != generation
                    or active.get("managed_permit_id") != permit_id
                    or "managed_final_rendered" in active
                    or not self.managed_outputs
                    or not self.managed_outputs.ready(player_id, generation)):
                return False
            state = self._state(active["plan_id"])
            session = state.get("session")
            if (not session or session["id"] != active["session_id"]
                    or session["status"] != "playing"
                    or session["date"] != self._now().date().isoformat()
                    or session["remaining_seconds"] <= 0
                    or session["config"]["player_id"] != player_id):
                return False
            try:
                queue = await self.playback.queue(player_id)
            except (PlaybackError, ValueError):
                return False
            # Gateway connection/audio state may change during the MA request,
            # independently of this engine lock. Recheck that exact generation.
            return bool(self._active is active
                and self.managed_outputs.ready(player_id, generation)
                and queue and queue.get("available", True)
                and queue.get("state") in ("playing", "buffering")
                and self._queue_item_id(queue) in active["identifiers"])

    async def _managed_output_lost(self, player_id, generation, reason, *, force=False):
        active = self._active
        if (not active or self._active_player(active) != player_id
                or active.get("managed_generation") != generation):
            return {"status": "ignored", "reason": "stale_generation_or_output"}
        if not force and self.managed_outputs and self.managed_outputs.ready(player_id, generation):
            return {"status": "ignored", "reason": "generation_still_ready"}
        state = self._state(active["plan_id"])
        session = state.get("session")
        if not session or session["id"] != active["session_id"]:
            return {"status": "ignored", "reason": "session_changed"}
        # Freeze durable state before any network await. No post-loss MA clock
        # or delayed renderer report may move this trusted bookmark or budget.
        pending = copy.deepcopy(active)
        pending["managed_loss"] = True
        pending["account_credit"] = 0.0
        pending["require_stop_confirmation"] = True
        session["status"] = "paused"
        state["progress"]["was_running"] = False
        state["status"] = "Receiver disconnected — awaiting confirmed stop"
        state["error"] = "The local receiver disconnected. Progress and remaining listening time are preserved."
        self._consume_current_window(state)
        self._hold_automatic()
        self._pending_recovery = queue_snapshot(pending)
        self._active = None
        self._save(state)
        self._event("receiver_output_lost", state, active=active,
                    reason=reason if reason in {"disconnected", "audio_suspended", "lease_expired", "connection_lost", "ma_unavailable"} else "disconnected")
        await self._revoke_managed(active)
        try:
            await self._recover()
        except (PlaybackError, ValueError):
            # Loss has already been persisted and rendering revoked. A failed
            # server query leaves an honest recovery-pending result.
            pass
        return {"status": "recovery_pending" if self._pending_recovery else "paused"}

    def _event(self, event, state=None, *, active=None, session=None, player_id=None, **fields):
        """Emit only bounded business identifiers, never library/user content."""
        if state is None and active:
            state = self._plans.get(active.get("plan_id"))
        state = state or {}
        session = session if session is not None else state.get("session") or {}
        active = active or {}
        if player_id is None:
            player_id = active.get("player_id") or session.get("config", {}).get("player_id") or state.get("config", {}).get("player_id")
        values = {"plan_id": state.get("id") or active.get("plan_id"),
                  "session_id": active.get("session_id") or session.get("id"),
                  "player_id": opaque_id(player_id) if player_id else None}
        for key in ("start_attempt_id", "origin_request_id"):
            if active.get(key):
                values[key] = active[key]
        if session and event in {
                "session_start_requested", "session_start_acknowledged", "session_playing_confirmed",
                "session_restored", "session_not_started", "recovery_pending", "recovery_completed", "recovery_waiting"}:
            values.update(session_kind=session.get("kind"), shared_budget=bool(session.get("shared")),
                          manual_time_mode=session.get("config", {}).get("manual_time_mode"))
        if session and (event.startswith("track_") or event in {
                "session_start_requested", "session_start_acknowledged", "session_playing_confirmed",
                "session_start_failed", "session_restored", "session_not_started", "session_pause_requested",
                "session_paused", "session_ended", "learning_completed", "resume_position_adjusted",
                "recovery_pending", "recovery_completed", "recovery_waiting", "player_unavailable", "player_reconnected",
                "output_stop_unconfirmed", "output_stopped_confirmed", "output_transfer_ready", "seek_result", "seek_confirmed"}):
            values["remaining_seconds"] = round(float(session.get("remaining_seconds") or 0), 3)
        if event in {"session_restored", "recovery_pending", "recovery_completed", "recovery_waiting",
                     "receiver_output_recovered"}:
            values["position_seconds"] = state.get("progress", {}).get("position")
        if event == "session_playing_confirmed" and active.get("audio_fallback"):
            values["audio_fallback"] = active["audio_fallback"]
        values.update(fields)
        log_event(event, **values)

    def _context(self, state=None, *, active=None, player_id=None):
        state = state or (self._plans.get((active or {}).get("plan_id")) or {})
        session = state.get("session") or {}
        player_id = player_id or (active or {}).get("player_id") or session.get("config", {}).get("player_id") or state.get("config", {}).get("player_id")
        result = {"plan_id": state.get("id") or (active or {}).get("plan_id"),
                  "session_id": (active or {}).get("session_id") or session.get("id"),
                  "player_id": opaque_id(player_id) if player_id else None}
        result.update({key: active[key] for key in ("start_attempt_id", "origin_request_id") if active and active.get(key)})
        return result

    @staticmethod
    def _failure_fields(exc, fallback):
        """Expected failures get one terse outcome; unexpected failures keep a chain."""
        expected = isinstance(exc, (PlaybackError, ValueError))
        try:
            message = str(exc).lower()
        except Exception:
            message = ""
        reason = ("player_unavailable" if "unavailable" in message else
                  "player_busy" if "busy with other audio" in message else
                  "ma_connection_error" if "cannot connect to music assistant" in message else
                  "ma_access_denied" if "access was denied" in message else
                  "ma_http_error" if isinstance(exc, PlaybackError) and re.search(r"http \d{3}", message) else
                  "revision_conflict" if "changed on another device" in message else
                  "skipped_today" if "undo today's skip" in message else fallback)
        result = {"error_type": type(exc).__name__, "reason": reason,
                  "level": "WARNING" if expected else "ERROR"}
        status = re.search(r"http (\d{3})", message) if isinstance(exc, PlaybackError) else None
        if status:
            result["upstream_http_status"] = int(status.group(1))
        if not expected:
            result["error"] = exc
        return result

    def _command_observation(self, plan_id, application_state):
        active = self._active if self._active and self._active["plan_id"] == plan_id else None
        return presentation.observation(active, application_state)

    def _transition(self, key, value, event, state=None, **fields):
        previous = self._log_transitions.get(key)
        self._log_transitions[key] = value
        self._log_transitions.move_to_end(key)
        if len(self._log_transitions) > 1024:
            self._log_transitions.popitem(last=False)
        if previous == value:
            return
        self._event(event, state, transition=value, **fields)

    @staticmethod
    def _changed_fields(before, after, prefix=""):
        result = []
        for key in sorted(set(before) | set(after)):
            path = prefix + key
            left, right = before.get(key), after.get(key)
            if isinstance(left, dict) and isinstance(right, dict):
                result.extend(Engine._changed_fields(left, right, path + "."))
            elif left != right:
                result.append(path)
        return result

    def _occurrence_fields(self, state, active, index, position=None):
        entry = active["entries"][index]
        round_index = active.get("round_index", state["progress"]["round_index"])
        identity = [state["progress"].get("cursor_id"), round_index,
                    entry["track_index"], entry["repeat_index"]]
        return {"occurrence_id": opaque_id(json.dumps(identity, separators=(",", ":"))),
                "track_id": opaque_id(entry["uri"]), "queue_index": index,
                "track_index": entry["track_index"], "repeat_index": entry["repeat_index"],
                "round_index": round_index,
                "position_seconds": round(float(position or 0), 3)}

    def _confirm_occurrence(self, state, active, queue, index):
        """A play acknowledgement/buffering state is not confirmed audible play."""
        if queue.get("state") != "playing" or active.get("seek_pending"):
            return
        rendered = self._managed_rendered(active)
        if rendered is not None and rendered <= max(0.0, decisions.managed_distance(active, index)):
            return
        details = self._occurrence_fields(state, active, index, active["account_position"])
        confirmed = active.get("logged_occurrence") == details["occurrence_id"]
        if confirmed:
            return
        session = state.get("session") or {}
        resumed = session.get("logged_occurrence") == details["occurrence_id"]
        self._event("track_resumed" if resumed else "track_started", state, active=active,
                    confirmation="owned_queue_playing", reported_seconds=queue.get("elapsed_time"),
                    reported_at=queue.get("elapsed_time_last_updated"),
                    playback_speed=reported_number(queue.get("playback_speed")), **details)
        active["logged_occurrence"] = details["occurrence_id"]
        active["logged_queue_index"] = index
        active["logged_observed_state"] = "playing"
        session["logged_occurrence"] = details["occurrence_id"]
        if not active.get("logged_playing"):
            self._event("session_playing_confirmed", state, active=active,
                        monotonic=round(self._monotonic(), 3),
                        confirmation="owned_queue_playing", position_seconds=details["position_seconds"])
            active["logged_playing"] = True

    def _log_completed_occurrence(self, state, active, index, *, target_index=None):
        details = self._occurrence_fields(state, active, index, active["entries"][index]["duration"])
        confirmed = active.get("logged_occurrence") == details["occurrence_id"]
        if confirmed:
            self._event("track_ended", state, active=active, reason="natural_completion",
                        confirmation="owned_queue_transition" if target_index is not None else "owned_queue_ended",
                        **details)
        if target_index is not None and target_index > index + 1:
            self._event("track_observation_gap", state, active=active,
                        from_queue_index=index, to_queue_index=target_index,
                        last_confirmed_queue_index=index if confirmed else None,
                        unobserved_occurrences=target_index-index-(1 if confirmed else 0),
                        reason="queue_advanced_between_observations")

    def _log_schedule_candidates(self):
        now = self._now()
        for state in self._plans.values():
            if state.get("archived"):
                continue
            config, daily = state["config"], state["daily"]
            rule = config["days"][DAYS[now.weekday()]]
            start = due_start(now, rule, last_schedule=state.get("last_schedule"),
                              pending=daily.get("scheduled_pending", False))
            if start is None:
                continue
            key = (state["id"], start.isoformat())
            if key not in self._log_schedule_seen:
                self._log_schedule_seen[key] = True
                if len(self._log_schedule_seen) > 1024:
                    self._log_schedule_seen.popitem(last=False)
                self._event("schedule_due", state, schedule_date=now.date().isoformat(), scheduled_start=start.isoformat())
            reason = ("plan_disabled" if not config["enabled"] else
                "learning_complete" if state["progress"]["completed"] else
                "skipped_today" if state.get("skipped_date") == now.date().isoformat() else
                "weekday_disabled" if not rule["enabled"] else
                "recovery_pending" if self._pending_recovery else
                "automatic_hold" if self._automatic_hold and start <= datetime.fromisoformat(self._automatic_hold) else
                "another_session_active" if self._active else "eligible")
            event = "schedule_eligible" if reason == "eligible" else "schedule_deferred" if reason in (
                "recovery_pending", "automatic_hold", "another_session_active") else "schedule_skipped"
            self._transition(("schedule", *key), reason, event, state, reason=reason,
                             schedule_date=now.date().isoformat(), scheduled_start=start.isoformat())

    def playlist_references(self, keys):
        return queries.playlist_references(self._plans.values(), keys)

    def estimate_snapshot(self, plan_id):
        state = ({"config": default_plan("plan_new", self.player_id), "progress": {}}
                 if plan_id == "plan_new" else self._state(plan_id))
        return queries.estimate_snapshot(state), self._now()

    async def player_catalog(self):
        return await self.playback.players()

    def _state(self, plan_id):
        if plan_id not in self._plans:
            raise ValueError("This listening plan does not exist.")
        return self._plans[plan_id]

    def _target_player(self, state):
        return sessions.output(state, self._now())

    def _active_player(self, active):
        # An explicitly unselected output must not fall back to a different
        # deployment output. Older records are upgraded in the constructor.
        return active.get("player_id", active.get("config", {}).get("player_id", self.player_id))

    def _cached_player(self, player_id):
        return self._players.setdefault(player_id, presentation.unknown_player(player_id))

    def _ensure_day(self, state):
        if state.get("archived"):
            return
        now = self._now()
        state.update(sessions.day_changes(state, now))
        if state.get("skipped_date") != now.date().isoformat():
            state.pop("skipped_date", None)

    def _save(self, state, force=True):
        stamp = self._monotonic()
        if not force and not self._checkpoints.due(state["id"], stamp):
            return False
        if self.plan_management and state["progress"].get("completed") and not state.get("archived"):
            self._archive(state, "completed")
        already_failed = self._checkpoints.failed
        try:
            self._checkpoints.commit(state, active=self._active, pending=self._pending_recovery,
                                     automatic_hold=self._automatic_hold, stamp=stamp)
        except Exception as error:
            if not already_failed:
                self._event("checkpoint_writes_blocked", state, level="ERROR", error_type=type(error).__name__,
                            reason="reload_required")
            raise
        log_event("checkpoint_committed", level="DEBUG", plan_id=state["id"],
                  session_id=(state.get("session") or {}).get("id"),
                  position_seconds=state["progress"].get("position"))
        return True

    def listening_history(self, end=None):
        today = self._now().date()
        last = date.fromisoformat(end) if end is not None else today
        if last > today or last.toordinal() < 12:
            raise ValueError("Invalid history end date.")
        first = last - timedelta(days=11)
        by_plan = queries.history_breakdown(self.store.listening_by_plan(first.isoformat(), last.isoformat()))
        since = datetime.fromisoformat(self.history_since).date()
        days = []
        for offset in range(12):
            day = first + timedelta(days=offset)
            key = day.isoformat()
            entries = by_plan.get(key, [])
            scheduled = manual = None
            if day >= since or key in by_plan:
                scheduled = sum(row["scheduled"] for row in entries)
                manual = sum(row["manual"] for row in entries)
            days.append({"date": key, "scheduled": scheduled, "manual": manual})
        return {"days": days, "by_plan": by_plan, "recording_since": self.history_since, "today": today.isoformat()}

    def _hold_automatic(self):
        # Committed together with the corresponding plan in _save().
        self._automatic_hold = self._now().isoformat()

    async def _recover(self):
        recovered = self._pending_recovery
        with log_context(**self._context(active=recovered)):
            return await self._recover_impl()

    async def _recover_impl(self):
        recovered = self._pending_recovery
        if not recovered:
            return
        state = self._state(recovered["plan_id"])
        player_id = self._active_player(recovered)
        managed = bool(recovered.get("managed_generation") or self._managed(player_id))
        queue = await self.playback.queue(player_id) if player_id else None
        if not queue or not queue.get("available", True):
            if managed:
                self._transition(("recovery", state["id"]), "offline", "recovery_waiting", state,
                                 active=recovered, reason="receiver_unavailable", level="WARNING")
                state["status"] = "Receiver disconnected — awaiting confirmed stop"
                state["error"] = "The local receiver disconnected. Progress and remaining listening time are preserved."
            else:
                self._transition(("recovery", state["id"]), "offline", "recovery_waiting", state,
                                 active=recovered, reason="player_unavailable", level="WARNING",
                                 throttle_key="recovery-offline:"+state["id"], throttle_seconds=60)
                recovered["position_epoch"] = time.time()
                self._cached_player(player_id)["available"] = False
                state["status"] = "Waiting for player — listening timer paused"
                state["error"] = "The player is unavailable. Saved listening time is preserved."
            self._save(state)
            return

        if not managed:
            self._cached_player(player_id)["available"] = True
        result = await recovery.reconcile(
            self.playback, player_id, recovered, queue, managed=managed, wait_quiet=self._quiet_output,
            checkpoint=lambda sample, index: self._checkpoint(state, recovered, sample, index))
        if result != "recovered":
            if managed:
                self._transition(("recovery", state["id"]), result, "recovery_waiting", state,
                                 active=recovered, level="WARNING",
                                 reason="queue_state_uncertain" if result == "unknown" else "stop_unconfirmed")
            else:
                self._transition(("recovery", state["id"]), result, "recovery_waiting", state,
                                 active=recovered, reason="previous_output_stop_unconfirmed", level="WARNING",
                                 throttle_key="recovery-stop:"+state["id"], throttle_seconds=60)
                state["status"] = "Output switch awaiting recovery"
                state["error"] = "The previous output has not confirmed it stopped. Check the device before resuming."
            self._save(state)
            return

        state["progress"]["was_running"] = False
        session = state.get("session")
        if session and session["status"] != "ended":
            session["status"] = "paused"
        self._ensure_day(state)
        if managed:
            state["status"] = "Paused after receiver disconnect — resume when ready"
            state["error"] = ""
        else:
            state["status"] = "Paused after service restart — resume when ready"
        self._consume_current_window(state)
        self._hold_automatic()
        self._pending_recovery = None
        self._save(state)
        if managed:
            self._event("receiver_output_recovered", state, active=recovered,
                        reason="owned_output_checked", playback_state="paused")
        else:
            self._transition(("recovery", state["id"]), "recovered", "recovery_completed", state,
                             active=recovered, reason="owned_output_checked", playback_state="paused")

    def get_plan(self, plan_id):
        view = presentation.plan_view(self._state(plan_id), self._now(), self._players,
                                      self._active, recovering=bool(self._pending_recovery))
        active = self._active if self._active and self._active["plan_id"] == plan_id else None
        can_redirect = not (active and active.get("seek_pending"))
        if active and active.get("virtual_audio"):
            run = self.audio.run
            view["audio_phase"] = run.phase
            if not run.started or not run.model.can_redirect:
                can_redirect = False
                view["seek"]["available"] = False
                view["actions"] = [action for action in view["actions"] if action != "skip_track"]
        elif active and active.get("audio_fallback"):
            view["audio_phase"] = "standard"
        if action := self._control_requests.get(plan_id):
            PlaybackTransition.present(view, action, "pending")
        elif transition := self._playback_transition(plan_id):
            if phase := transition.phase(self._monotonic()):
                transition.present(view, transition.action, phase)
        label = view["playback_state"]
        view["can_select_track"] = bool(
            view["config"]["playlist_uri"] and not view.get("archived")
            and not view.get("playback_transition") and not self._pending_recovery
            and ((not active and label in ("Ready", "Session ended"))
                 or (label == "Paused" and view["seek"]["track_token"])
                 or (label == "Playing" and view["seek"]["track_token"]
                     and view["player"].get("available") is not False
                     and can_redirect)))
        return view

    def _playback_transition(self, plan_id):
        transition = self._playback_transitions.get(plan_id)
        if not transition:
            return None
        state = self._state(plan_id)
        session = state.get("session") or {}
        active = self._active or {}
        same_plan = active.get("plan_id") == plan_id
        if (state.get("archived") or session.get("id") != transition.session_id
                or self._target_player(state) != transition.player_id
                or not sessions.resumable(session, self._now())
                or (transition.action == "play") != same_plan
                or (same_plan and tuple(active["identifiers"]) != transition.identifiers)
                or not transition.phase(self._monotonic())):
            del self._playback_transitions[plan_id]
            return None
        return transition

    async def _observe_controls(self):
        # Never sleep under the engine lock or grant listening credit here.
        for plan_id in list(self._playback_transitions):
            change = self._playback_transition(plan_id)
            if not change or change.confirmed:
                continue
            started = change.started
            playing = (self._active or {}).get("logged_observed_state") == "playing"
            # A timed-out pause is checked again on explicit retry. A resume
            # may still start late, and must then expose Pause automatically.
            if change.action == "pause" and change.phase(self._monotonic()) == "unconfirmed":
                continue
            try:
                async with asyncio.timeout(.7):
                    confirmed = await change.check_output(self.playback, playing)
            except (PlaybackError, ValueError, TimeoutError):
                continue
            if confirmed and change is self._playback_transition(plan_id) and change.started == started:
                change.confirmed = True
                confirmed_at = self._monotonic()
                self._event("playback_control_confirmed", self._state(plan_id), action=change.action,
                            control_request_id=change.request_id, monotonic=round(confirmed_at, 3),
                            elapsed_seconds=round(confirmed_at-started, 3))

    async def _retry_pause(self, change):
        # The original checkpoint already released active ownership. A retry
        # must not debit time again or interrupt another household's queue.
        queue = await self.playback.queue(change.player_id)
        if (queue and queue.get("available", True)
                and queue.get("state") in ("playing", "buffering")
                and self._queue_item_id(queue) in change.identifiers):
            await self.playback.pause(change.player_id)
        change.started = self._monotonic()

    def _archive(self, state, reason, *, at=None):
        state.update(lifecycle.archive(state, reason, at or self._now().isoformat(), self.store.get("catalog", [])))

    def _editable(self, plan_id):
        state = self._state(plan_id)
        lifecycle.check_editable(state)
        return state

    @asynccontextmanager
    async def _validate_catalog(self, operation, plan_id, config, *, tracks, output, previous=None):
        """Observe slow reads outside the lock, commit only under the lock.

        Registration and invalidation are synchronous on this event loop.
        Only in-flight readers occupy memory, including cancelled requests.
        """
        self._require_playlist_free(previous, config)
        token = object()
        ticket = {"keys": {queries.config_key(config), queries.config_key(previous)}, "stale": False}
        self._validations[token] = ticket
        started = self._monotonic()
        outcome = "failed"
        elapsed = None
        try:
            catalog = None
            if tracks:
                catalog = await self.playback.playlist_tracks(config["playlist_uri"])
                self._validate_tracks(catalog)
            if output:
                if not any(p["player_id"] == config["player_id"] and p.get("available") and p.get("enabled", True)
                           for p in await self.playback.players()):
                    raise ValueError("Choose an online, enabled output device from Music Assistant.")
            elapsed = self._monotonic() - started
            async with self._lock:
                if ticket["stale"]:
                    outcome = "conflict"
                    raise ValueError("The playlist cannot be checked right now. Try again shortly.")
                if output:
                    self._require_managed_ready(config["player_id"])
                outcome = "validated"
                yield catalog
        finally:
            self._validations.pop(token)
            if tracks or output:
                elapsed = self._monotonic() - started if elapsed is None else elapsed
                log_event("plan.catalog_validation", plan_id=plan_id, operation=operation,
                          outcome=outcome, elapsed_seconds=round(elapsed, 3),
                          level="WARNING" if elapsed >= SLOW_TICK_SECONDS else "DEBUG")

    async def create_plan(self, plan_id, settings, source_id=None):
        config = lifecycle.creation_config(plan_id, settings)
        async with self._lock:
            if plan_id in self._plans:
                lifecycle.check_creation_retry(self._plans[plan_id], config)
                return self.get_plan(plan_id)
            if source_id is not None and not isinstance(source_id, str):
                raise ValueError("Choose a past plan to copy.")
            source = self._state(source_id) if source_id is not None else None
            revision = source["revision"] if source else None
            inherited = lifecycle.inherits_output(source, config)
        async with self._validate_catalog("create", plan_id, config, tracks=True, output=not inherited):
            if plan_id in self._plans:
                lifecycle.check_creation_retry(self._plans[plan_id], config)
                return self.get_plan(plan_id)
            if source_id is not None:
                lifecycle.check_revision(self._state(source_id), revision)
            state = lifecycle.new_plan(plan_id, config, new_progress())
            self._ensure_day(state)
            self._save(state)
            self._plans[plan_id] = state
            self._event("plan_created", state, revision=state["revision"])
            return self.get_plan(plan_id)

    async def set_schedule(self, plan_id, enabled, revision, *, resume_on=None):
        async with self._lock:
            state = self._editable(plan_id)
            lifecycle.check_revision(state, revision)
            self._require_playlist_free(state["config"])
            resuming = enabled and not state["config"]["enabled"]
            state.update(lifecycle.schedule_change(state, enabled, resume_on=resume_on, today=self._now().date()))
            if resuming:
                # A manual resume must not start a missed session mid-window.
                self._consume_current_window(state)
            self._save(state)
            self._event("plan_schedule_changed", state, enabled=enabled, revision=state["revision"],
                        resume_on=resume_on)
            return self.get_plan(plan_id)

    async def cancel_plan(self, plan_id, revision):
        async with self._lock:
            state = self._editable(plan_id)
            lifecycle.check_revision(state, revision)
            if (self._pending_recovery or {}).get("plan_id") == plan_id:
                raise ValueError("Playback recovery is pending. Try again after reconnecting the device.")
            if (self._active or {}).get("plan_id") == plan_id:
                await self._pause(Pause.PAUSED)
            self._archive(state, "cancelled")
            self._save(state)
            return self.get_plan(plan_id)

    def export_playback_trace(self):
        """Include recent observations even if neither clock detected a jump."""
        self._trace.export_recent()

    def states(self):
        return [self.get_plan(plan_id) for plan_id in self._plans]

    async def update_draft(self, plan_id, path, value):
        async with self._lock:
            state = self._editable(plan_id)
            changes = lifecycle.edit_draft(state, path, value)
            self._require_playlist_free(state["config"], state["draft"], changes.get("draft"))
            state.update(changes)
            self._save(state)
            return self.get_plan(plan_id)

    async def discard_draft(self, plan_id, expected_revision=None):
        async with self._lock:
            state = self._editable(plan_id)
            lifecycle.check_revision(state, expected_revision)
            state.update(lifecycle.discard_draft(state))
            self._save(state)
            self._event("plan_draft_discarded", state, revision=state["revision"])
            return self.get_plan(plan_id)

    async def save_plan(self, plan_id, reset_playlist=False, *, config=None,
                        reset_progress=False, expected_revision=None, output_player_id=None):
        state = self._plans.get(plan_id)
        with log_context(**self._context(state)):
            try:
                result = await self._save_plan_impl(plan_id, reset_playlist, config=config,
                    reset_progress=reset_progress, expected_revision=expected_revision, output_player_id=output_player_id)
            except Exception as exc:
                self._event("plan_save_failed", state, **self._failure_fields(exc, "validation_or_output_change_failed"))
                raise
            return result

    async def _save_plan_impl(self, plan_id, reset_playlist=False, *, config=None,
                             reset_progress=False, expected_revision=None, output_player_id=None):
        def identity(state):
            session = state.get("session")
            return ((session or {}).get("id"), sessions.resumable(session, self._now()),
                    (session or {}).get("config", {}).get("player_id"))

        async with self._lock:
            state = self._editable(plan_id)
            revision = state["revision"]
            before = copy.deepcopy(state["config"])
            original_session = identity(state)
            try:
                lifecycle.check_revision(state, expected_revision)
                if output_player_id is None:
                    values = state["draft"] if config is None else config
                else:
                    if config is not None or reset_progress or reset_playlist or expected_revision is None:
                        raise ValueError("Invalid output device change.")
                    values = {**state["config"], "player_id": output_player_id}
                candidate = validate_config(values, saved=state["config"])
                self._require_playlist_free(state["config"], candidate)
                session = state.get("session")
                resumable = sessions.resumable(session, self._now())
                output_changed = candidate["player_id"] != state["config"]["player_id"]
                session_output_changed = bool(resumable and session["config"]["player_id"] != candidate["player_id"])
                if output_changed or session_output_changed:
                    self._event("output_transfer_requested", state,
                                old_player_id=opaque_id((session or {}).get("config", state["config"])["player_id"]),
                                new_player_id=opaque_id(candidate["player_id"]), resumable=resumable)
                changed = lifecycle.playlist_changed(state, candidate, reset_playlist or reset_progress)
            except (ValueError, PlaybackError) as exc:
                state["error"] = str(exc)
                self._save(state)
                raise

        try:
            async with self._validate_catalog(
                    "save", plan_id, candidate, previous=before,
                    tracks=changed and bool(candidate["playlist_uri"]),
                    output=output_changed or session_output_changed):
                state = self._editable(plan_id)
                lifecycle.check_revision(state, revision)
                if original_session != identity(state):
                    raise ValueError("This plan changed on another device. Reload the plan before saving.")
                session = state.get("session")
                try:
                    return await self._commit_plan(state, before, candidate, changed, session,
                                                   session_output_changed, reset_progress, output_player_id)
                except (ValueError, PlaybackError) as exc:
                    state["error"] = str(exc)
                    self._save(state)
                    raise
        except (ValueError, PlaybackError) as exc:
            async with self._lock:
                if (state["revision"] == revision and original_session == identity(state)
                        and state["error"] != str(exc)):
                    state["error"] = str(exc)
                    self._save(state)
            raise

    async def _commit_plan(self, state, before, candidate, changed, session,
                           session_output_changed, reset_progress, output_player_id):
        plan_id = state["id"]
        if session_output_changed and not (changed or reset_progress):
            if self._pending_recovery:
                await self._recover()
                if self._pending_recovery:
                    raise PlaybackError("Previous playback is still being recovered. Check its output device before switching output.")
            if self._active and self._active["plan_id"] == plan_id:
                await self._preflight_output_change(candidate["player_id"])
                await self._stop_for_output_change(state)
                resume_output = bool(state["session"]["remaining_seconds"] > 0
                    and state.get("skipped_date") != self._now().date().isoformat()
                    and state["session"]["date"] == self._now().date().isoformat())
            else:
                resume_output = False
            # Only output is live. Other session settings remain the
            # original snapshot, including repeat counts and budgets.
            session["config"]["player_id"] = candidate["player_id"]
            if not resume_output:
                state["progress"]["seek_position_override"] = True
        else:
            resume_output = False
        if changed or reset_progress:
            if self._pending_recovery:
                await self._recover()
                if self._pending_recovery:
                    raise PlaybackError("Previous playback is still being recovered. Check its output device before resetting progress.")
            if self._active and self._active["plan_id"] == plan_id:
                await self._pause(Pause.RESET, hold=True)
            self._consume_current_window(state)
            state["progress"], state["session"] = new_progress(), None
        state.update(lifecycle.saved_settings(
            state, candidate, output_only=output_player_id is not None,
            transferred=session_output_changed and not (changed or reset_progress)))
        self._ensure_day(state)
        self._save(state)
        self._event("plan_saved", state, changed_fields=self._changed_fields(before, candidate),
                    revision=state["revision"], enabled=candidate["enabled"],
                    progress_reset=bool(changed or reset_progress), outcome="saved")
        if resume_output:
            try:
                await self._start(plan_id, continuing=True, require_idle=True, require_stop_confirmation=True)
                await self._confirm_output_started(state)
                state["status"] = "Output changed — playback continued"
                self._automatic_hold = None
                self._save(state)
            except Exception as exc:
                await self._failed_output_change(state)
                self._event("output_transfer_failed", state, **self._failure_fields(exc, "new_output_start_not_confirmed"))
                raise PlaybackError("Plan saved, but playback on the new output could not be confirmed. Progress is kept; check the output before resuming.") from exc
        return self.get_plan(plan_id)

    async def _preflight_output_change(self, player_id):
        self._require_managed_ready(player_id)
        with log_context(player_id=opaque_id(player_id)):
            queue = await self.playback.queue(player_id)
        if not queue or not queue.get("available", True):
            raise PlaybackError("The new output device is unavailable. Playback was not switched.")
        if queue.get("state") in ("playing", "buffering"):
            raise PlaybackError("The new output is busy with other audio. Playback was not switched.")
        if queue.get("state") not in ("idle", "paused"):
            raise PlaybackError("The new output did not confirm an idle state. Playback was not switched.")

    async def _quiet_output(self, player_id):
        """Verify stopped state; an acknowledged pause alone is insufficient."""
        for attempt in range(11):
            queue = await self.playback.queue(player_id)
            if not queue or not queue.get("available", True):
                return None
            if queue.get("state") in ("idle", "paused"):
                return queue
            if attempt < 10:
                await asyncio.sleep(.1)
        return None

    def _retain_output_recovery(self, state, active):
        # No other output may start while a previously owned stream might still
        # be playing. Keep its queue identity durably across process restarts.
        active["require_stop_confirmation"] = True
        active["position_epoch"] = time.time()
        self._pending_recovery = queue_snapshot(active)
        self._release_audio(active)
        self._active = None
        state["session"]["status"] = "paused"
        state["progress"]["was_running"] = False
        state["status"] = "Output switch awaiting recovery"
        self._hold_automatic()
        self._save(state)
        self._event("output_stop_unconfirmed", state, active=active, level="WARNING",
                    reason="previous_output_requires_recovery")

    def _checkpoint_output_change(self, state, active, queue):
        if self._queue_item_id(queue) not in active["identifiers"]:
            return
        index = active["identifiers"].index(self._queue_item_id(queue))
        if index != active["index"] and not self._plausible_completion(active, index):
            raise PlaybackError("Playback changed outside this plan. Refresh before switching output.")
        active["index"] = index
        self._account(state, active, queue, index, ended=bool(queue.get("ended")))
        self._checkpoint(state, active, queue, index)

    def _release_audio(self, active, *, retain=False):
        if active.get("virtual_audio") and self.audio:
            self.audio.stop(retain=retain)

    async def _stop_for_output_change(self, state):
        active = self._active
        player_id = self._active_player(active)
        if active.get("seek_pending"):
            raise PlaybackError("Wait for the track position to be confirmed before switching output.")
        await self._revoke_managed(active)
        try:
            queue = await self.playback.queue(player_id)
        except Exception:
            self._retain_output_recovery(state, active)
            raise
        if not queue or not queue.get("available", True):
            self._retain_output_recovery(state, active)
            raise PlaybackError("The current output is unavailable. Its playback must be stopped before switching output.")
        if not self._owned(queue) and queue.get("state") in ("playing", "buffering"):
            raise PlaybackError("Playback changed outside this plan. Refresh before switching output.")
        self._checkpoint_output_change(state, active, queue)
        if self._owned(queue) and queue.get("state") in ("playing", "buffering"):
            try:
                await self.playback.pause(player_id)
            except Exception:
                # A transport error can occur after MA applies the pause.
                pass
        try:
            quiet = await self._quiet_output(player_id)
        except Exception:
            quiet = None
        if quiet is None:
            self._retain_output_recovery(state, active)
            raise PlaybackError("The current output did not confirm it stopped. Output was not changed; check the device before retrying.")
        progress = copy.deepcopy(state["progress"])
        session = copy.deepcopy(state["session"])
        daily = copy.deepcopy(state["daily"])
        try:
            self._checkpoint_output_change(state, active, quiet)
        except Exception as exc:
            # The output is confirmed quiet, so do not leave an active/Playing
            # record behind if the final item/position became inconsistent.
            state["progress"], state["session"], state["daily"] = progress, session, daily
            state["session"]["status"] = "paused"
            state["progress"]["was_running"] = False
            self._release_audio(active)
            state["status"] = "Paused — output switch could not preserve the final track position"
            self._active = None
            self._hold_automatic()
            self._save(state)
            raise PlaybackError("The current output stopped, but its final track position changed. Output was not changed; refresh before resuming.") from exc
        self._release_audio(active)
        state["session"]["status"] = "paused" if state["session"]["remaining_seconds"] > 0 else "ended"
        state["progress"]["was_running"] = False
        self._active = None
        self._hold_automatic()
        self._save(state)
        self._event("output_stopped_confirmed", state, active=active,
                    reason="output_transfer", confirmation="queue_quiet")

    async def _confirm_output_started(self, state):
        with log_context(**self._context(state, active=self._active)):
            return await self._confirm_output_started_impl(state)

    async def _confirm_output_started_impl(self, state):
        active = self._active
        if not active or state["session"]["status"] != "playing":
            raise PlaybackError("The new output did not start the saved session.")
        player_id = self._active_player(active)
        for attempt in range(11):
            queue = await self.playback.queue(player_id)
            if not queue or not queue.get("available", True) or not self._owned(queue):
                raise PlaybackError("The new output did not confirm the requested audio.")
            rendered = self._managed_rendered(active)
            if queue.get("state") in ("playing", "buffering"):
                # A managed stream's first chunks await managed_stream_authorized
                # after this locked Save returns. Waiting for rendering here
                # would hold the lock needed to authorize those first chunks.
                # Confirm the accepted transfer, while actual Playing/budget
                # confirmation still requires subsequent renderer evidence.
                waiting_audio = rendered is not None and rendered <= 0
                self._event("output_transfer_ready", state, active=active,
                            confirmation="owned_queue_receiver_prepared" if waiting_audio else "owned_queue_"+queue["state"],
                            playback_state="starting" if waiting_audio else queue["state"])
                if queue["state"] == "playing" and not waiting_audio:
                    index = active["identifiers"].index(self._queue_item_id(queue))
                    if index == active["index"]:
                        self._account(state, active, queue, index)
                        if active.get("position_issue") not in ("ahead", "behind"):
                            self._confirm_occurrence(state, active, queue, index)
                return
            if attempt < 10:
                await asyncio.sleep(.1)
        raise PlaybackError("The new output did not start playback.")

    async def _failed_output_change(self, state, *, status="Plan saved — playback switch failed"):
        active = self._active if self._active and self._active["plan_id"] == state["id"] else None
        if active:
            try:
                await self._stop_for_output_change(state)
            except Exception:
                if self._active is not None:
                    self._retain_output_recovery(state, active)
        if not self._pending_recovery:
            state["session"]["status"] = "paused"
            state["progress"]["was_running"] = False
            state["status"] = status
            self._hold_automatic()
        self._save(state)

    @staticmethod
    def _validate_tracks(tracks):
        if not tracks:
            raise ValueError("This playlist is empty. Add audio before starting a plan.")
        if any(not isinstance(t.get("duration"), (int, float)) or not math.isfinite(t["duration"]) or t["duration"] <= 0 for t in tracks):
            raise ValueError("Every track needs a known duration so repeats can be counted reliably.")

    async def player_state(self, plan_id=None):
        player_id = self._target_player(self._state(plan_id)) if plan_id is not None else self.player_id
        cached = self._cached_player(player_id)
        if not player_id:
            cached.update(available=False, volume_level=None, muted=False)
            return copy.deepcopy(cached)
        try:
            raw = await self.playback.player(player_id)
            raw = raw or {}
            volume = raw.get("volume_level", cached.get("volume_level"))
            cached.update(available=bool(raw and raw.get("available", True) and raw.get("enabled", True)), volume_level=volume,
                          muted=bool(raw.get("volume_muted", raw.get("muted", False))))
        except PlaybackError:
            cached["available"] = False
            raise
        return copy.deepcopy(cached)

    async def set_volume(self, value, plan_id=None, expected_player_id=None):
        state = self._plans.get(plan_id)
        player_id = self._target_player(state) if state else self.player_id
        with log_context(**self._context(state, player_id=player_id)):
            self._event("volume_requested", state, player_id=player_id,
                        volume_level=value if type(value) is int else None, level="DEBUG")
            try:
                result = await self._set_volume_impl(value, plan_id, expected_player_id)
            except Exception as exc:
                self._event("volume_result", state, player_id=player_id, outcome="failed",
                            **self._failure_fields(exc, "volume_change_rejected_or_unconfirmed"))
                raise
            self._event("volume_result", state, player_id=player_id, outcome="acknowledged",
                        volume_level=result.get("volume_level"), confirmation="ma_acknowledged")
            return result

    async def _set_volume_impl(self, value, plan_id=None, expected_player_id=None):
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError("Volume must be a whole number between 0 and 100.")
        if expected_player_id is not None and (
                not isinstance(expected_player_id, str) or not expected_player_id.strip()
                or len(expected_player_id) > 256
                or any(ord(char) < 32 or ord(char) == 127 for char in expected_player_id)):
            raise ValueError("Provide the current output device before changing volume.")
        async with self._lock:
            player_id = self._target_player(self._editable(plan_id)) if plan_id is not None else self.player_id
            if not player_id:
                raise ValueError("Select an output device in Plan settings before changing volume.")
            if expected_player_id is not None and expected_player_id != player_id:
                raise ValueError("The output device changed. Refresh its volume before trying again.")
            await self.playback.set_volume(player_id, value)
            cached = self._cached_player(player_id)
            cached.update(volume_level=value, available=True)
            return copy.deepcopy(cached)

    @asynccontextmanager
    async def _track_list(self, plan_id):
        # Never fetch a live playlist for a round whose order is already pinned.
        state = self._editable(plan_id)
        if not self.get_plan(plan_id)["can_select_track"]:
            raise ValueError("Track selection is unavailable right now.")
        config = state["config"]
        need_tracks = not state["progress"].get("snapshot")
        async with self._validate_catalog("select_track", plan_id, config, tracks=need_tracks,
                                          output=False) as catalog:
            state = self._editable(plan_id)
            view = self.get_plan(plan_id)
            tracks = state["progress"].get("snapshot") or catalog
            if (not view["can_select_track"] or not tracks
                    or state["config"]["playlist_uri"] != config["playlist_uri"]):
                raise ValueError("Playback or playlist changed. Reopen the track list.")
            token = cursor.selection_token(state, tracks, view["playback_state"], self._now().date().isoformat())
            yield state, view, tracks, token

    async def plan_tracks(self, plan_id):
        async with self._track_list(plan_id) as (state, view, tracks, token):
            progress = state["progress"]
            return {"track_token": token,
                    "current": progress["track_index"] if progress.get("snapshot") else None,
                    "tracks": [{"name": t["name"], "duration": t["duration"]} for t in tracks]}

    async def select_track(self, plan_id, track_token, track_index):
        changed = "Playback or playlist changed. Reopen the track list."
        async with self._track_list(plan_id) as (state, view, tracks, token):
            if track_token != token:
                raise ValueError(changed)
            changes = cursor.select_track(track_index, tracks)
            progress = state["progress"]
            if progress.get("snapshot") and progress["track_index"] == track_index:
                return view
            if not progress.get("snapshot"):
                changes["snapshot"] = tracks
            changes["cursor_id"] = uuid.uuid4().hex
            return await self._move_track(state, view, changes, changed, skipping=False)

    async def skip_track(self, plan_id, track_token):
        """Move the content cursor, retaining the session and its actual-time budget."""
        async with self._lock:
            await self._recover()
            await self._roll_days()
            state = self._editable(plan_id)
            view = self.get_plan(plan_id)
            changed = "Playback changed. Refresh before skipping this track."
            if not track_token or view["seek"]["track_token"] != track_token:
                raise ValueError(changed)
            if "skip_track" not in view["actions"]:
                raise ValueError("There is no next track available right now.")
            session, progress = state["session"], state["progress"]
            config = session["config"]
            changes = cursor.next_track(progress, config)
            if "snapshot" in changes:
                # Resolve the next round before stopping the current audio.
                self._require_playlist_free(config)
                tracks = await self.playback.playlist_tracks(config["playlist_uri"])
                self._validate_tracks(tracks)
                changes.update(snapshot=tracks, track_count=len(tracks), track_name=tracks[0]["name"])

            return await self._move_track(state, view, changes, changed, skipping=True)

    async def _move_track(self, state, view, changes, changed, *, skipping):
        plan_id = state["id"]
        session, progress = state.get("session"), state["progress"]
        in_session = view["playback_state"] in ("Playing", "Paused")
        track_token = view["seek"]["track_token"]
        playing = view["playback_state"] == "Playing"
        if playing:
            active = self._active
            player_id = self._active_player(active)
            queue = await self.playback.queue(player_id)
            if (not self._owned(queue) or not queue.get("available", True)
                    or self._queue_item_id(queue) != active["identifiers"][active["index"]]
                    or queue.get("ended") or queue.get("state") != "playing"):
                raise ValueError(changed)
            if active.get("virtual_audio"):
                self._account(state, active, queue, 0)
                if not self.audio.run.model.can_redirect or cursor.seek_info(state)["track_token"] != track_token:
                    raise ValueError(changed)
            # Checkpoint only the confirmed position. Never seek to EOF or
            # charge the time spent rebuilding the queue to this session.
            await self._pause(Pause.PAUSED, checked_queue=queue)
            if not active.get("managed_generation"):
                try:
                    quiet = await self._quiet_output(player_id)
                except PlaybackError:
                    quiet = None
                if quiet is None:
                    self._retain_output_recovery(state, active)
                    raise PlaybackError("The receiver has not confirmed playback stopped. Progress is preserved.")

        if in_session and not sessions.resumable(session, self._now()):
            await self._roll_days()
            raise ValueError("This listening session has ended.")
        if cursor.seek_info(state)["track_token"] != track_token:
            raise ValueError(changed)
        progress.update(changes)
        progress.pop("seek_position_override", None)
        status = "Track skipped — playback remains paused" if skipping else (
            "Track selected — playback remains paused" if in_session else "Starting track selected")
        state["status"], state["error"] = status, ""
        self._save(state)
        self._event("track_skipped" if skipping else "track_selected", state, track_index=progress["track_index"],
                    round_index=progress["round_index"], remaining_seconds=progress["session_remaining"])
        if playing:
            try:
                await self._start(plan_id, continuing=True, require_idle=True, require_stop_confirmation=True)
            except Exception:
                # The next track is already saved. Never retry the move or
                # leave a half-prepared queue marked as playing.
                await self._failed_output_change(state, status=status)
                await self._roll_days()
                raise
        return self.get_plan(plan_id)

    async def seek(self, plan_id, position_seconds, track_token):
        state = self._plans.get(plan_id)
        with log_context(**self._context(state)):
            self._event("seek_requested", state, position_seconds=position_seconds if type(position_seconds) is int else None, level="DEBUG")
            try:
                result = await self._seek_impl(plan_id, position_seconds, track_token)
            except Exception as exc:
                self._event("seek_result", state, outcome="failed",
                            **self._failure_fields(exc, "seek_rejected_or_unconfirmed"))
                raise
            active = self._active if self._active and self._active["plan_id"] == plan_id else None
            self._event("seek_result", state, outcome="awaiting_player_confirmation" if active and active.get("seek_pending") else "saved_paused",
                        position_seconds=state["progress"]["position"])
            return result

    async def _seek_impl(self, plan_id, position_seconds, track_token):
        """Seek within one occurrence, without spending skipped listening time."""
        if type(position_seconds) is not int or position_seconds < 0:
            raise ValueError("Track position must be a non-negative whole number of seconds.")
        if not isinstance(track_token, str) or not track_token or len(track_token) > 128:
            raise ValueError("Provide the current track token before seeking.")
        async with self._lock:
            await self._recover()
            await self._roll_days()
            state = self._editable(plan_id)
            player_id = self._target_player(state)
            try:
                exposed = self.get_plan(plan_id)
                info = exposed["seek"]
                target = cursor.seek_target(info, track_token, position_seconds)
                active = self._active if self._active and self._active["plan_id"] == plan_id else None
                if exposed["playback_state"] == "Paused":
                    state["progress"].update(position=float(target), seek_position_override=True)
                    state["status"], state["error"] = "Track position saved — playback remains paused", ""
                    self._save(state)
                    return self.get_plan(plan_id)

                queue = await self.playback.queue(player_id)
                if not queue or not queue.get("available", True):
                    self._cached_player(player_id)["available"] = False
                    raise PlaybackError("The player is unavailable. Track position was not changed.")
                if not active or not self._owned(queue):
                    raise ValueError("Playback changed outside this plan. Refresh before seeking.")
                index = active["identifiers"].index(self._queue_item_id(queue))
                if index != active["index"] or queue.get("ended"):
                    raise ValueError("The track changed. Refresh its position before seeking.")
                if queue.get("state") != "playing":
                    raise ValueError("Wait until playback is ready, or pause before seeking.")
                self._account(state, active, queue, index)
                self._checkpoint(state, active, queue, index)
                if state["session"]["remaining_seconds"] <= .001:
                    await self._pause(Pause.FINISHED, finish=True)
                    raise ValueError("This listening session has ended.")
                if active.get("managed_generation") or active.get("virtual_audio"):
                    # A bare MA seek cannot fence old in-flight stream chunks.
                    # Stop this owned stream, then reuse the normal fresh queue
                    # + acknowledged permit path for this same occurrence.
                    self._require_managed_ready(player_id)
                    if active.get("virtual_audio") and (not self.audio.run.model.can_redirect
                            or cursor.seek_info(state)["track_token"] != track_token):
                        raise ValueError("The track changed. Refresh its position before seeking.")
                    await self._pause(Pause.PAUSED, checked_queue=queue)
                    if self.get_plan(plan_id)["seek"]["track_token"] != track_token:
                        raise ValueError("The track changed before the seek was confirmed. Refresh before seeking.")
                    state["progress"].update(position=float(target), seek_position_override=True)
                    state["status"] = "Track position saved — playback remains paused"
                    self._save(state)
                    await self._start(plan_id, continuing=True, require_idle=True,
                                      require_stop_confirmation=True)
                    state["status"], state["error"] = "Track position updated", ""
                    self._save(state)
                    return self.get_plan(plan_id)
                self._trace.trigger(active, "seek")
                request_started = self._monotonic()
                issued_at = time.time()
                try:
                    await self.playback.seek(player_id, target)
                    # MA has no expected-item argument on seek. Re-read after
                    # the operation so a natural transition during the request
                    # cannot be acknowledged as a seek of the old occurrence.
                    confirmed = await self.playback.queue(player_id)
                    if not confirmed or not confirmed.get("available", True):
                        self._cached_player(player_id)["available"] = False
                        raise PlaybackError("The player became unavailable before the seek was confirmed.")
                    if (not self._owned(confirmed) or confirmed.get("ended")
                            or self._queue_item_id(confirmed) != active["identifiers"][index]):
                        raise ValueError("The track changed before the seek was confirmed. Refresh before seeking.")
                except (PlaybackError, ValueError):
                    # A timeout can mean that MA applied the seek but lost its
                    # response. Freeze accounting and stop only our owned stream;
                    # do not invent a confirmed cursor from an uncertain command.
                    active["seek_pending"] = {"uncertain": True, "started": self._monotonic()}
                    self._hold_automatic()
                    self._save(state)
                    try:
                        await self._pause(Pause.SEEK_UNCERTAIN)
                    except PlaybackError:
                        # Keep guarded ownership so a later tick can finish the
                        # pause when MA becomes reachable again.
                        self._save(state)
                    raise
                now_mono = self._monotonic()
                state["progress"]["position"] = float(target)
                active.update(last_position=float(target), last_observed=now_mono,
                    last_playing=False, idle_at=None, account_index=index,
                    account_position=float(target), account_observed=now_mono,
                    account_wall=self._now(), account_credit=0.0, position_epoch=issued_at,
                    seek_pending={"target": target, "issued_at": issued_at, "started": now_mono,
                                  "request_started": request_started})
                state["status"], state["error"] = "Track position updated", ""
                self._save(state)
                return self.get_plan(plan_id)
            except (ValueError, PlaybackError) as exc:
                state["error"] = str(exc)
                self._save(state)
                raise

    def _consume_current_window(self, state):
        now = self._now()
        rule = state["config"]["days"][DAYS[now.weekday()]]
        start = consumable_start(now, rule)
        if start is not None:
            state["last_schedule"] = start.isoformat()
            state["daily"]["scheduled_pending"] = False

    async def control(self, plan_id, action):
        """Household controls share feedback even while the MA command is in flight."""
        if action not in ("play", "pause"):
            return await self.command(plan_id, action)
        if plan_id in self._control_requests:
            return self.get_plan(plan_id)
        view = self.get_plan(plan_id)
        if action == "play" and view["playback_state"] != "Paused" and not view.get("playback_transition"):
            return await self.command(plan_id, action)
        self._control_requests[plan_id] = action
        try:
            await self.command(plan_id, action)
        finally:
            del self._control_requests[plan_id]
        return self.get_plan(plan_id)

    async def command(self, plan_id, action):
        state = self._plans.get(plan_id)
        safe_action = action if action in ("play", "pause", "skip_today", "undo_skip", "reset") else "invalid"
        request_id = get_log_context().get("request_id") or uuid.uuid4().hex
        timing = {}
        if safe_action == "pause" and self.audio:
            timing = dict(pause_requested_monotonic=round(self._monotonic(), 3))
        with log_context(**self._context(state), request_id=request_id, **timing):
            self._event("command_requested", state, action=safe_action, level="DEBUG")
            try:
                result = await self._command_impl(plan_id, action)
            except Exception as exc:
                attempt = self._log_latest_attempts.get(plan_id) or {}
                correlation = attempt if safe_action == "play" and attempt.get("origin_request_id") == request_id else {}
                observation = self._command_observation(plan_id, "Unconfirmed")
                self._event("command_result", state, action=safe_action, outcome="failed", **observation,
                            **correlation, **self._failure_fields(exc, "command_rejected_or_unconfirmed"))
                raise
            observation = self._command_observation(plan_id, result["playback_state"])
            attempt = self._log_latest_attempts.get(plan_id) or {}
            correlation = attempt if safe_action == "play" and attempt.get("origin_request_id") == request_id else {}
            outcome = ("confirmed" if observation["playback_confirmed"] else "awaiting_confirmation") if safe_action == "play" and observation["application_state"] in ("Playing", "Starting") else "accepted"
            self._event("command_result", state, action=safe_action, outcome=outcome,
                        **observation, **correlation)
            return result

    async def _command_impl(self, plan_id, action):
        async with self._lock:
            await self._recover()
            await self._roll_days()
            state = self._editable(plan_id)
            change = self._playback_transition(plan_id)
            if change and action in ("play", "pause"):
                if change.phase(self._monotonic()) == "pending" or (
                        change.action == "pause" and action == "play"):
                    self._event("playback_control_ignored", state, action=action, reason="awaiting_confirmation")
                    return self.get_plan(plan_id)
                if action == change.action:
                    if action == "pause":
                        await self._retry_pause(change)
                    else:
                        # Continue observing the outstanding start. Rebuilding
                        # its queue here could replay the last few seconds.
                        change.started = self._monotonic()
                    return self.get_plan(plan_id)
            resume = sessions.resumable(state.get("session"), self._now())
            previous = self._active if self._active and self._active["plan_id"] == plan_id else None
            try:
                if self._pending_recovery and action in ("play", "reset"):
                    raise PlaybackError("Previous playback is still being recovered. Check its output device before starting or resetting a plan.")
                if action == "play":
                    if not self._target_player(state):
                        raise ValueError("Select an output device in Plan settings before starting playback.")
                    if state.get("skipped_date") == self._now().date().isoformat():
                        raise ValueError("Undo today's skip before starting playback.")
                    if state["progress"].get("completed"):
                        return self.get_plan(plan_id)
                    if self._active and self._active["plan_id"] == plan_id:
                        return self.get_plan(plan_id)
                    if not state["progress"].get("snapshot"):
                        self._require_playlist_free(state["config"], (state.get("session") or {}).get("config"))
                    target = self._target_player(state)
                    self._require_managed_ready(target)
                    try:
                        online = (await self.player_state(plan_id))["available"]
                    except PlaybackError:
                        # Some providers drop offline players from players/get.
                        # A successful catalog read distinguishes this from an MA outage.
                        devices = await self.playback.players()
                        online = any(row["player_id"] == target and row["available"] and row["enabled"]
                                     for row in devices)
                        if online:
                            raise
                    if not online:
                        raise OutputOffline("The selected output device is unavailable. Check the device before resuming.")
                    preloaded = None
                    if self._active:
                        preloaded = await self._preflight_start(state)
                        await self._pause(Pause.REPLACED)
                    await self._start(plan_id, tracks_override=preloaded)
                elif action in ("pause", "skip_today", "undo_skip", "reset"):
                    if self._active and self._active["plan_id"] == plan_id:
                        await self._pause(Pause.PAUSED, user_action=action)
                        self._hold_automatic()
                    self._consume_current_window(state)
                    if action == "skip_today":
                        state["skipped_date"] = self._now().date().isoformat()
                        state["status"] = "Skipped for today"
                    elif action == "undo_skip":
                        state.pop("skipped_date", None)
                        state["status"] = "Skip cleared — playback has not resumed"
                    elif action == "reset":
                        state["progress"], state["session"] = new_progress(), None
                        state["status"] = "Progress reset"
                    else:
                        state["status"] = "Paused"
                    state["error"] = ""
                    self._save(state)
                    self._event("plan_skip_changed" if action in ("skip_today", "undo_skip") else "progress_reset" if action == "reset" else "pause_recorded",
                                state, action=action, skipped=action == "skip_today", level="DEBUG" if action == "pause" else "INFO")
                else:
                    raise ValueError("Unknown playback command.")
                output = previous if action == "pause" else self._active
                if plan_id in self._control_requests and output and (action == "pause" or (action == "play" and resume)):
                    self._playback_transitions[plan_id] = PlaybackTransition(
                        action, self._active_player(output), state["session"]["id"],
                        tuple(output["identifiers"]), self._monotonic(), request_id=get_log_context().get("request_id"))
            except (ValueError, PlaybackError) as exc:
                if action == "play" and isinstance(exc, OutputOffline):
                    self._consume_current_window(state)
                state["error"] = str(exc)
                self._save(state)
                raise
            return self.get_plan(plan_id)

    async def _preflight_start(self, state):
        session = state.get("session")
        config = session["config"] if (session and session["status"] == "paused"
            and session["date"] == self._now().date().isoformat()
            and session["remaining_seconds"] > 0) else state["config"]
        if not config.get("player_id"):
            raise ValueError("Select an output device in Plan settings before starting playback.")
        if not config["playlist_uri"]:
            raise ValueError("Choose a playlist and save the plan first.")
        if (not (session and session["status"] == "paused" and session["remaining_seconds"] > 0)
                and config["manual_time_mode"] == "shared" and state["daily"]["remaining_seconds"] <= 0):
            raise ValueError("Today's listening target is complete.")
        player_id = config["player_id"]
        self._require_managed_ready(player_id)
        queue = await self.playback.queue(player_id)
        if not queue or not queue.get("available", True):
            self._cached_player(player_id)["available"] = False
            raise OutputOffline("The selected output device is unavailable. Check the device before resuming.")
        self._cached_player(player_id)["available"] = True
        tracks = state["progress"].get("snapshot") or await self.playback.playlist_tracks(config["playlist_uri"])
        self._validate_tracks(tracks)
        return copy.deepcopy(tracks)

    async def _start(self, plan_id, deadline=None, config_override=None, scheduled=False, continuing=False, tracks_override=None,
                     require_idle=False, require_stop_confirmation=False):
        state = self._plans.get(plan_id)
        context = get_log_context()
        attempt = {"start_attempt_id": uuid.uuid4().hex}
        if context.get("request_id") or context.get("origin_request_id"):
            attempt["origin_request_id"] = context.get("request_id") or context["origin_request_id"]
        if state:
            self._log_latest_attempts[plan_id] = attempt
        timing = {"start_monotonic": round(self._monotonic(), 3)} if self.audio else {}
        with log_context(**self._context(state), **attempt, **timing):
            try:
                return await self._start_impl(plan_id, deadline, config_override, scheduled, continuing,
                    tracks_override, require_idle, require_stop_confirmation)
            except Exception as exc:
                attempt = self._log_start_attempts.get(plan_id) or {}
                self._event("session_start_failed", state, session=attempt.get("session"),
                            player_id=attempt.get("player_id"), level="DEBUG", error_type=type(exc).__name__,
                            error=exc, reason="start_request_rejected_or_unconfirmed")
                raise
            finally:
                if self.audio and self.audio.streams.current and not (self._active or {}).get("virtual_audio"):
                    self.audio.stop()
                self._log_start_attempts.pop(plan_id, None)

    async def _announce(self, state, config, cue):
        language = decisions.cue_language(config)
        if language is None:
            return
        if not (ANNOUNCEMENT_DIR / f"{language}-{cue}.mp3").is_file():
            return
        player_id = config["player_id"]
        try:
            if self._managed(player_id):
                await self.managed_outputs.announce(player_id, language, cue)
            else:
                await self.playback.announce(player_id, language, cue)
        except (PlaybackError, ConnectionError, TimeoutError) as error:
            self._event("announcement_failed", state, level="WARNING", cue=cue, error_type=type(error).__name__)

    async def _start_impl(self, plan_id, deadline=None, config_override=None, scheduled=False, continuing=False, tracks_override=None,
                          require_idle=False, require_stop_confirmation=False):
        state = self._state(plan_id)
        self._ensure_day(state)
        session = state.get("session")
        now = self._now()
        resumable = sessions.resumable(session, now)
        daily_candidate = None
        if continuing or (resumable and not scheduled):
            config = copy.deepcopy(session["config"])
        else:
            config = copy.deepcopy(config_override or state["config"])
            session, daily_candidate = sessions.allocate(
                state["daily"], config, now, uuid.uuid4().hex, scheduled=scheduled)
        progress = state["progress"]
        self._log_start_attempts[plan_id] = {"session": session, "player_id": config.get("player_id")}
        self._event("session_start_requested", state, session=session, player_id=config.get("player_id"),
                    resumed=bool(resumable and not scheduled), continuing=bool(continuing), scheduled=bool(scheduled),
                    level="DEBUG")
        if not config.get("player_id"):
            raise ValueError("Select an output device in Plan settings before starting playback.")
        if not config["playlist_uri"]:
            raise ValueError("Choose a playlist and save the plan first.")
        if cursor.complete(progress, config):
            progress["completed"] = True
            session.update(status="ended", remaining_seconds=0.0)
            state["session"] = session
            state["status"] = "Completed — reset progress to start again"
            self._save(state)
            self._event("session_not_started", state, session=session, reason="learning_complete")
            return
        if session["remaining_seconds"] <= 0:
            session["status"] = "ended"
            state["session"] = session
            state["status"] = "Today's listening target is complete"
            self._save(state)
            self._event("session_not_started", state, session=session, reason="daily_target_complete")
            return
        self._require_managed_ready(config["player_id"])
        with log_context(plan_id=plan_id, session_id=session["id"],
                         player_id=opaque_id(config["player_id"])), capture_ma_timings() as calls:
            player_id = config["player_id"]
            queue = await self.playback.queue(player_id)
            if not queue or not queue.get("available", True):
                self._cached_player(player_id)["available"] = False
                raise OutputOffline("The selected output device is unavailable. Check the device before resuming.")
            self._cached_player(player_id)["available"] = True
            if (scheduled or require_idle) and queue.get("state") in ("playing", "buffering"):
                raise PlaybackError("The player is busy with other audio. This session was not started.")
            if require_idle and queue.get("state") not in ("idle", "paused"):
                raise PlaybackError("The new output did not confirm an idle state. Playback was not switched.")
            if not progress.get("snapshot"):
                progress["snapshot"] = tracks_override if tracks_override is not None else await self.playback.playlist_tracks(config["playlist_uri"])
                self._validate_tracks(progress["snapshot"])
            changes, entries, saved_position = cursor.prepare_batch(
                progress, config, continuing=continuing, limit=BATCH_SIZE)
            progress.update(changes)
            start_position = int(progress["position"])
            opening = decisions.opening_cue(continuing=continuing, scheduled=scheduled, resumable=resumable)
            virtual_uri = None
            fallback_reason = None
            if self.audio and not self._managed(player_id):
                # Preserve sub-second frame checkpoints in the virtual path. Legacy MA
                # starts still use prepare_batch's playable whole-second cursor.
                position = saved_position if 0 <= saved_position < entries[0]["duration"] else start_position
                preparing = self._monotonic()
                try:
                    virtual_uri = await self.audio.prepare(entries, progress, session,
                        daily_candidate or state["daily"], opening, position)
                except (DecodeError, ValueError, OSError, PlaybackError) as exc:
                    self.audio.stop()
                    fallback_reason = "source_not_ready"
                    self._event("audio_fallback", state, level="DEBUG", reason=fallback_reason,
                                error_type=type(exc).__name__)
                calls.update(prepare_started=round(preparing, 3),
                             prepare_ms=round((self._monotonic() - preparing) * 1000, 3))
                if virtual_uri:
                    progress["position"] = position
                    start_position = 0
            if virtual_uri and self._now().date().isoformat() != session["date"]:
                self.audio.stop()
                raise ValueError("This listening session has ended.")
            if not virtual_uri and int(saved_position) > start_position:
                self._event("resume_position_adjusted", state, session=session, reason="saved_cursor_at_eof",
                            track_index=progress["track_index"], repeat_index=progress["repeat_index"],
                            round_index=progress["round_index"], saved_position_seconds=saved_position,
                            position_seconds=start_position, duration_seconds=entries[0]["duration"])
            log_attempt = {key: value for key, value in get_log_context().items()
                           if key in ("start_attempt_id", "origin_request_id") and value}
            if require_idle or (self.audio and scheduled):
                # Recheck after preparing the saved sequence: the destination may
                # have been started by another controller since initial preflight.
                await self._preflight_output_change(player_id)
            if require_stop_confirmation:
                # Persist an intent before any destination queue mutation. A crash
                # or uncertain load response must wait for a quiet destination even
                # when MA has not yet returned queue-item ownership identifiers.
                now_mono = self._monotonic()
                self._active = {**log_attempt, "plan_id": plan_id, "session_id": session["id"], "round_index": progress["round_index"], "player_id": player_id, "config": config,
                    "entries": entries, "identifiers": [], "index": 0,
                    "last_position": progress["position"], "last_observed": now_mono,
                    "last_playing": False, "idle_at": None, "require_stop_confirmation": True,
                    "account_index": 0, "account_position": float(progress["position"]),
                    "account_observed": now_mono, "account_wall": self._now(), "account_credit": 0.0}
                self._save(state)
            if virtual_uri:
                try:
                    identifiers = await self.playback.prepare(player_id, [virtual_uri])
                except PlaybackError:
                    # Loading did not issue a play command. Only retry on a quiet destination.
                    self.audio.stop()
                    await self._preflight_output_change(player_id)
                    virtual_uri = None
                    progress.update(changes)
                    start_position = int(progress["position"])
                    fallback_reason = "virtual_load_failed"
                    self._event("audio_fallback", state, level="DEBUG", reason=fallback_reason)
            if not virtual_uri:
                identifiers = await self.playback.prepare(player_id, [entry["uri"] for entry in entries])
            # Prepare and confirm the entire content queue before speaking. The
            # accounting clock and the managed stream permit start after the cue.
            if opening and not virtual_uri:
                await self._announce(state, config, "start")
            managed = {}
            if self._managed(player_id):
                permit = await self.managed_outputs.prepare_start(player_id, plan_id, session["id"],
                    log_attempt.get("start_attempt_id") or uuid.uuid4().hex)
                if (not isinstance(permit, dict)
                        or not all(isinstance(permit.get(key), str) and permit[key] for key in ("generation", "permit_id"))):
                    raise PlaybackError("The local receiver did not confirm its audio permission.")
                managed = {"managed_generation": permit["generation"], "managed_permit_id": permit["permit_id"],
                    "managed_started": self._monotonic(), "managed_start_position": float(start_position),
                    "managed_charged": 0.0}
                if not self.managed_outputs.ready(player_id, permit["generation"]):
                    await self.managed_outputs.revoke(player_id, permit["generation"], permit["permit_id"])
                    raise OutputOffline("Open the local receiver and enable audio before starting playback.")
            if (continuing or virtual_uri) and session["date"] != self._now().date().isoformat():
                # Queue preparation can span midnight. Never start yesterday's
                # remaining audio against today's listening budget.
                if managed:
                    await self.managed_outputs.revoke(player_id, managed["managed_generation"], managed["managed_permit_id"])
                raise ValueError("This listening session has ended.")
            state["session"] = session
            if daily_candidate is not None:
                state["daily"] = daily_candidate
            now_mono = self._monotonic()
            self._active = {**log_attempt, **managed, "plan_id": plan_id, "session_id": session["id"], "round_index": progress["round_index"], "player_id": player_id, "config": config, "entries": entries,
                            "identifiers": identifiers, "index": 0, "last_position": progress["position"],
                            "last_observed": now_mono, "last_playing": False, "idle_at": None,
                            "account_index": 0, "account_position": float(progress["position"]),
                            "account_observed": now_mono, "account_wall": self._now(), "account_credit": 0.0}
            if virtual_uri:
                self._active.update(virtual_audio=True, entries=[entries[0]], require_stop_confirmation=True)
            elif fallback_reason:
                self._active["audio_fallback"] = fallback_reason
            if require_stop_confirmation:
                self._active["require_stop_confirmation"] = True
            session["status"] = "playing"
            progress.update(track_name=entries[0]["name"], track_count=len(progress["snapshot"]), was_running=True,
                            session_date=session["date"], session_remaining=session["remaining_seconds"])
            self._save(state)
            try:
                await self.playback.start(player_id, start_position)
                acknowledged = self._monotonic()
                self._active["last_playing"] = True
                progress.pop("seek_position_override", None)
            except Exception:
                state["status"] = "Playback request unconfirmed — checking player"
                self._save(state)
                raise
            if not continuing and not scheduled:
                self._automatic_hold = None
            state["status"], state["error"] = "Starting playback", ""
            self._save(state)
            if resumable and not scheduled and (not continuing or start_position):
                self._trace.trigger(self._active, "resume")
            self._event("session_start_acknowledged", state, active=self._active,
                        confirmation="ma_command_acknowledged", position_seconds=start_position,
                        continuing=continuing, track_index=progress["track_index"],
                        monotonic=round(acknowledged, 3), startup=calls, level="INFO" if virtual_uri else "DEBUG")

    @staticmethod
    def _queue_item_id(queue):
        return queue.get("item_id")

    def _owned(self, queue):
        return self._active and queue and self._queue_item_id(queue) in self._active["identifiers"]

    def _position(self, queue, entry, *, not_before=None):
        position = max(0.0, float(queue.get("elapsed_time") or 0))
        updated = queue.get("local_sample_time", queue.get("elapsed_time_last_updated"))
        if queue.get("state") == "playing" and updated:
            reported = float(updated)
            if not_before is None or reported >= not_before:
                age = max(0.0, time.time()-reported)
                position += age*float(queue.get("playback_speed") or 1)
        elif queue.get("state") != "playing":
            position = max(position, float(queue.get("resume_pos") or 0))
        return min(position, float(entry["duration"]))

    def _observe_position(self, state, active, queue, index, position, *, elapsed, seek_confirmed=False):
        """Only trusted movement may advance either the bookmark or the timer."""
        speed = float(queue.get("playback_speed") or 1)
        prior, available, expected = cursor.position_limit(active, index, elapsed, speed)
        limit = max(prior, expected + 3.0)
        raw = float(queue.get("elapsed_time") or 0)
        reason = None
        if not active.get("managed_generation") and not seek_confirmed:
            if max(position, raw) > limit:
                reason = "ahead"
            elif position < prior - 3.0:
                reason = "behind"
        if not reason and queue.get("state") == "playing" and position <= prior and available >= 5:
            reason = "stalled"
        if not reason and speed != 1.0:
            reason = "non_unit_speed"
        issue = active.get("position_issue")
        rejected = reason in ("ahead", "behind")
        accepted = prior if rejected else position
        # Reset for explicit seeks and receivers with their own render clock.
        active["position_slack"] = (0.0 if seek_confirmed or active.get("managed_generation")
                                   else expected - max(prior, accepted))
        if reason != issue:
            if reason and active is self._active:
                self._trace.trigger(active, reason)
            self._event("playback.position", state, active=active,
                        level="WARNING" if reason else "INFO",
                        reason=reason or "recovered",
                        queue_index=index, track_index=active["entries"][index]["track_index"],
                        reported_seconds=raw, reported_at=queue.get("elapsed_time_last_updated"),
                        playback_speed=reported_number(queue.get("playback_speed")), effective_speed=speed,
                        prior_seconds=round(prior, 3),
                        projected_seconds=round(position, 3), limit_seconds=round(limit, 3),
                        elapsed_seconds=round(elapsed, 3), credit_seconds=round(available, 3),
                        playback_state=queue.get("state"), rejected=rejected,
                        accepted_seconds=round(max(prior, accepted), 3),
                        remaining_seconds=round(state["session"]["remaining_seconds"], 3))
        active["position_issue"] = reason
        return accepted

    def _checkpoint(self, state, active, queue, index):
        if active.get("virtual_audio") or active.get("seek_pending"):
            return float(state["progress"]["position"])
        entry = active["entries"][index]
        # Live checkpoints share the exact accepted sample with accounting.
        # Startup recovery has no current-process monotonic time baseline.
        if index == active.get("account_index") and (
                active is self._active or active.get("position_issue") in ("ahead", "behind")):
            position = active["account_position"]
        else:
            position = self._position(queue, entry, not_before=active.get("position_epoch"))
            position = self._managed_position(active, index, position)
            # A crash can precede the first poll of a newly prepared queue.
            # Check the snapshot against wall time without spending any budget
            # or reusing a monotonic timestamp from a previous process.
            wall = active.get("account_wall")
            if wall and index == active.get("account_index") and state.get("session"):
                if isinstance(wall, str):
                    wall = datetime.fromisoformat(wall)
                elapsed = max(0.0, (self._now() - wall).total_seconds())
                position = self._observe_position(state, active.copy(), queue, index, position, elapsed=elapsed)
        changes = cursor.checkpoint(active, index, position, state.get("session"))
        state["progress"].update(changes)
        return changes["position"]

    def _account(self, state, active, queue, index, *, ended=False, seek_confirmed=False, final_sample=False):
        if active.get("seek_pending"):
            return
        session = state.get("session")
        if not session or session["status"] != "playing":
            return
        if active.get("virtual_audio"):
            run = self.audio.run
            previous_heard = run.model.heard
            now, mono = self._now(), self._monotonic()
            run.observe(state, active, queue, now, mono)
            self._trace.audio_sample(active, run, queue, now, mono, previous_heard, final=final_sample)
            progress = state["progress"]
            active["entries"][0] = {**progress["snapshot"][progress["track_index"]],
                                     "track_index": progress["track_index"], "repeat_index": progress["repeat_index"]}
            return mono
        position = float(active["entries"][index]["duration"]) if ended else self._position(
            queue, active["entries"][index], not_before=active.get("position_epoch"))
        position = self._managed_position(active, index, position)
        now_mono = self._monotonic()
        elapsed = max(0.0, now_mono - active.get("account_observed", now_mono))
        if not ended:
            position = self._observe_position(state, active, queue, index, position,
                                              elapsed=elapsed, seek_confirmed=seek_confirmed)
        remaining, daily, anchors = sessions.account(
            session, state["daily"], active, index, position, now=self._now(),
            monotonic=now_mono, rendered=self._managed_rendered(active))
        active.update(anchors)
        state["daily"].update(daily)
        session["remaining_seconds"] = state["progress"]["session_remaining"] = remaining

    async def _pause(self, cause: Pause, *, finish=False, user_action=None, hold=False, checked_queue=None):
        active = self._active
        if not active:
            return
        state = self._state(active["plan_id"])
        player_id = self._active_player(active)
        status = presentation.PAUSE_STATUS[cause]
        reason = cause.reason(user_action)
        virtual = active.get("virtual_audio")
        timing = {"begin": round(self._monotonic(), 3)} if virtual else {}
        sampled = None
        before_pause = self._trace.pause(active) if not finish else []
        self._event("session_pause_requested", state, active=active, reason=reason, finish=finish,
                    level="INFO" if virtual else "DEBUG", **timing)
        await self._revoke_managed(active)
        managed = bool(active.get("managed_generation"))
        try:
            # Managed receivers must be queried again after permit revocation.
            queue = await self.playback.queue(player_id) if managed or checked_queue is None else checked_queue
        except (PlaybackError, ValueError):
            if managed:
                self._retain_managed_stop(state, active)
            raise
        if managed and (not queue or not queue.get("available", True)):
            self._retain_managed_stop(state, active)
            raise PlaybackError("The receiver has not confirmed playback stopped. Progress is preserved.")
        if managed and queue.get("state") not in ("idle", "paused", "playing", "buffering"):
            self._retain_managed_stop(state, active)
            raise PlaybackError("The receiver has not confirmed playback stopped. Progress is preserved.")
        confirmation = "ownership_released"
        output_state = "unknown" if not queue or not queue.get("available", True) else "not_owned"
        stop_confirmed = False
        if self._owned(queue):
            index = active["identifiers"].index(self._queue_item_id(queue))
            if queue.get("available", True) and not queue.get("ended") and index == active["index"]:
                sampled = self._account(state, active, queue, index, final_sample=True)
                self._checkpoint(state, active, queue, index)
            if queue.get("state") in ("playing", "buffering"):
                try:
                    if virtual:
                        sent = self._monotonic()
                        timing["sent"] = round(sent, 3)
                    await self.playback.pause(player_id)
                    if virtual:
                        ack = self._monotonic()
                        timing.update(ack=round(ack, 3), ma_pause_ms=round((ack - sent) * 1000, 3))
                except (PlaybackError, ValueError):
                    if not managed:
                        raise
                if managed:
                    try:
                        quiet = await self._quiet_output(player_id)
                    except (PlaybackError, ValueError):
                        quiet = None
                    if quiet is None:
                        self._retain_managed_stop(state, active)
                        raise PlaybackError("The receiver has not confirmed playback stopped. Progress is preserved.")
                    confirmation, output_state, stop_confirmed = "owned_queue_quiet", quiet["state"], True
                else:
                    confirmation = "ma_pause_acknowledged"
                    output_state = "unconfirmed" if queue.get("available", True) else "unknown"
            else:
                if queue.get("available", True) and queue.get("state") in ("idle", "paused"):
                    confirmation, output_state, stop_confirmed = "owned_queue_quiet", queue["state"], True
                elif queue.get("available", True):
                    confirmation, output_state = "owned_queue_state_unconfirmed", "unknown"
                else:
                    confirmation = "output_unavailable"
            if managed and not stop_confirmed:
                self._retain_managed_stop(state, active)
                raise PlaybackError("The receiver has not confirmed playback stopped. Progress is preserved.")
        state["progress"]["was_running"] = False
        session = state.get("session")
        if session:
            session.update(sessions.stopped(session, finish=finish))
            state["progress"]["session_remaining"] = session["remaining_seconds"]
        state["status"] = status
        if active.get("virtual_audio") and self.audio.run.model.completed:
            # Stopping an outro must not restart the final episode next time.
            state["progress"].update(cursor.advance(state["progress"], self.audio.run.entries[-1], active["config"]))
        self._release_audio(active, retain=not finish and cause == Pause.PAUSED)
        self._active = None
        if hold:
            self._consume_current_window(state)
            self._hold_automatic()
        # Explicit user actions finish skip/reset/window changes and save the
        # complete command synchronously in _command_impl, before yielding.
        if user_action is None:
            self._save(state)
        if virtual:
            logged = self._monotonic()
            timing["logged"] = round(logged, 3)
            if sampled is not None:
                timing.update(sample=round(sampled, 3), sample_age_ms=round((logged - sampled) * 1000, 3))
        if active.get("logged_occurrence"):
            self._event("track_suspended", state, active=active, reason=reason,
                        **self._occurrence_fields(state, active, active.get("logged_queue_index", active["index"]), state["progress"]["position"]))
        self._event("session_ended" if session and session["status"] == "ended" else "session_paused", state,
                    active=active, reason=reason, confirmation=confirmation,
                    checkpoint="pending" if user_action is not None else "committed",
                    output_state=output_state, stop_confirmed=stop_confirmed,
                    **({"pause_timing": timing} if timing else {}),
                    **({"trace_before": before_pause} if before_pause else {}),
                    **({"action": user_action} if user_action is not None else {}))

    def _plausible_completion(self, active, target_index, include_target=False, *, drained_tail=False):
        return decisions.plausible_completion(active, target_index, include_target=include_target,
            drained_tail=drained_tail, rendered=self._managed_rendered(active), now=self._monotonic())

    async def _roll_days(self):
        if self._active:
            state = self._state(self._active["plan_id"])
            if state["session"]["date"] != self._now().date().isoformat():
                await self._pause(Pause.DAY, finish=True)
        for state in self._plans.values():
            old_date = (state.get("daily") or {}).get("date")
            self._ensure_day(state)
            # Also check on the first tick after a restart, when the daily
            # budget may already have rolled over during engine bootstrap.
            resumed = (not state.get("archived") and not state["config"]["enabled"]
                       and state.get("resume_on") and state["resume_on"] <= state["daily"]["date"])
            if resumed:
                state.update(lifecycle.schedule_change(state, True))
            if resumed or old_date != state["daily"]["date"]:
                self._save(state)
            if resumed:
                self._event("plan_schedule_changed", state, enabled=True, reason="resume_date",
                            revision=state["revision"])
            if old_date != state["daily"]["date"]:
                self._event("listening_day_rolled", state, previous_date=old_date,
                            session_date=state["daily"]["date"], reason="local_day_boundary")

    async def _poll(self):
        active = self._active
        with log_context(**self._context(active=active)):
            return await self._poll_impl()

    async def _poll_audio(self, state, active, queue):
        run = self.audio.run
        stream = self.audio.streams.current
        if not stream or stream.failed or self.audio.streams.clock() >= stream.expires:
            await self._pause(Pause.EARLY_END, hold=True, checked_queue=queue)
            self._event("audio_stream_failed", state, level="WARNING", reason="source_read_failed")
            return
        old = run.phase
        previous = run.model.position
        self._account(state, active, queue, 0)
        now = self._monotonic()
        if run.model.position > previous:
            active["audio_moved"] = now
        elif now - active.setdefault("audio_moved", now) >= 25 and not run.model.ended:
            await self._pause(Pause.EARLY_END, hold=True, checked_queue=queue)
            self._event("audio_stream_failed", state, level="WARNING", reason="stalled")
            return
        if run.model.ended:
            if queue.get("state") in ("playing", "buffering") and not queue.get("ended"):
                # A duration report may arrive before the device drains the cue.
                # Wait for the owned queue to end. Never interrupt a replacement.
                if now - active.setdefault("audio_drain", now) < 8:
                    self._save(state, force=run.phase != old)
                    return
                await self.playback.pause(self._active_player(active))
            progress = state["progress"]
            if run.model.completed:
                progress.update(cursor.advance(progress, run.entries[-1], active["config"]))
            progress.update(was_running=False, session_remaining=0.0)
            state["session"].update(status="ended", remaining_seconds=0.0)
            state["status"] = "Completed" if run.model.completed else "Session finished"
            self._release_audio(active)
            self._active = None
            self._save(state)
            if run.model.completed:
                self._event("learning_completed", state, active=active, reason="playlist_round_target_complete",
                            round_index=progress["round_index"], completed=True)
            self._event("session_ended", state, active=active,
                        reason="learning_complete" if run.model.completed else "time_budget_exhausted")
            return
        if queue.get("state") == "playing" and not queue.get("ended"):
            active["idle_at"] = None
            if run.phase in ("body", "fade"):
                self._confirm_occurrence(state, active, queue, 0)
            state["status"] = "Playing"
        else:
            if active["idle_at"] is None:
                active["idle_at"] = now
            if now - active["idle_at"] > 7:
                await self._pause(Pause.EARLY_END, hold=True, checked_queue=queue)
                return
            state["status"] = "Buffering — listening timer paused"
        self._save(state, force=run.phase != old)

    async def _poll_impl(self):
        active = self._active
        if not active:
            return
        state = self._state(active["plan_id"])
        player_id = self._active_player(active)
        if active.get("managed_generation") and (not self.managed_outputs
                or not self.managed_outputs.ready(player_id, active["managed_generation"])):
            await self._managed_output_lost(player_id, active["managed_generation"], "lease_expired")
            return
        queue = await self.playback.queue(player_id)
        if active.get("managed_generation") and (not self.managed_outputs
                or not self.managed_outputs.ready(player_id, active["managed_generation"])):
            await self._managed_output_lost(player_id, active["managed_generation"], "connection_lost")
            return
        ownership = decisions.queue_state(queue, active["identifiers"])
        if ownership == "unavailable":
            if active.get("virtual_audio"):
                self._retain_output_recovery(state, active)
                return
            if active.get("managed_generation"):
                await self._managed_output_lost(player_id, active["managed_generation"],
                                               "ma_unavailable", force=True)
                return
            active["logged_observed_state"] = "unavailable"
            if not active.get("availability_wait"):
                self._event("player_unavailable", state, active=active, level="WARNING",
                            reason="output_offline", throttle_key="player-offline:"+state["id"], throttle_seconds=60)
            # An offline receiver can retain a stale playing state and timestamp.
            # Keep ownership, but neither extrapolate its cursor nor grant timing
            # credit for the interval in which playback cannot be confirmed.
            active.update(availability_wait=True, account_credit=0.0,
                          account_observed=self._monotonic(), account_wall=self._now(),
                          position_epoch=time.time(), idle_at=None)
            self._cached_player(player_id)["available"] = False
            state["status"] = "Waiting for player — listening timer paused"
            state["error"] = "The player is unavailable. Saved listening time is preserved."
            self._save(state, force=False)
            return
        if ownership == "foreign":
            self._release_audio(active)
            await self._revoke_managed(active)
            self._event("playback_ownership_lost", state, active=active, level="WARNING",
                        reason="foreign_or_replaced_queue_item")
            state["status"] = "Paused: playback was changed outside this plan"
            self._consume_current_window(state)
            self._hold_automatic()
            state["progress"]["was_running"] = False
            state["session"]["status"] = "paused"
            self._active = None
            self._save(state)
            return
        active["logged_observed_state"] = queue.get("state", "unknown")
        if active.get("virtual_audio"):
            await self._poll_audio(state, active, queue)
            return
        index = active["identifiers"].index(self._queue_item_id(queue))
        self._trace.observe(active, index, queue, queue.get("audio"))
        rendered = self._managed_rendered(active)
        drained_tail = self._managed_drained_tail(active, queue, index)
        if rendered is not None:
            boundary = decisions.managed_distance(active, index,
                float(active["entries"][index]["duration"]) if queue.get("ended") else 0.0)
            if rendered+1e-6 < boundary and not drained_tail:
                # MA can announce a queued next item/EOF before that audio has
                # reached the renderer. Wait for bounded fresh evidence instead
                # of awarding a play/round or pausing an otherwise valid stream.
                active["logged_observed_state"] = "awaiting_receiver_audio"
                state["status"] = "Waiting for receiver audio — listening timer paused"
                self._save(state, force=False)
                return
        now_mono = self._monotonic()
        pending_seek = active.get("seek_pending")
        if pending_seek:
            cause, position = decisions.seek_observation(pending_seek, queue, index == active["index"], now_mono)
            if cause is Pause.SEEK_UNCERTAIN:
                await self._pause(cause)
                return
            if cause is Pause.SEEK_EXPIRED:
                self._hold_automatic()
                await self._pause(cause)
                state["error"] = "The player did not confirm the requested position. Resume when ready."
                self._save(state)
                return
            if position is None:
                active.update(account_credit=0.0, account_observed=now_mono, account_wall=self._now())
                self._save(state, force=False)
                return
            active.pop("seek_pending", None)
            self._trace.trigger(active, "seek_confirmed")
            self._event("seek_confirmed", state, active=active,
                        position_seconds=position, confirmation="fresh_owned_queue_position",
                        target_seconds=pending_seek["target"],
                        elapsed_seconds=round(now_mono-pending_seek.get("request_started", pending_seek["started"]), 3))
            active.update(last_position=position, last_observed=now_mono,
                          last_playing=True, idle_at=None)
        if active.pop("availability_wait", False):
            self._trace.trigger(active, "reconnected")
            self._event("player_reconnected", state, active=active,
                        reason="output_available", cursor_changed=index != active["index"] or bool(queue.get("ended")))
            active["position_epoch"] = time.time()
            active.update(account_credit=0.0, account_observed=now_mono, account_wall=self._now(), idle_at=None)
            self._cached_player(player_id)["available"] = True
            state["error"] = ""
            if index != active["index"] or queue.get("ended"):
                # Never infer completed plays from a queue that advanced while the
                # player was unavailable; retain the last confirmed occurrence.
                await self._pause(Pause.RECONNECTED, hold=True)
                return
            position = self._position(queue, active["entries"][index], not_before=active["position_epoch"])
            active["position_slack"] = 0.0
            position = self._observe_position(state, active, queue, index, position, elapsed=0.0)
            active.update(account_index=index, account_position=position, last_position=position,
                          last_observed=now_mono, last_playing=queue.get("state") == "playing")
        if queue.get("state") != "playing" and active["idle_at"] is None:
            active["idle_at"] = now_mono
        elif queue.get("state") == "playing":
            active["idle_at"] = None
        if queue.get("ended"):
            last = len(active["entries"])-1
            if index != last or not self._plausible_completion(active, last, include_target=True,
                                                              drained_tail=drained_tail):
                await self._pause(Pause.EARLY_END, hold=True)
                return
            changes = cursor.advance(state["progress"], active["entries"][-1], active["config"])
            if (changes.get("snapshot") == [] and not changes.get("completed")
                    and self._playlist_busy(active["config"])):
                # Only a new round needs the live catalog. Keep the current
                # occurrence until the next tick can read the complete list.
                return
            self._account(state, active, queue, index, ended=True)
            await self._revoke_managed(active)
            self._log_completed_occurrence(state, active, active["index"], target_index=index if index != active["index"] else None)
            progress = state["progress"]
            progress.update(changes)
            self._active = None
            result = decisions.batch_result(progress["completed"], state["session"]["remaining_seconds"])
            if result == "complete":
                state["session"].update(status="ended", remaining_seconds=0.0)
                state["status"] = "Completed"
                self._save(state)
                self._event("learning_completed", state, active=active, reason="playlist_round_target_complete",
                            round_index=progress["round_index"], completed=True)
                self._event("session_ended", state, active=active, reason="learning_complete")
            elif result == "continue":
                self._save(state)
                await self._start(state["id"], continuing=True)
                return
            else:
                state["session"]["status"] = "ended"
                state["status"] = "Session finished"
                self._save(state)
                self._event("session_ended", state, active=active, reason="time_budget_exhausted")
            await self._announce(state, active["config"], result)
            return
        changed_item = index != active["index"]
        if changed_item:
            if not self._plausible_completion(active, index):
                await self._pause(Pause.TRACK_CHANGED, hold=True)
                return
            self._log_completed_occurrence(state, active, active["index"], target_index=index)
            active["index"] = index
        self._account(state, active, queue, index, seek_confirmed=bool(pending_seek))
        position = self._checkpoint(state, active, queue, index)
        trusted = active.get("position_issue") not in ("ahead", "behind")
        if trusted:
            self._confirm_occurrence(state, active, queue, index)
        if state["session"]["remaining_seconds"] <= .001:
            await self._pause(Pause.FINISHED, finish=True)
            await self._announce(state, active["config"], "end")
            return
        if queue.get("state") == "playing" and (rendered is None or rendered > 0):
            if changed_item or trusted:
                active.update(last_position=position, last_observed=now_mono, last_playing=True, idle_at=None)
            state["status"] = "Playing"
            self._transition(("stream", state["id"], state["session"]["id"]), "playing",
                             "playback_state_changed", state, active=active, reason="owned_queue_playing", level="DEBUG")
        elif queue.get("state") == "playing":
            active["logged_observed_state"] = "awaiting_receiver_audio"
            state["status"] = "Waiting for receiver audio — listening timer paused"
        elif queue.get("state") == "buffering":
            state["status"] = "Buffering — listening timer paused"
            self._transition(("stream", state["id"], state["session"]["id"]), "buffering",
                             "playback_state_changed", state, active=active, reason="owned_queue_buffering", level="DEBUG")
        elif active["idle_at"] is not None and now_mono-active["idle_at"] > 7:
            self._consume_current_window(state)
            self._hold_automatic()
            await self._pause(Pause.PAUSED)
            return
        self._save(state, force=changed_item)

    async def _schedule(self):
        # A previously owned offline queue may still be playing. Establish its
        # stopped state before another output can receive an automatic session.
        scan = self._now()
        if self._last_schedule_scan is not None:
            interval = scan.timestamp() - self._last_schedule_scan.timestamp()
            if interval >= SLOW_TICK_SECONDS:
                log_event("scheduler.scan_gap", level="WARNING", interval_seconds=round(interval, 3),
                          previous_scan=self._last_schedule_scan.isoformat(), current_scan=scan.isoformat())
        self._last_schedule_scan = scan
        self._log_schedule_candidates()
        if self._pending_recovery:
            return
        now = self._now()
        for plan_id, state in self._plans.items():
            config, progress, daily = state["config"], state["progress"], state["daily"]
            if state.get("archived") or not config["enabled"] or progress["completed"] or state.get("skipped_date") == now.date().isoformat():
                continue
            rule = config["days"][DAYS[now.weekday()]]
            if not rule["enabled"]:
                continue
            pending = daily.get("scheduled_pending", False)
            start = due_start(now, rule, last_schedule=state.get("last_schedule"), pending=pending)
            if start is None:
                continue
            key = start.isoformat()
            if not pending:
                state["last_schedule"] = key
                daily = state["daily"] = sessions.daily_budget(daily, config, now, initialize=True)
                if self._automatic_hold and start <= datetime.fromisoformat(self._automatic_hold):
                    self._save(state)
                    continue
                if self._active or self._playlist_busy(config):
                    if self._playlist_busy(config):
                        self._event("schedule_deferred", state, reason="playlist_reserved")
                    daily["scheduled_pending"] = True
                    daily["pending_config"] = copy.deepcopy(config)
                    daily["pending_start"] = key
                    self._save(state)
                    continue
            if self._active or self._playlist_busy(daily.get("pending_config") or config):
                continue
            pending_start = datetime.fromisoformat(daily.get("pending_start", key))
            if self._automatic_hold and pending_start <= datetime.fromisoformat(self._automatic_hold):
                continue
            daily["scheduled_pending"] = False
            if daily["remaining_seconds"] <= 0:
                self._save(state)
                continue
            daily["scheduled_started"] = True
            snapshot = daily.pop("pending_config", None) or config
            self._save(state)
            try:
                self._event("schedule_start_requested", state, scheduled_start=pending_start.isoformat(),
                            monotonic=round(self._monotonic(), 3),
                            delay_seconds=round(self._now().timestamp() - pending_start.timestamp(), 3),
                            was_deferred=pending)
                await self._start(plan_id, scheduled=True, config_override=snapshot)
                self._event("schedule_start_result", state, outcome="requested" if self._active and self._active["plan_id"] == plan_id else "not_started")
            except (PlaybackError, ValueError) as exc:
                state["status"], state["error"] = "Session could not start", str(exc)
                self._save(state)
                self._event("schedule_start_result", state, outcome="failed",
                            **self._failure_fields(exc, "scheduled_start_rejected_or_unconfirmed"))
            break

    def _playlist_busy(self, config):
        return queries.config_key(config) in self._library_keys

    def _require_playlist_free(self, *configs):
        if any(self._playlist_busy(config) for config in configs):
            self._event("library.conflict", reason="playlist_reserved", operation=self._library_operation)
            raise ValueError("The playlist cannot be checked right now. Try again shortly.")

    @asynccontextmanager
    async def library_operation(self, operation, keys):
        # Library serializes its writers. Claim all aliases atomically with
        # plan edits, then yield without holding the playback lock.
        async with self._lock:
            if self._library_operation is not None or not keys:
                raise RuntimeError("Invalid playlist reservation")
            for ticket in self._validations.values():
                if ticket["keys"].intersection(keys):
                    ticket["stale"] = True
            self._library_operation, self._library_keys = operation, keys
        try:
            yield
        finally:
            # Same event loop. Cancellation cannot interrupt release.
            self._library_operation, self._library_keys = None, frozenset()

    async def tick(self):
        self._tick_stage = "lock"
        waiting = self._monotonic()
        owner = self._library_operation
        async with self._lock:
            wait = self._monotonic() - waiting
            if wait >= SLOW_TICK_SECONDS:
                log_event("scheduler.lock_wait", level="WARNING", wait_seconds=round(wait, 3),
                          library_operation_at_start=owner)
            if self._checkpoints.failed:
                raise RuntimeError("Reload required after an interrupted checkpoint.")
            if self.cutover and self.cutover.pause_scheduler(
                    self._plans.values(), self._now(), self._automatic_hold,
                    active=bool(self._active), recovering=bool(self._pending_recovery),
                    editing=bool(self._library_operation)):
                return
            try:
                for stage, action in (("recover", self._recover), ("roll_days", self._roll_days),
                                      ("poll", self._poll), ("schedule", self._schedule)):
                    self._tick_stage = stage
                    started = self._monotonic()
                    try:
                        await action()
                    finally:
                        elapsed = self._monotonic() - started
                        if elapsed >= SLOW_TICK_SECONDS:
                            self._event("scheduler.slow_phase", active=self._active or self._pending_recovery,
                                        level="WARNING", stage=stage, elapsed_seconds=round(elapsed, 3))
            except (PlaybackError, ValueError) as exc:
                if self._active:
                    state = self._state(self._active["plan_id"])
                    state["error"] = str(exc)
                    state["status"] = "Connection interrupted — progress saved"
                    self._save(state)
                active = self._active or self._pending_recovery
                self._event("engine_poll_failed", active=active, stage=self._tick_stage,
                            throttle_key="engine-poll:"+str((active or {}).get("plan_id", "none")), throttle_seconds=60,
                            **self._failure_fields(exc, "ma_or_state_update_failed"))

        await self._observe_controls()

    def scheduler_ready(self):
        # The monotonic heartbeat measures loop progress, not MA availability.
        return (not self._closed and not self._checkpoints.failed and self._last_tick is not None
                and self._monotonic() - self._last_tick < STALE_TICK_SECONDS)

    def _log_tick_problem(self, event, started, **fields):
        self._event(event, level="ERROR", active=self._active or self._pending_recovery,
                    elapsed_seconds=round(self._monotonic() - started, 3), stage=self._tick_stage,
                    library_operation=self._library_operation, **fields)

    async def run(self):
        loop = asyncio.get_running_loop()
        while not self._closed:
            started = self._monotonic()
            previous = self._last_tick
            gap = 0 if previous is None else started - previous
            if gap >= SLOW_TICK_SECONDS:
                log_event("scheduler.gap", level="WARNING", seconds_since_last_tick=round(gap, 3))
            self._tick_stage = "starting"
            # Report a stuck cycle even when nobody polls /health.
            alarm = loop.call_later(max(0, STALE_TICK_SECONDS - gap), self._log_tick_problem,
                                    "scheduler.stalled", started)
            deadline = asyncio.timeout(TICK_TIMEOUT_SECONDS)
            try:
                async with deadline:
                    await self.tick()
            except Exception as error:
                self._log_tick_problem("scheduler.failed", started, timed_out=deadline.expired(),
                                       error_type=type(error).__name__)
                raise
            finally:
                alarm.cancel()
            self._last_tick = self._monotonic()
            elapsed = self._last_tick - started
            if previous is None or elapsed + gap >= STALE_TICK_SECONDS:
                log_event("scheduler.ready", reason="first_tick" if previous is None else "heartbeat_restored",
                          elapsed_seconds=round(elapsed, 3), recovery_pending=bool(self._pending_recovery))
            await asyncio.sleep(1)

    async def close(self):
        self._closed = True
        await self._trace.close()
        async with self._lock:
            if self._checkpoints.failed:
                if self.audio:
                    self.audio.stop()
                return
            if self._active:
                closing_state = self._state(self._active["plan_id"])
                try:
                    await self._pause(Pause.SHUTDOWN, hold=True)
                except (PlaybackError, ValueError):
                    # A managed stop can already have moved active ownership
                    # into durable recovery before reporting an unconfirmed
                    # pause. Cleanup must not dereference the now-empty slot.
                    self._save(closing_state)
            if self.audio:
                self.audio.stop()
            paused = [state for state in self._plans.values()
                      if state.get("session") and state["session"]["status"] == "paused"]
            if paused:
                self._hold_automatic()
                for state in paused:
                    self._consume_current_window(state)
                    self._save(state)
