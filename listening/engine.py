"""Persistent listening plans; HA and HTTP are thin clients of this engine."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager
import copy
from datetime import UTC, date, datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import time
import uuid
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from .ma import MAError, split_uri
from .eventlog import get_log_context, log_event, log_context, opaque_id
from .playback_trace import PlaybackTrace, reported_number
from .ma_audio import audio_snapshot
from .managed_outputs import ManagedOutputs


DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
PLAN_COVER_COUNT = 32
BATCH_SIZE = 128
# A single MA request may take 60 seconds. Allow for multi-step queue changes.
SLOW_TICK_SECONDS = 5
STALE_TICK_SECONDS = 120
TICK_TIMEOUT_SECONDS = 300
ANNOUNCEMENT_DIR = Path(__file__).parent / "static" / "announcements"
ANNOUNCEMENT_DEFAULTS = {"announcements": True, "announcement_language": "page", "page_language": "en"}
MANAGED_EOF_METADATA_TOLERANCE = .25
MANAGED_EOF_METADATA_FRACTION = .01


class OutputOffline(MAError):
    """The selected output cannot accept a new playback request."""


def position_limit(active, index, elapsed, speed):
    """Bound reported movement using elapsed time, never the player's wall clock."""
    old = active["account_index"]
    previous = active["account_position"]
    available = elapsed + active.get("account_credit", 0.0)
    # A delayed poll can span several items. Account for the time needed
    # to reach this one before accepting a position within it.
    distance = sum(float(e["duration"]) for e in active["entries"][old:index])
    prior = previous if index == old else 0.0
    # A three-second tolerance for clock rounding belongs to the stream,
    # not to every poll. Repeated small advances must not bypass the bound.
    expected = previous + elapsed * max(1.0, speed) - distance + active.get("position_slack", 0.0)
    return prior, available, expected


def default_plan(plan_id, player_id=None):
    result = {
        "name": "Plan " + plan_id.rsplit("_", 1)[-1], "enabled": False,
        "cover_illustration": 0, "playlist_uri": "", "track_repeats": 1, "group_rounds": 1,
        "resume": "position", "manual_time_mode": "separate", **ANNOUNCEMENT_DEFAULTS,
        "days": {day: {"enabled": True, "start": "09:00" if i > 4 else "18:00",
                       "minutes": 45 if i > 4 else 30} for i, day in enumerate(DAYS)},
    }
    if player_id is not None:
        result["player_id"] = player_id
    return result


def new_progress():
    return {"track_name": "", "track_index": 0, "track_count": 0, "position": 0.0,
            "repeat_index": 0, "round_index": 0, "completed": False,
            "session_remaining": 0.0, "snapshot": [], "was_running": False,
            "cursor_id": uuid.uuid4().hex}


def validate_config(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid plan settings.")
    result = {key: copy.deepcopy(value[key]) for key in (*default_plan("plan_1"), "player_id") if key in value}
    result.setdefault("manual_time_mode", "separate")
    for key, default in ANNOUNCEMENT_DEFAULTS.items():
        result.setdefault(key, default)
    if (type(result["announcements"]) is not bool or result["announcement_language"] not in ("page", "zh", "en")
            or result["page_language"] not in ("zh", "en")):
        raise ValueError("Choose valid voice announcement settings.")
    cover = result.setdefault("cover_illustration", 0)
    if type(cover) is not int or not 0 <= cover <= PLAN_COVER_COUNT:
        raise ValueError("Choose a valid plan cover.")
    player_id = result.get("player_id")
    if (not isinstance(player_id, str) or not player_id.strip() or len(player_id) > 256
            or any(ord(char) < 32 or ord(char) == 127 for char in player_id)):
        raise ValueError("Choose a valid output device.")
    name = result.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
        raise ValueError("Enter a plan name containing 1–64 characters.")
    result["name"] = name.strip()
    if type(result.get("enabled")) is not bool:
        raise ValueError("Plan enabled must be true or false.")
    uri = result.get("playlist_uri", "")
    if uri:
        split_uri(uri)
    elif result["enabled"]:
        raise ValueError("Choose a playlist before enabling this plan.")
    for field, low, high in (("track_repeats", 1, 20), ("group_rounds", 1, 100)):
        if type(result.get(field)) is not int or not low <= result[field] <= high:
            raise ValueError(f"{field.replace('_', ' ').capitalize()} must be between {low} and {high}.")
    if result.get("manual_time_mode") not in ("separate", "shared"):
        raise ValueError("Choose a valid manual listening mode.")
    if result.get("resume") not in ("position", "restart_track"):
        raise ValueError("Choose a valid resume mode.")
    if not isinstance(result.get("days"), dict) or set(result["days"]) != set(DAYS):
        raise ValueError("Configure all seven days independently.")
    for day in DAYS:
        rule = result["days"][day]
        if not isinstance(rule, dict) or type(rule.get("enabled")) is not bool:
            raise ValueError("Invalid daily schedule.")
        if not isinstance(rule.get("start"), str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", rule["start"]):
            raise ValueError(f"Enter a valid start time for {day.capitalize()} (HH:MM).")
        if type(rule.get("minutes")) is not int or not 1 <= rule["minutes"] <= 120:
            raise ValueError("Session duration must be between 1 and 120 minutes.")
    return result


def calendar_start(day, clock):
    """Choose the first real occurrence of a local daily start.

    A spring-forward gap has no occurrence and is skipped for that date. A
    repeated autumn hour uses fold=0 once; all comparisons use actual instants
    rather than Python's same-zone wall-clock ordering across folds.
    """
    if day.tzinfo is None or day.utcoffset() is None:
        raise ValueError("Schedule times require a timezone-aware clock.")
    hour, minute = map(int, clock.split(":"))
    start = day.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
    restored = start.astimezone(UTC).astimezone(day.tzinfo)
    if restored.replace(tzinfo=None) != start.replace(tzinfo=None):
        return None
    return start


def next_start(config, now, skipped_date=None):
    if not config["enabled"]:
        return None
    for offset in range(8):
        day = now + timedelta(days=offset)
        rule = config["days"][DAYS[day.weekday()]]
        start = calendar_start(day, rule["start"])
        if (rule["enabled"] and start is not None and start.timestamp() > now.timestamp()
                and start.date().isoformat() != skipped_date):
            return start.isoformat()
    return None


def item_matches_uri(item, expected):
    """MA may resolve a provider URI to its corresponding library track."""
    media = item.get("media_item") or {}
    if unquote(media.get("uri", "")) == unquote(expected):
        return True
    provider, item_id = split_uri(expected, "track")
    return any(
        provider in (mapping.get("provider_instance"), mapping.get("provider_domain"))
        and unquote(str(mapping.get("item_id", ""))) == item_id
        for mapping in media.get("provider_mappings", [])
    )


class Engine:
    def __init__(self, store, ma, player_id: str, timezone="UTC", *, now=None, monotonic=None, plan_management=False):
        self.store, self.ma, self.player_id = store, ma, player_id
        self.plan_management = plan_management
        self.timezone = ZoneInfo(timezone)
        if now is not None:
            self._now = now
        if monotonic is not None:
            self._monotonic = monotonic
        self._lock = asyncio.Lock()
        self._plans, self._active, self._last_saved = {}, None, {}
        self.history_since = store.get("history:since")
        if self.history_since is None:
            self.history_since = self._now().isoformat()
            store.set("history:since", self.history_since)
        self._pending_recovery = store.get("engine:active")
        self._automatic_hold = store.get("engine:automatic_hold")
        self._closed = False
        self._last_tick = None
        self._checkpoint_failed = False
        self._players = {}
        # Installed by application composition before the engine runner starts.
        # Durable managed mappings must already be loaded by that adapter.
        self.managed_outputs: ManagedOutputs | None = None
        # Diagnostic state never participates in playback decisions/accounting.
        self._trace = PlaybackTrace(self._monotonic, getattr(self.ma, "player", None))
        self._library_operation = None
        self._tick_stage = "idle"
        self._log_transitions = OrderedDict()
        self._log_schedule_seen = OrderedDict()
        self._last_schedule_scan = None
        self._log_start_attempts = {}
        self._log_latest_attempts = {}
        if self._pending_recovery:
            self._pending_recovery.setdefault("config", {}).setdefault("player_id", player_id)
            self._pending_recovery.setdefault("player_id", self._pending_recovery["config"]["player_id"])
        stored = store.items("plan:")
        plan_ids = dict.fromkeys(["plan_1", "plan_2", "plan_3", *(key[5:] for key in stored)])
        for plan_id in plan_ids:
            config = default_plan(plan_id, player_id)
            state = stored.get("plan:" + plan_id, {
                "id": plan_id, "config": config, "draft": copy.deepcopy(config),
                "status": "Not started", "error": "", "progress": new_progress(),
            })
            migrate_cover = "fallback_cover" not in state
            if migrate_cover:
                state["fallback_cover"] = secrets.randbelow(PLAN_COVER_COUNT) + 1
            for key in ("config", "draft"):
                state.setdefault(key, copy.deepcopy(config))
                for field, default in ANNOUNCEMENT_DEFAULTS.items():
                    state[key].setdefault(field, default)
                state[key].pop("volume", None)
                state[key].setdefault("manual_time_mode", "separate")
                state[key].setdefault("player_id", player_id if key == "config" else state["config"]["player_id"])
            state.setdefault("progress", new_progress())
            state.setdefault("revision", 0)
            state.setdefault("session", None)
            state.setdefault("daily", None)
            if state["daily"] and state["daily"].get("pending_config"):
                state["daily"]["pending_config"].setdefault("player_id", player_id)
            if state.get("archived"):
                if migrate_cover:
                    self.store.set("plan:" + plan_id, state)
                self._plans[plan_id] = state
                continue
            progress = state["progress"]
            if self.plan_management and progress.get("completed") and state.get("daily"):
                self._archive(state, "completed", at=(state.get("session") or {}).get("date") or state["daily"].get("date"))
                self._plans[plan_id] = state
                self._save(state)
                continue
            progress.setdefault("cursor_id", uuid.uuid4().hex)
            # Upgrade legacy paused sessions without discarding the learning cursor.
            if (not state["session"] and progress.get("session_remaining", 0) > 0
                    and progress.get("session_date") == self._now().date().isoformat()):
                recovered = self._pending_recovery or {}
                old_config = copy.deepcopy((recovered.get("config") or state["config"]) if recovered.get("plan_id") == plan_id
                                           else state["config"])
                old_config.pop("volume", None)
                old_config.setdefault("manual_time_mode", "separate")
                old_config.setdefault("player_id", player_id)
                amount = old_config["days"][DAYS[self._now().weekday()]]["minutes"] * 60
                state["session"] = {"kind": "manual", "date": progress["session_date"],
                    "status": "paused", "allocated_seconds": amount,
                    "remaining_seconds": min(amount, float(progress["session_remaining"])),
                    "shared": False, "config": old_config}
            if state["session"]:
                state["session"].setdefault("id", uuid.uuid4().hex)
                state["session"]["config"].pop("volume", None)
                state["session"]["config"].setdefault("manual_time_mode", "separate")
                state["session"]["config"].setdefault("player_id", player_id)
                if state["session"]["status"] == "playing":
                    state["session"]["status"] = "paused"
                    state["status"] = "Paused after service restart"
            if progress.get("was_running"):
                state["status"] = "Paused after service restart"
            if (self._pending_recovery or {}).get("plan_id") == plan_id:
                session = state.get("session") or {}
                self._pending_recovery.setdefault("session_id", session.get("id") or uuid.uuid4().hex)
            self._plans[plan_id] = state
            self._ensure_day(state)
            self._save(state)
            if state.get("session") and (progress.get("was_running") or state["status"] == "Paused after service restart"):
                self._event("session_restored", state, reason="service_restart", playback_state="paused")
        if self._pending_recovery:
            recovered_state = self._plans.get(self._pending_recovery.get("plan_id"))
            self._event("recovery_pending", recovered_state, active=self._pending_recovery,
                        reason="previous_active_output_requires_check")
        if not self._pending_recovery and any(
                not state.get("archived") and state.get("session") and state["session"]["status"] == "paused"
                and state["session"]["date"] == self._now().date().isoformat()
                for state in self._plans.values()):
            # Graceful and legacy restarts must not replace a paused manual session
            # with a pending scheduled session as soon as the first tick runs.
            self._hold_automatic()
            for state in self._plans.values():
                if not state.get("archived") and state.get("session") and state["session"]["status"] == "paused":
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

    def _managed_distance(self, active, index, position=0.0):
        return (sum(float(entry["duration"]) for entry in active["entries"][:index])
                + position-active.get("managed_start_position", 0.0))

    def _managed_position(self, active, index, position):
        rendered = self._managed_rendered(active)
        if rendered is None:
            return position
        start = self._managed_distance(active, index)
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
        boundary = self._managed_distance(active, index, float(active["entries"][index]["duration"]))
        tolerance = min(MANAGED_EOF_METADATA_TOLERANCE, max(0.0, boundary)*MANAGED_EOF_METADATA_FRACTION)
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
                queue = await self.ma.queue(player_id)
            except (MAError, ValueError):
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
        self._pending_recovery = self._queue_snapshot(pending)
        self._active = None
        self._save(state)
        self._event("receiver_output_lost", state, active=active,
                    reason=reason if reason in {"disconnected", "audio_suspended", "lease_expired", "connection_lost", "ma_unavailable"} else "disconnected")
        await self._revoke_managed(active)
        try:
            await self._recover()
        except (MAError, ValueError):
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
        expected = isinstance(exc, (MAError, ValueError))
        try:
            message = str(exc).lower()
        except Exception:
            message = ""
        reason = ("player_unavailable" if "unavailable" in message else
                  "player_busy" if "busy with other audio" in message else
                  "ma_connection_error" if "cannot connect to music assistant" in message else
                  "ma_access_denied" if "access was denied" in message else
                  "ma_http_error" if isinstance(exc, MAError) and re.search(r"http \d{3}", message) else
                  "revision_conflict" if "changed on another device" in message else
                  "skipped_today" if "undo today's skip" in message else fallback)
        result = {"error_type": type(exc).__name__, "reason": reason,
                  "level": "WARNING" if expected else "ERROR"}
        status = re.search(r"http (\d{3})", message) if isinstance(exc, MAError) else None
        if status:
            result["upstream_http_status"] = int(status.group(1))
        if not expected:
            result["error"] = exc
        return result

    def _command_observation(self, plan_id, application_state):
        active = self._active if self._active and self._active["plan_id"] == plan_id else None
        confirmed = bool(active and active.get("logged_observed_state") == "playing")
        if active and not confirmed and application_state == "Playing":
            application_state = "Starting"
        return {"application_state": application_state, "playback_confirmed": confirmed}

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
        if rendered is not None and rendered <= max(0.0, self._managed_distance(active, index)):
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
            start = calendar_start(now, rule["start"])
            pending = daily.get("scheduled_pending", False)
            if start is None or (not pending and not start.timestamp() <= now.timestamp() < start.timestamp()+rule["minutes"]*60):
                continue
            key = (state["id"], start.isoformat())
            if state.get("last_schedule") == key[1] and not pending:
                continue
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

    def _state(self, plan_id):
        if plan_id not in self._plans:
            raise ValueError("This listening plan does not exist.")
        return self._plans[plan_id]

    def _target_player(self, state):
        """A resumable session owns its output independently of saved edits."""
        session = state.get("session")
        if (session and session["date"] == self._now().date().isoformat()
                and session["status"] in ("playing", "paused") and session["remaining_seconds"] > 0):
            return session["config"].get("player_id", "")
        return state["config"].get("player_id", "")

    def _active_player(self, active):
        # An explicitly unselected output must not fall back to a different
        # deployment output. Older records are upgraded in the constructor.
        return active.get("player_id", active.get("config", {}).get("player_id", self.player_id))

    def _cached_player(self, player_id):
        return self._players.setdefault(player_id, {
            "player_id": player_id, "available": None if player_id else False,
            "volume_level": None, "muted": False,
        })

    def _day_defaults(self, state):
        now = self._now()
        target = state["config"]["days"][DAYS[now.weekday()]]["minutes"] * 60
        return {"date": now.date().isoformat(), "target_seconds": target, "played_seconds": 0.0,
                "remaining_seconds": float(target), "initialized": False,
                "scheduled_started": False, "scheduled_pending": False}

    def _ensure_day(self, state):
        if state.get("archived"):
            return
        today = self._now().date().isoformat()
        if not state.get("daily") or state["daily"].get("date") != today:
            state["daily"] = self._day_defaults(state)
        elif not state["daily"].get("initialized"):
            target = state["config"]["days"][DAYS[self._now().weekday()]]["minutes"] * 60
            state["daily"]["target_seconds"] = target
        daily = state["daily"]
        daily["remaining_seconds"] = max(0.0, daily["target_seconds"] - daily["played_seconds"])
        session = state.get("session")
        if session and session["date"] != today and session["status"] != "ended":
            session.update(status="ended", remaining_seconds=0.0)
            state["progress"]["session_remaining"] = 0.0
            state["status"] = "Previous day's session ended"
        if state.get("skipped_date") != today:
            state.pop("skipped_date", None)

    def _initialize_daily(self, state, config):
        self._ensure_day(state)
        daily = state["daily"]
        if not daily["initialized"]:
            daily["target_seconds"] = config["days"][DAYS[self._now().weekday()]]["minutes"] * 60
            daily["initialized"] = True
        daily["remaining_seconds"] = max(0.0, daily["target_seconds"] - daily["played_seconds"])

    def _save(self, state, force=True):
        stamp = self._monotonic()
        if not force and stamp-self._last_saved.get(state["id"], 0) < 5:
            return False
        if self.plan_management and state["progress"].get("completed") and not state.get("archived"):
            self._archive(state, "completed")
        if self._checkpoint_failed:
            raise RuntimeError("Cannot save after an interrupted checkpoint.")
        try:
            self.store.save_plan(state, active=self._queue_snapshot(self._active or self._pending_recovery),
                                 automatic_hold=self._automatic_hold)
        except Exception as error:
            # A failed HTTP command can leave memory ahead of disk. Never
            # flush it on a subsequent tick or during application shutdown.
            self._checkpoint_failed = True
            self._event("checkpoint_writes_blocked", state, level="ERROR", error_type=type(error).__name__,
                        reason="reload_required")
            raise
        self._last_saved[state["id"]] = stamp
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
        totals = self.store.listening_totals(first.isoformat(), last.isoformat())
        since = datetime.fromisoformat(self.history_since).date()
        days = []
        for offset in range(12):
            day = first + timedelta(days=offset)
            key = day.isoformat()
            scheduled, manual = totals.get(key, (0, 0) if day >= since else (None, None))
            days.append({"date": key, "scheduled": scheduled, "manual": manual})
        return {"days": days, "recording_since": self.history_since, "today": today.isoformat()}

    @staticmethod
    def _queue_snapshot(active):
        if active is None:
            return None
        snapshot = active.copy()
        if isinstance(snapshot.get("account_wall"), datetime):
            snapshot["account_wall"] = snapshot["account_wall"].isoformat()
        return snapshot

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
        if recovered.get("managed_generation") or self._managed(player_id):
            await self._recover_managed_output(state, recovered, player_id)
            return
        queue = await self.ma.queue(player_id) if player_id else None
        if not queue or not queue.get("available", True):
            self._transition(("recovery", state["id"]), "offline", "recovery_waiting", state,
                             active=recovered, reason="player_unavailable", level="WARNING",
                             throttle_key="recovery-offline:"+state["id"], throttle_seconds=60)
            recovered["position_epoch"] = time.time()
            self._cached_player(player_id)["available"] = False
            state["status"] = "Waiting for player — listening timer paused"
            state["error"] = "The player is unavailable. Saved listening time is preserved."
            self._save(state)
            return
        self._cached_player(player_id)["available"] = True
        identifiers = recovered.get("identifiers", [])
        if queue and self._queue_item_id(queue) in identifiers:
            index = identifiers.index(self._queue_item_id(queue))
            if index == recovered.get("index") and not queue.get("ended"):
                # Keep the observed cursor, but never charge unobserved downtime.
                self._checkpoint(state, recovered, queue, index)
            if queue.get("state") in ("playing", "buffering"):
                try:
                    await self.ma.call("player_queues/pause", {"queue_id": player_id})
                except Exception:
                    if not recovered.get("require_stop_confirmation"):
                        raise
        if recovered.get("require_stop_confirmation"):
            try:
                quiet = await self._quiet_output(player_id)
            except Exception:
                quiet = None
            if quiet is None:
                self._transition(("recovery", state["id"]), "stop_unconfirmed", "recovery_waiting", state,
                                 active=recovered, reason="previous_output_stop_unconfirmed", level="WARNING",
                                 throttle_key="recovery-stop:"+state["id"], throttle_seconds=60)
                state["status"] = "Output switch awaiting recovery"
                state["error"] = "The previous output has not confirmed it stopped. Check the device before resuming."
                self._save(state)
                return
            if self._queue_item_id(quiet) in identifiers:
                index = identifiers.index(self._queue_item_id(quiet))
                if index == recovered.get("index"):
                    self._checkpoint(state, recovered, quiet, index)
        state["progress"]["was_running"] = False
        if state.get("session") and state["session"]["status"] != "ended":
            state["session"]["status"] = "paused"
        self._ensure_day(state)
        state["status"] = "Paused after service restart — resume when ready"
        self._consume_current_window(state)
        self._hold_automatic()
        self._pending_recovery = None
        self._save(state)
        self._transition(("recovery", state["id"]), "recovered", "recovery_completed", state,
                         active=recovered, reason="owned_output_checked", playback_state="paused")

    async def _recover_managed_output(self, state, recovered, player_id):
        """Reconcile exact old ownership without billing/checkpointing MA time."""
        queue = await self.ma.queue(player_id) if player_id else None
        available = bool(queue and queue.get("available", True))
        if not available:
            self._transition(("recovery", state["id"]), "offline", "recovery_waiting", state,
                             active=recovered, reason="receiver_unavailable", level="WARNING")
            state["status"] = "Receiver disconnected — awaiting confirmed stop"
            state["error"] = "The local receiver disconnected. Progress and remaining listening time are preserved."
            self._save(state)
            return
        identifiers = recovered.get("identifiers", [])
        owned = self._queue_item_id(queue) in identifiers
        known = queue.get("state") in ("idle", "paused", "playing", "buffering")
        if owned and queue.get("state") in ("playing", "buffering"):
            try:
                await self.ma.call("player_queues/pause", {"queue_id": player_id})
            except Exception:
                pass  # The request may have applied despite its lost response.
            quiet = await self._quiet_output(player_id)
            if quiet is None:
                self._transition(("recovery", state["id"]), "stop_unconfirmed", "recovery_waiting", state,
                                 active=recovered, reason="stop_unconfirmed", level="WARNING")
                self._save(state)
                return
        elif not known or (not identifiers and queue.get("state") not in ("idle", "paused")):
            self._transition(("recovery", state["id"]), "unknown", "recovery_waiting", state,
                             active=recovered, reason="queue_state_uncertain", level="WARNING")
            self._save(state)
            return
        # A foreign queue with a known state is no longer our stream. Do not
        # pause it, and do not change our saved learning cursor from its clock.
        state["progress"]["was_running"] = False
        session = state.get("session")
        if session and session["status"] != "ended":
            session["status"] = "paused"
        self._ensure_day(state)
        state["status"] = "Paused after receiver disconnect — resume when ready"
        state["error"] = ""
        self._consume_current_window(state)
        self._hold_automatic()
        self._pending_recovery = None
        self._save(state)
        self._event("receiver_output_recovered", state, active=recovered,
                    reason="owned_output_checked", playback_state="paused")

    def get_plan(self, plan_id):
        state = copy.deepcopy(self._state(plan_id))
        self._ensure_day(state)
        session = state.get("session")
        state["session_config"] = copy.deepcopy(session["config"]) if session else None
        state["dirty"] = state["draft"] != state["config"]
        state["next_run"] = None if state.get("archived") or state["progress"].get("completed") else next_start(
            state["config"], self._now(), state.get("skipped_date"))
        if state.get("archived", {}).get("reason") == "cancelled":
            label = "Cancelled"
        elif state.get("skipped_date") == self._now().date().isoformat():
            label = "Skipped today"
        elif state["progress"].get("completed"):
            label = "Completed"
        elif session and session["status"] == "playing" and self._active and self._active["plan_id"] == plan_id:
            label = "Playing"
        elif (session and session["status"] == "paused" and session["remaining_seconds"] > 0
              and session["date"] == self._now().date().isoformat()):
            label = "Paused"
        elif session and session["status"] == "ended":
            label = "Session ended"
        else:
            label = "Ready"
        state["playback_confirmed"] = self._command_observation(plan_id, label)["playback_confirmed"]
        state["playback_state"] = label
        state["actions"] = {"Playing": ["pause", "skip_today"], "Paused": ["play", "skip_today"],
            "Skipped today": ["undo_skip"], "Ready": ["play"], "Session ended": ["play"]}.get(label, [])
        if state.get("archived"):
            state["actions"] = []
        state["progress"]["session_remaining"] = session["remaining_seconds"] if session else 0.0
        tracks = state["progress"].get("snapshot") or []
        index = state["progress"].get("track_index", 0)
        track = tracks[index] if 0 <= index < len(tracks) else {}
        state["progress"]["track_duration"] = track.get("duration")
        state["progress"]["track_uri"] = track.get("uri")
        state["seek"] = self._seek_info(state, label)
        state["progress"].pop("snapshot", None)
        state["progress"].pop("was_running", None)
        state["progress"].pop("cursor_id", None)
        state["progress"].pop("seek_position_override", None)
        state["player"] = copy.deepcopy(self._cached_player(self._target_player(state)))
        return state

    def _seek_info(self, state, label):
        """Identify the logical occurrence, never a changing playback position."""
        result = {"available": False, "track_token": None, "duration_seconds": None}
        progress, session = state["progress"], state.get("session")
        tracks = progress.get("snapshot") or []
        index = progress.get("track_index", 0)
        if not session or not 0 <= index < len(tracks):
            return result
        track = tracks[index]
        duration = track.get("duration")
        if (type(duration) not in (int, float) or not math.isfinite(duration)
                or duration <= 0):
            return result
        identity = [state["id"], progress.get("cursor_id"), session.get("id"),
                    progress.get("round_index"), index, progress.get("repeat_index"),
                    track.get("uri"), duration]
        result.update(duration_seconds=float(duration), track_token=hashlib.sha256(
            json.dumps(identity, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest())
        active = self._active if self._active and self._active["plan_id"] == state["id"] else None
        result["available"] = bool(label in ("Playing", "Paused") and math.floor(duration-1) >= 1
            and self._cached_player(self._target_player(state)).get("available") is not False and not self._pending_recovery
            and not (active and active.get("seek_pending")))
        return result

    def _archive(self, state, reason, *, at=None):
        catalog = self.store.get("catalog", [])
        playlist = next((p["name"] for p in catalog if p.get("uri") == state["config"]["playlist_uri"]), "")
        state["archived"] = {"reason": reason, "at": at or self._now().isoformat(), "playlist": playlist}
        state["revision"] += 1

    def _editable(self, plan_id):
        state = self._state(plan_id)
        if state.get("archived"):
            raise ValueError("Archived plans are read-only.")
        return state

    async def create_plan(self, plan_id, settings, source_id=None):
        if not isinstance(plan_id, str) or not re.fullmatch(r"plan_[0-9a-f]{32}", plan_id):
            raise ValueError("Invalid plan identifier.")
        config = validate_config(settings)
        if not config["playlist_uri"]:
            raise ValueError("Choose a playlist before creating a plan.")
        async with self._lock:
            if plan_id in self._plans:
                saved = self._plans[plan_id]
                if saved["config"] == config and saved["revision"] == 0:
                    return self.get_plan(plan_id)
                raise ValueError("This plan already exists.")
            self._validate_tracks(await self.ma.playlist_tracks(config["playlist_uri"]))
            source = None
            if source_id is not None:
                if not isinstance(source_id, str):
                    raise ValueError("Choose a past plan to copy.")
                source = self._state(source_id)
                if not source.get("archived"):
                    raise ValueError("Choose a past plan to copy.")
            # Keep an archived speaker selection even if the speaker is asleep.
            if not source or source["config"]["player_id"] != config["player_id"]:
                if not any(p["player_id"] == config["player_id"] and p.get("available") and p.get("enabled", True)
                           for p in await self.ma.players()):
                    raise ValueError("Choose an online, enabled output device from Music Assistant.")
                self._require_managed_ready(config["player_id"])
            # The random creation ID also determines the cover shown in the unsaved preview.
            fallback = int(plan_id[-2:], 16) % PLAN_COVER_COUNT + 1
            state = {"id": plan_id, "fallback_cover": fallback, "config": config, "draft": copy.deepcopy(config), "revision": 0,
                     "status": "Not started", "error": "", "progress": new_progress(), "session": None}
            self._ensure_day(state)
            self._save(state)
            self._plans[plan_id] = state
            self._event("plan_created", state, revision=state["revision"])
            return self.get_plan(plan_id)

    async def set_schedule(self, plan_id, enabled, revision):
        async with self._lock:
            state = self._editable(plan_id)
            self._check_revision(state, revision)
            changed = validate_config({**state["config"], "enabled": enabled})
            if state["draft"]["enabled"] == state["config"]["enabled"]:
                state["draft"]["enabled"] = enabled
            state["config"] = changed
            if not enabled:
                state["daily"]["scheduled_pending"] = False
                state["daily"].pop("pending_config", None)
            state["revision"] += 1
            self._save(state)
            self._event("plan_schedule_changed", state, enabled=enabled, revision=state["revision"])
            return self.get_plan(plan_id)

    async def cancel_plan(self, plan_id, revision):
        async with self._lock:
            state = self._editable(plan_id)
            self._check_revision(state, revision)
            if (self._pending_recovery or {}).get("plan_id") == plan_id:
                raise ValueError("Playback recovery is pending. Try again after reconnecting the device.")
            if (self._active or {}).get("plan_id") == plan_id:
                await self._pause("Paused")
            state["status"] = "Cancelled"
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
            parts = path.split(".")
            if len(parts) == 1 and parts[0] in (*default_plan(plan_id), "player_id") and parts[0] != "days":
                target, key = state["draft"], parts[0]
            elif len(parts) == 3 and parts[0] == "days" and parts[1] in DAYS and parts[2] in ("enabled", "start", "minutes"):
                target, key = state["draft"]["days"][parts[1]], parts[2]
            else:
                raise ValueError("Unknown plan setting.")
            if target.get(key) != value:
                target[key] = value
                state["revision"] += 1
            state["error"] = ""
            self._save(state)
            return self.get_plan(plan_id)

    def _check_revision(self, state, revision):
        if revision is not None and (type(revision) is not int or revision != state["revision"]):
            raise ValueError("This plan changed on another device. Reload the plan before saving.")

    async def discard_draft(self, plan_id, expected_revision=None):
        async with self._lock:
            state = self._editable(plan_id)
            self._check_revision(state, expected_revision)
            state["draft"] = copy.deepcopy(state["config"])
            state["revision"] += 1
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
        async with self._lock:
            state = self._editable(plan_id)
            before = copy.deepcopy(state["config"])
            try:
                self._check_revision(state, expected_revision)
                if output_player_id is None:
                    values = copy.deepcopy(state["draft"] if config is None else config)
                else:
                    if config is not None or reset_progress or reset_playlist or expected_revision is None:
                        raise ValueError("Invalid output device change.")
                    values = {**state["config"], "player_id": output_player_id}
                # Older clients do not send the new field. Preserve the saved
                # output instead of silently moving the plan to the default.
                if isinstance(values, dict):
                    values.setdefault("cover_illustration", state["config"].get("cover_illustration", 0))
                    values.setdefault("player_id", state["config"]["player_id"])
                    for key, default in ANNOUNCEMENT_DEFAULTS.items():
                        values.setdefault(key, state["config"].get(key, default))
                candidate = validate_config(values)
                session = state.get("session")
                resumable = bool(session and session["date"] == self._now().date().isoformat()
                    and session["status"] in ("playing", "paused") and session["remaining_seconds"] > 0)
                output_changed = candidate["player_id"] != state["config"]["player_id"]
                session_output_changed = bool(resumable and session["config"]["player_id"] != candidate["player_id"])
                if output_changed or session_output_changed:
                    self._event("output_transfer_requested", state,
                                old_player_id=opaque_id((session or {}).get("config", state["config"])["player_id"]),
                                new_player_id=opaque_id(candidate["player_id"]), resumable=resumable)
                    # Refresh only discovers candidates; Save independently
                    # verifies a newly selected target before changing state.
                    players = await self.ma.players()
                    selected = next((player for player in players
                                     if player.get("player_id") == candidate["player_id"]), None)
                    if not selected or not selected.get("available") or not selected.get("enabled", True):
                        raise ValueError("Choose an online, enabled output device from Music Assistant.")
                    self._require_managed_ready(candidate["player_id"])
                changed = candidate["playlist_uri"] != state["config"]["playlist_uri"]
                if changed and state["config"]["playlist_uri"] and not (reset_playlist or reset_progress):
                    raise ValueError("Changing the playlist resets this plan's progress. Confirm Save and reset.")
                if changed and candidate["playlist_uri"]:
                    self._validate_tracks(await self.ma.playlist_tracks(candidate["playlist_uri"]))
                if session_output_changed and not (changed or reset_progress):
                    if self._pending_recovery:
                        await self._recover()
                        if self._pending_recovery:
                            raise MAError("Previous playback is still being recovered. Check its output device before switching output.")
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
                            raise MAError("Previous playback is still being recovered. Check its output device before resetting progress.")
                    if self._active and self._active["plan_id"] == plan_id:
                        await self._pause("Paused: progress reset", hold=True)
                    self._consume_current_window(state)
                    state["progress"], state["session"] = new_progress(), None
                state["config"] = candidate
                if output_player_id is None:
                    state["draft"] = copy.deepcopy(candidate)
                elif state["draft"].get("player_id") == before["player_id"]:
                    state["draft"]["player_id"] = candidate["player_id"]
                state["revision"] += 1
                state["error"] = ""
                session = state.get("session")
                state["status"] = ("Output changed — playback remains paused" if session_output_changed and not (changed or reset_progress)
                    else "Saved for next session" if session and session["status"] in ("playing", "paused") else "Plan saved")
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
                        raise MAError("Plan saved, but playback on the new output could not be confirmed. Progress is kept; check the output before resuming.") from exc
                return self.get_plan(plan_id)
            except (ValueError, MAError) as exc:
                state["error"] = str(exc)
                self._save(state)
                raise

    async def _preflight_output_change(self, player_id):
        self._require_managed_ready(player_id)
        with log_context(player_id=opaque_id(player_id)):
            queue = await self.ma.queue(player_id)
        if not queue or not queue.get("available", True):
            raise MAError("The new output device is unavailable. Playback was not switched.")
        if queue.get("state") in ("playing", "buffering"):
            raise MAError("The new output is busy with other audio. Playback was not switched.")
        if queue.get("state") not in ("idle", "paused"):
            raise MAError("The new output did not confirm an idle state. Playback was not switched.")

    async def _quiet_output(self, player_id):
        """Verify stopped state; an acknowledged pause alone is insufficient."""
        for attempt in range(11):
            queue = await self.ma.queue(player_id)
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
        self._pending_recovery = self._queue_snapshot(active)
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
            raise MAError("Playback changed outside this plan. Refresh before switching output.")
        active["index"] = index
        self._account(state, active, queue, index, ended=bool(queue.get("ended")))
        self._checkpoint(state, active, queue, index)

    async def _stop_for_output_change(self, state):
        active = self._active
        player_id = self._active_player(active)
        if active.get("seek_pending"):
            raise MAError("Wait for the track position to be confirmed before switching output.")
        await self._revoke_managed(active)
        try:
            queue = await self.ma.queue(player_id)
        except Exception:
            self._retain_output_recovery(state, active)
            raise
        if not queue or not queue.get("available", True):
            self._retain_output_recovery(state, active)
            raise MAError("The current output is unavailable. Its playback must be stopped before switching output.")
        if not self._owned(queue) and queue.get("state") in ("playing", "buffering"):
            raise MAError("Playback changed outside this plan. Refresh before switching output.")
        self._checkpoint_output_change(state, active, queue)
        if self._owned(queue) and queue.get("state") in ("playing", "buffering"):
            try:
                await self.ma.call("player_queues/pause", {"queue_id": player_id})
            except Exception:
                # A transport error can occur after MA applies the pause.
                pass
        try:
            quiet = await self._quiet_output(player_id)
        except Exception:
            quiet = None
        if quiet is None:
            self._retain_output_recovery(state, active)
            raise MAError("The current output did not confirm it stopped. Output was not changed; check the device before retrying.")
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
            state["status"] = "Paused — output switch could not preserve the final track position"
            self._active = None
            self._hold_automatic()
            self._save(state)
            raise MAError("The current output stopped, but its final track position changed. Output was not changed; refresh before resuming.") from exc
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
            raise MAError("The new output did not start the saved session.")
        player_id = self._active_player(active)
        for attempt in range(11):
            queue = await self.ma.queue(player_id)
            if not queue or not queue.get("available", True) or not self._owned(queue):
                raise MAError("The new output did not confirm the requested audio.")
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
        raise MAError("The new output did not start playback.")

    async def _failed_output_change(self, state):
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
            state["status"] = "Plan saved — playback switch failed"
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
            raw = await self.ma.player(player_id) if hasattr(self.ma, "player") else await self.ma.call("players/get", {"player_id": player_id})
            raw = raw or {}
            volume = raw.get("volume_level", cached.get("volume_level"))
            cached.update(available=bool(raw and raw.get("available", True) and raw.get("enabled", True)), volume_level=volume,
                          muted=bool(raw.get("volume_muted", raw.get("muted", False))))
        except MAError:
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
            if hasattr(self.ma, "set_volume"):
                await self.ma.set_volume(player_id, value)
            else:
                await self.ma.call("players/cmd/volume_set", {"player_id": player_id, "volume_level": value})
            cached = self._cached_player(player_id)
            cached.update(volume_level=value, available=True)
            return copy.deepcopy(cached)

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
                if track_token != info["track_token"]:
                    raise ValueError("The track changed. Refresh its position before seeking.")
                if not info["available"]:
                    raise ValueError("Track seeking is unavailable for this playback state.")
                # Leave at least one second before EOF. A drag alone must never
                # look like a naturally completed play or playlist round.
                target = min(position_seconds, math.floor(info["duration_seconds"]-1))
                active = self._active if self._active and self._active["plan_id"] == plan_id else None
                if exposed["playback_state"] == "Paused":
                    state["progress"].update(position=float(target), seek_position_override=True)
                    state["status"], state["error"] = "Track position saved — playback remains paused", ""
                    self._save(state)
                    return self.get_plan(plan_id)

                queue = await self.ma.queue(player_id)
                if not queue or not queue.get("available", True):
                    self._cached_player(player_id)["available"] = False
                    raise MAError("The player is unavailable. Track position was not changed.")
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
                    await self._pause("Session finished", finish=True)
                    raise ValueError("This listening session has ended.")
                if active.get("managed_generation"):
                    # A bare MA seek cannot fence old in-flight stream chunks.
                    # Stop this owned stream, then reuse the normal fresh queue
                    # + acknowledged permit path for this same occurrence.
                    self._require_managed_ready(player_id)
                    await self._pause("Paused")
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
                    if hasattr(self.ma, "seek"):
                        await self.ma.seek(player_id, target)
                    else:
                        await self.ma.call("player_queues/seek", {"queue_id": player_id, "position": target})
                    # MA has no expected-item argument on seek. Re-read after
                    # the operation so a natural transition during the request
                    # cannot be acknowledged as a seek of the old occurrence.
                    confirmed = await self.ma.queue(player_id)
                    if not confirmed or not confirmed.get("available", True):
                        self._cached_player(player_id)["available"] = False
                        raise MAError("The player became unavailable before the seek was confirmed.")
                    if (not self._owned(confirmed) or confirmed.get("ended")
                            or self._queue_item_id(confirmed) != active["identifiers"][index]):
                        raise ValueError("The track changed before the seek was confirmed. Refresh before seeking.")
                except (MAError, ValueError):
                    # A timeout can mean that MA applied the seek but lost its
                    # response. Freeze accounting and stop only our owned stream;
                    # do not invent a confirmed cursor from an uncertain command.
                    active["seek_pending"] = {"uncertain": True, "started": self._monotonic()}
                    self._hold_automatic()
                    self._save(state)
                    try:
                        await self._pause("Paused: track seek was not confirmed")
                    except MAError:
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
            except (ValueError, MAError) as exc:
                state["error"] = str(exc)
                self._save(state)
                raise

    def _consume_current_window(self, state):
        now = self._now()
        rule = state["config"]["days"][DAYS[now.weekday()]]
        start = calendar_start(now, rule["start"])
        if rule["enabled"] and start is not None and start.timestamp() <= now.timestamp():
            state["last_schedule"] = start.isoformat()
            state["daily"]["scheduled_pending"] = False

    async def command(self, plan_id, action):
        state = self._plans.get(plan_id)
        safe_action = action if action in ("play", "pause", "skip_today", "undo_skip", "reset") else "invalid"
        request_id = get_log_context().get("request_id") or uuid.uuid4().hex
        with log_context(**self._context(state), request_id=request_id):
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
            try:
                if self._pending_recovery and action in ("play", "reset"):
                    raise MAError("Previous playback is still being recovered. Check its output device before starting or resetting a plan.")
                if action == "play":
                    if not self._target_player(state):
                        raise ValueError("Select an output device in Plan settings before starting playback.")
                    if state.get("skipped_date") == self._now().date().isoformat():
                        raise ValueError("Undo today's skip before starting playback.")
                    if state["progress"].get("completed"):
                        return self.get_plan(plan_id)
                    if self._active and self._active["plan_id"] == plan_id:
                        return self.get_plan(plan_id)
                    target = self._target_player(state)
                    self._require_managed_ready(target)
                    try:
                        online = (await self.player_state(plan_id))["available"]
                    except MAError:
                        # Some providers drop offline players from players/get.
                        # A successful catalog read distinguishes this from an MA outage.
                        devices = await self.ma.players()
                        online = any(row["player_id"] == target and row["available"] and row["enabled"]
                                     for row in devices)
                        if online:
                            raise
                    if not online:
                        raise OutputOffline("The selected output device is unavailable. Check the device before resuming.")
                    preloaded = None
                    if self._active:
                        preloaded = await self._preflight_start(state)
                        await self._pause("Paused: another plan started")
                    await self._start(plan_id, tracks_override=preloaded)
                elif action in ("pause", "skip_today", "undo_skip", "reset"):
                    if self._active and self._active["plan_id"] == plan_id:
                        await self._pause("Paused", user_action=action)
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
            except (ValueError, MAError) as exc:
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
        queue = await self.ma.queue(player_id)
        if not queue or not queue.get("available", True):
            self._cached_player(player_id)["available"] = False
            raise OutputOffline("The selected output device is unavailable. Check the device before resuming.")
        self._cached_player(player_id)["available"] = True
        tracks = state["progress"].get("snapshot") or await self.ma.playlist_tracks(config["playlist_uri"])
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
        with log_context(**self._context(state), **attempt):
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
                self._log_start_attempts.pop(plan_id, None)

    async def _announce(self, state, config, cue):
        if not config.get("announcements", True):
            return
        language = config.get("announcement_language", "page")
        if language == "page":
            language = config.get("page_language", "en")
        if not (ANNOUNCEMENT_DIR / f"{language}-{cue}.mp3").is_file():
            return
        player_id = config["player_id"]
        try:
            if self._managed(player_id):
                await self.managed_outputs.announce(player_id, language, cue)
            else:
                await self.ma.announce(player_id, language, cue)
        except (MAError, ConnectionError, TimeoutError) as error:
            self._event("announcement_failed", state, level="WARNING", cue=cue, error_type=type(error).__name__)

    async def _start_impl(self, plan_id, deadline=None, config_override=None, scheduled=False, continuing=False, tracks_override=None,
                          require_idle=False, require_stop_confirmation=False):
        state = self._state(plan_id)
        self._ensure_day(state)
        session = state.get("session")
        daily_candidate = None
        resumable = (session and session["date"] == self._now().date().isoformat()
                     and session["status"] in ("paused", "playing") and session["remaining_seconds"] > 0)
        if continuing or (resumable and not scheduled):
            config = copy.deepcopy(session["config"])
        else:
            config = copy.deepcopy(config_override or state["config"])
            shared = scheduled or config["manual_time_mode"] == "shared"
            if shared:
                daily_candidate = copy.deepcopy(state["daily"])
                if not daily_candidate["initialized"]:
                    daily_candidate["target_seconds"] = config["days"][DAYS[self._now().weekday()]]["minutes"] * 60
                    daily_candidate["initialized"] = True
                daily_candidate["remaining_seconds"] = max(0.0, daily_candidate["target_seconds"]-daily_candidate["played_seconds"])
            amount = daily_candidate["remaining_seconds"] if shared else config["days"][DAYS[self._now().weekday()]]["minutes"] * 60
            session = {"id": uuid.uuid4().hex, "kind": "scheduled" if scheduled else "manual", "date": self._now().date().isoformat(),
                       "status": "paused", "allocated_seconds": float(amount), "remaining_seconds": float(amount),
                       "shared": shared, "config": copy.deepcopy(config)}
        progress = state["progress"]
        self._log_start_attempts[plan_id] = {"session": session, "player_id": config.get("player_id")}
        self._event("session_start_requested", state, session=session, player_id=config.get("player_id"),
                    resumed=bool(resumable and not scheduled), continuing=bool(continuing), scheduled=bool(scheduled), level="DEBUG")
        if not config.get("player_id"):
            raise ValueError("Select an output device in Plan settings before starting playback.")
        if not config["playlist_uri"]:
            raise ValueError("Choose a playlist and save the plan first.")
        if progress["completed"] or progress["round_index"] >= config["group_rounds"]:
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
        with log_context(plan_id=plan_id, session_id=session["id"], player_id=opaque_id(config["player_id"])):
            player_id = config["player_id"]
            queue = await self.ma.queue(player_id)
            if not queue or not queue.get("available", True):
                self._cached_player(player_id)["available"] = False
                raise OutputOffline("The selected output device is unavailable. Check the device before resuming.")
            self._cached_player(player_id)["available"] = True
            if (scheduled or require_idle) and queue.get("state") in ("playing", "buffering"):
                raise MAError("The player is busy with other audio. This session was not started.")
            if require_idle and queue.get("state") not in ("idle", "paused"):
                raise MAError("The new output did not confirm an idle state. Playback was not switched.")
            if not progress.get("snapshot"):
                progress["snapshot"] = tracks_override if tracks_override is not None else await self.ma.playlist_tracks(config["playlist_uri"])
                self._validate_tracks(progress["snapshot"])
            tracks = progress["snapshot"]
            if progress["track_index"] >= len(tracks):
                progress["track_index"] = progress["repeat_index"] = 0
                progress["position"] = 0
            progress["repeat_index"] = min(progress["repeat_index"], config["track_repeats"] - 1)
            if config["resume"] == "restart_track" and not continuing and not progress.get("seek_position_override"):
                progress["position"] = 0
            entries = []
            track_index, repeat_index = progress["track_index"], progress["repeat_index"]
            while track_index < len(tracks) and len(entries) < BATCH_SIZE:
                entries.append({**tracks[track_index], "track_index": track_index, "repeat_index": repeat_index})
                repeat_index += 1
                if repeat_index >= config["track_repeats"]:
                    track_index, repeat_index = track_index + 1, 0
            # A pause/checkpoint can land exactly at EOF before the next occurrence
            # is confirmed. Do not infer completion or send MA an empty EOF stream:
            # resume the same occurrence from a playable whole second and use that
            # exact start for both the durable cursor and the accounting anchors.
            saved_position = float(progress.get("position") or 0)
            if not math.isfinite(saved_position):
                raise ValueError("The saved track position is invalid. Reset its position before resuming.")
            last_start = max(0, math.floor(float(entries[0]["duration"]) - 1))
            start_position = min(max(0, int(saved_position)), last_start)
            if int(saved_position) > last_start:
                self._event("resume_position_adjusted", state, session=session, reason="saved_cursor_at_eof",
                            track_index=progress["track_index"], repeat_index=progress["repeat_index"],
                            round_index=progress["round_index"], saved_position_seconds=saved_position,
                            position_seconds=start_position, duration_seconds=entries[0]["duration"])
            progress["position"] = float(start_position)
            log_attempt = {key: value for key, value in get_log_context().items()
                           if key in ("start_attempt_id", "origin_request_id") and value}
            if require_idle:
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
            await self.ma.call("player_queues/clear", {"queue_id": player_id})
            for command, args in (("player_queues/repeat", {"repeat_mode": "off"}),
                                  ("player_queues/shuffle", {"shuffle_enabled": False}),
                                  ("player_queues/autoplay", {"autoplay_enabled": False}),
                                  ("player_queues/crossfade", {"crossfade_enabled": False})):
                await self.ma.call(command, {"queue_id": player_id, **args})
            await self.ma.call("player_queues/play_media", {"queue_id": player_id,
                               "media": [entry["uri"] for entry in entries], "option": "add", "shuffle": False})
            loaded = await self.ma.queue_items(player_id)
            if len(loaded) != len(entries) or not all(item_matches_uri(item, entry["uri"]) for item, entry in zip(loaded, entries)):
                raise MAError("Music Assistant did not preserve the requested listening sequence.")
            identifiers = [item["queue_item_id"] for item in loaded]
            # Prepare and confirm the entire content queue before speaking. The
            # accounting clock and the managed stream permit start after the cue.
            if not continuing and (scheduled or not resumable):
                await self._announce(state, config, "start")
            managed = {}
            if self._managed(player_id):
                permit = await self.managed_outputs.prepare_start(player_id, plan_id, session["id"],
                    log_attempt.get("start_attempt_id") or uuid.uuid4().hex)
                if (not isinstance(permit, dict)
                        or not all(isinstance(permit.get(key), str) and permit[key] for key in ("generation", "permit_id"))):
                    raise MAError("The local receiver did not confirm its audio permission.")
                managed = {"managed_generation": permit["generation"], "managed_permit_id": permit["permit_id"],
                    "managed_started": self._monotonic(), "managed_start_position": float(start_position),
                    "managed_charged": 0.0}
                if not self.managed_outputs.ready(player_id, permit["generation"]):
                    await self.managed_outputs.revoke(player_id, permit["generation"], permit["permit_id"])
                    raise OutputOffline("Open the local receiver and enable audio before starting playback.")
            state["session"] = session
            if daily_candidate is not None:
                state["daily"] = daily_candidate
            now_mono = self._monotonic()
            self._active = {**log_attempt, **managed, "plan_id": plan_id, "session_id": session["id"], "round_index": progress["round_index"], "player_id": player_id, "config": config, "entries": entries,
                            "identifiers": identifiers, "index": 0, "last_position": progress["position"],
                            "last_observed": now_mono, "last_playing": False, "idle_at": None,
                            "account_index": 0, "account_position": float(progress["position"]),
                            "account_observed": now_mono, "account_wall": self._now(), "account_credit": 0.0}
            if require_stop_confirmation:
                self._active["require_stop_confirmation"] = True
            session["status"] = "playing"
            progress.update(track_name=entries[0]["name"], track_count=len(tracks), was_running=True,
                            session_date=session["date"], session_remaining=session["remaining_seconds"])
            self._save(state)
            try:
                await self.ma.call("player_queues/play_index", {"queue_id": player_id, "index": 0,
                                   "seek_position": start_position, "fade_in": False})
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
                        continuing=continuing, track_index=progress["track_index"], level="DEBUG")

    @staticmethod
    def _queue_item_id(queue):
        return (queue.get("current_item") or {}).get("queue_item_id")

    def _owned(self, queue):
        return self._active and queue and self._queue_item_id(queue) in self._active["identifiers"]

    def _position(self, queue, entry, *, not_before=None):
        position = max(0.0, float(queue.get("elapsed_time") or 0))
        if queue.get("state") == "playing" and queue.get("elapsed_time_last_updated"):
            reported = float(queue["elapsed_time_last_updated"])
            if not_before is None or reported >= not_before:
                age = max(0.0, time.time()-reported)
                position += age*float(queue.get("playback_speed") or 1)
        elif queue.get("state") != "playing":
            position = max(position, float(queue.get("resume_pos") or 0))
        return min(position, float(entry["duration"]))

    def _observe_position(self, state, active, queue, index, position, *, elapsed, seek_confirmed=False):
        """Only trusted movement may advance either the bookmark or the timer."""
        speed = float(queue.get("playback_speed") or 1)
        prior, available, expected = position_limit(active, index, elapsed, speed)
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
        if active.get("seek_pending"):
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
        # Terminal Playing reports can reset to zero before IDLE/ended arrives.
        # Retain the confirmed occurrence cursor so completion stays plausible.
        # A new item, explicit seek or recovery has its own accounting anchor.
        if index == active.get("account_index"):
            position = max(position, active.get("account_position", position))
        state["progress"].update(track_index=entry["track_index"], repeat_index=entry["repeat_index"],
                                 position=position, track_name=entry["name"])
        if state.get("session"):
            state["progress"]["session_remaining"] = state["session"]["remaining_seconds"]
        return position

    def _account(self, state, active, queue, index, *, ended=False, seek_confirmed=False):
        if active.get("seek_pending"):
            return
        session = state.get("session")
        if not session or session["status"] != "playing":
            return
        position = float(active["entries"][index]["duration"]) if ended else self._position(
            queue, active["entries"][index], not_before=active.get("position_epoch"))
        position = self._managed_position(active, index, position)
        now_mono = self._monotonic()
        elapsed = max(0.0, now_mono - active.get("account_observed", now_mono))
        if not ended:
            position = self._observe_position(state, active, queue, index, position,
                                              elapsed=elapsed, seek_confirmed=seek_confirmed)
        old_index = active.get("account_index", active["index"])
        previous_position = active.get("account_position", active["last_position"])
        # A fresh MA snapshot can lag behind a previous extrapolated position,
        # even while Playing. Keep this occurrence's accounting high-water mark
        # so catching up or confirming EOF cannot bill the same audio twice.
        # Explicit seeks and availability recovery re-anchor separately.
        if index == old_index:
            position = max(position, previous_position)
        distance = position - previous_position
        if index > old_index:
            distance += sum(float(entry["duration"]) for entry in active["entries"][old_index:index])
        if index < old_index:
            distance = 0.0
        wall = active.get("account_wall", self._now())
        if isinstance(wall, str):
            wall = datetime.fromisoformat(wall)
        if session["date"] != self._now().date().isoformat():
            midnight = datetime.fromisoformat(session["date"]).replace(tzinfo=self.timezone)+timedelta(days=1)
            elapsed = min(elapsed, max(0.0, (midnight-wall).total_seconds()))
        # Queue position reports can be coarser than our one-second polling. Keep
        # elapsed credit until movement confirms it, rather than dropping a second
        # whenever two consecutive reports contain the same elapsed position.
        credit = active.get("account_credit", 0.0)+elapsed
        charged = min(max(0.0, distance), credit, session["remaining_seconds"])
        rendered = self._managed_rendered(active)
        if rendered is not None:
            charged = min(charged, max(0.0, rendered-active.get("managed_charged", 0.0)))
            active["managed_charged"] = active.get("managed_charged", 0.0)+charged
        active["account_credit"] = max(0.0, credit-charged) if distance >= 0 else 0.0
        session["remaining_seconds"] = max(0.0, session["remaining_seconds"]-charged)
        if charged > 0 and state["daily"]["date"] == session["date"]:
            totals = state["daily"].setdefault("listening_seconds", {"scheduled": 0.0, "manual": 0.0})
            totals[session["kind"]] += charged
        if session["shared"] and state["daily"]["date"] == session["date"]:
            daily = state["daily"]
            daily["played_seconds"] = min(daily["target_seconds"], daily["played_seconds"]+charged)
            daily["remaining_seconds"] = max(0.0, daily["target_seconds"]-daily["played_seconds"])
            session["remaining_seconds"] = min(session["remaining_seconds"], daily["remaining_seconds"])
        state["progress"]["session_remaining"] = session["remaining_seconds"]
        active.update(account_index=index, account_position=position, account_observed=now_mono, account_wall=self._now())

    async def _pause(self, status, *, finish=False, user_action=None, hold=False):
        active = self._active
        if not active:
            return
        state = self._state(active["plan_id"])
        player_id = self._active_player(active)
        reason = ("day_boundary" if "Previous day" in status else "time_budget_exhausted" if status == "Session finished" else
                  "service_shutdown" if "service stopped" in status else "another_plan_started" if "another plan" in status else
                  "progress_reset" if "progress reset" in status else "seek_unconfirmed" if "seek" in status or "requested track position" in status else
                  "reconnect_cursor_changed" if "reconnection" in status else "external_track_change" if "outside this plan" in status else
                  "unexpected_queue_end" if "ended before" in status else "pause")
        if user_action is not None:
            reason = {"pause": "user_pause", "skip_today": "skip_today", "undo_skip": "undo_skip",
                      "reset": "progress_reset"}.get(user_action, reason)
        before_pause = self._trace.pause(active) if not finish else []
        self._event("session_pause_requested", state, active=active, reason=reason, finish=finish, level="DEBUG")
        await self._revoke_managed(active)
        managed = bool(active.get("managed_generation"))
        try:
            queue = await self.ma.queue(player_id)
        except (MAError, ValueError):
            if managed:
                self._retain_managed_stop(state, active)
            raise
        if managed and (not queue or not queue.get("available", True)):
            self._retain_managed_stop(state, active)
            raise MAError("The receiver has not confirmed playback stopped. Progress is preserved.")
        if managed and queue.get("state") not in ("idle", "paused", "playing", "buffering"):
            self._retain_managed_stop(state, active)
            raise MAError("The receiver has not confirmed playback stopped. Progress is preserved.")
        confirmation = "ownership_released"
        output_state = "unknown" if not queue or not queue.get("available", True) else "not_owned"
        stop_confirmed = False
        if self._owned(queue):
            index = active["identifiers"].index(self._queue_item_id(queue))
            if queue.get("available", True) and not queue.get("ended") and index == active["index"]:
                self._account(state, active, queue, index)
                self._checkpoint(state, active, queue, index)
            if queue.get("state") in ("playing", "buffering"):
                try:
                    await self.ma.call("player_queues/pause", {"queue_id": player_id})
                except (MAError, ValueError):
                    if not managed:
                        raise
                if managed:
                    try:
                        quiet = await self._quiet_output(player_id)
                    except (MAError, ValueError):
                        quiet = None
                    if quiet is None:
                        self._retain_managed_stop(state, active)
                        raise MAError("The receiver has not confirmed playback stopped. Progress is preserved.")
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
                raise MAError("The receiver has not confirmed playback stopped. Progress is preserved.")
        state["progress"]["was_running"] = False
        session = state.get("session")
        if session:
            session["status"] = "ended" if finish or session["remaining_seconds"] <= 0 else "paused"
            if finish:
                session["remaining_seconds"] = 0.0
            state["progress"]["session_remaining"] = session["remaining_seconds"]
        state["status"] = status
        self._active = None
        if hold:
            self._consume_current_window(state)
            self._hold_automatic()
        # Explicit user actions finish skip/reset/window changes and save the
        # complete command synchronously in _command_impl, before yielding.
        if user_action is None:
            self._save(state)
        if active.get("logged_occurrence"):
            self._event("track_suspended", state, active=active, reason=reason,
                        **self._occurrence_fields(state, active, active.get("logged_queue_index", active["index"]), state["progress"]["position"]))
        self._event("session_ended" if session and session["status"] == "ended" else "session_paused", state,
                    active=active, reason=reason, confirmation=confirmation,
                    checkpoint="pending" if user_action is not None else "committed",
                    output_state=output_state, stop_confirmed=stop_confirmed,
                    **({"trace_before": before_pause} if before_pause else {}),
                    **({"action": user_action} if user_action is not None else {}))

    def _plausible_completion(self, active, target_index, include_target=False, *, drained_tail=False):
        rendered = self._managed_rendered(active)
        if rendered is not None:
            # Managed playback may intentionally trail MA while its authorized
            # first chunks or final output buffer drain. MA's earlier idle_at
            # is not the end of actual local audio; use renderer evidence for
            # the expected occurrence boundary instead of the MA wall clock.
            position = float(active["entries"][target_index]["duration"]) if include_target else 0.0
            boundary = max(0.0, self._managed_distance(active, target_index, position))
            tolerance = min(MANAGED_EOF_METADATA_TOLERANCE, boundary*MANAGED_EOF_METADATA_FRACTION)
            allowed_tail = (drained_tail and rendered > 0 and include_target and target_index == len(active["entries"])-1
                            and 0 <= boundary-rendered <= tolerance)
            return target_index >= active["index"] and (rendered+1e-6 >= boundary or allowed_tail)
        if not active["last_playing"]:
            return False
        old = active["index"]
        if target_index < old:
            return False
        expected = max(0, active["entries"][old]["duration"]-active["last_position"])
        stop = target_index + (1 if include_target else 0)
        expected += sum(entry["duration"] for entry in active["entries"][old+1:stop])
        observed_until = active["idle_at"] if active["idle_at"] is not None else self._monotonic()
        return observed_until-active["last_observed"]+.35 >= expected

    async def _roll_days(self):
        if self._active:
            state = self._state(self._active["plan_id"])
            if state["session"]["date"] != self._now().date().isoformat():
                await self._pause("Previous day's session ended", finish=True)
        for state in self._plans.values():
            old_date = (state.get("daily") or {}).get("date")
            self._ensure_day(state)
            if old_date != state["daily"]["date"]:
                self._save(state)
                self._event("listening_day_rolled", state, previous_date=old_date,
                            session_date=state["daily"]["date"], reason="local_day_boundary")

    async def _poll(self):
        active = self._active
        with log_context(**self._context(active=active)):
            return await self._poll_impl()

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
        queue = await self.ma.queue(player_id)
        if active.get("managed_generation") and (not self.managed_outputs
                or not self.managed_outputs.ready(player_id, active["managed_generation"])):
            await self._managed_output_lost(player_id, active["managed_generation"], "connection_lost")
            return
        if not queue or not queue.get("available", True):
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
        if not self._owned(queue):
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
        index = active["identifiers"].index(self._queue_item_id(queue))
        self._trace.observe(active, index, queue, audio_snapshot(queue, player_id))
        rendered = self._managed_rendered(active)
        drained_tail = self._managed_drained_tail(active, queue, index)
        if rendered is not None:
            boundary = self._managed_distance(active, index,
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
            if pending_seek.get("uncertain"):
                await self._pause("Paused: track seek was not confirmed")
                return
            # MA can publish a pre-seek snapshot briefly after acknowledging the
            # command. It must neither overwrite the bookmark nor consume time.
            reported = queue.get("elapsed_time_last_updated")
            try:
                fresh = reported is None or float(reported) >= pending_seek["issued_at"]
                position = max(0.0, float(queue.get("elapsed_time") or 0))
                distance = position-pending_seek["target"]
                # A timestamped MA report can include playback during a slow seek RPC.
                # Undated reports retain the narrower post-acknowledgement window.
                anchor = (pending_seek.get("request_started", pending_seek["started"])
                          if reported is not None else pending_seek["started"])
                close = -.25 <= distance <= max(0.0, now_mono-anchor)+2
            except (TypeError, ValueError, OverflowError):
                fresh = close = False
            if (index != active["index"] or queue.get("ended")
                    or now_mono-pending_seek["started"] > 10):
                self._hold_automatic()
                await self._pause("Paused: player did not confirm the requested track position")
                state["error"] = "The player did not confirm the requested position. Resume when ready."
                self._save(state)
                return
            if not (fresh and close and queue.get("state") == "playing"):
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
                await self._pause("Paused after reconnection — resume from saved progress", hold=True)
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
                await self._pause("Paused: playback ended before this track was completed", hold=True)
                return
            self._account(state, active, queue, index, ended=True)
            await self._revoke_managed(active)
            self._log_completed_occurrence(state, active, active["index"], target_index=index if index != active["index"] else None)
            entry, progress = active["entries"][-1], state["progress"]
            progress.update(track_index=entry["track_index"], repeat_index=entry["repeat_index"]+1,
                            position=0, was_running=False)
            if progress["repeat_index"] >= active["config"]["track_repeats"]:
                progress["track_index"] += 1
                progress["repeat_index"] = 0
            if progress["track_index"] >= len(progress["snapshot"]):
                progress["finished_round_tracks"] = len(progress["snapshot"])
                progress["round_index"] += 1
                progress["track_index"] = progress["repeat_index"] = 0
                progress["snapshot"], progress["track_count"], progress["track_name"] = [], 0, ""
            self._active = None
            if progress["round_index"] >= active["config"]["group_rounds"]:
                progress["completed"] = True
                state["session"].update(status="ended", remaining_seconds=0.0)
                state["status"] = "Completed"
                self._save(state)
                self._event("learning_completed", state, active=active, reason="playlist_round_target_complete",
                            round_index=progress["round_index"], completed=True)
                self._event("session_ended", state, active=active, reason="learning_complete")
            elif state["session"]["remaining_seconds"] > 0:
                self._save(state)
                await self._start(state["id"], continuing=True)
                return
            else:
                state["session"]["status"] = "ended"
                state["status"] = "Session finished"
                self._save(state)
                self._event("session_ended", state, active=active, reason="time_budget_exhausted")
            await self._announce(state, active["config"], "complete" if progress["completed"] else "end")
            return
        changed_item = index != active["index"]
        if changed_item:
            if not self._plausible_completion(active, index):
                await self._pause("Paused: track was changed outside this plan", hold=True)
                return
            self._log_completed_occurrence(state, active, active["index"], target_index=index)
            active["index"] = index
        self._account(state, active, queue, index, seek_confirmed=bool(pending_seek))
        position = self._checkpoint(state, active, queue, index)
        trusted = active.get("position_issue") not in ("ahead", "behind")
        if trusted:
            self._confirm_occurrence(state, active, queue, index)
        if state["session"]["remaining_seconds"] <= .001:
            await self._pause("Session finished", finish=True)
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
            await self._pause("Paused")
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
            start = calendar_start(now, rule["start"])
            if start is None:
                continue
            key = start.isoformat()
            pending = daily.get("scheduled_pending", False)
            if not pending:
                in_window = start.timestamp() <= now.timestamp() < start.timestamp()+rule["minutes"]*60
                if not in_window or state.get("last_schedule") == key:
                    continue
                state["last_schedule"] = key
                self._initialize_daily(state, config)
                if self._automatic_hold and start <= datetime.fromisoformat(self._automatic_hold):
                    self._save(state)
                    continue
                if self._active:
                    daily["scheduled_pending"] = True
                    daily["pending_config"] = copy.deepcopy(config)
                    daily["pending_start"] = key
                    self._save(state)
                    continue
            if self._active:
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
                            delay_seconds=round(self._now().timestamp() - pending_start.timestamp(), 3),
                            was_deferred=pending)
                await self._start(plan_id, scheduled=True, config_override=snapshot)
                self._event("schedule_start_result", state, outcome="requested" if self._active and self._active["plan_id"] == plan_id else "not_started")
            except (MAError, ValueError) as exc:
                state["status"], state["error"] = "Session could not start", str(exc)
                self._save(state)
                self._event("schedule_start_result", state, outcome="failed",
                            **self._failure_fields(exc, "scheduled_start_rejected_or_unconfirmed"))
            break

    @asynccontextmanager
    async def library_operation(self, operation):
        async with self._lock:
            self._library_operation = operation
            try:
                yield
            finally:
                self._library_operation = None

    async def tick(self):
        self._tick_stage = "lock"
        waiting = self._monotonic()
        owner = self._library_operation
        async with self._lock:
            wait = self._monotonic() - waiting
            if wait >= SLOW_TICK_SECONDS:
                log_event("scheduler.lock_wait", level="WARNING", wait_seconds=round(wait, 3),
                          library_operation_at_start=owner)
            if self._checkpoint_failed:
                raise RuntimeError("Reload required after an interrupted checkpoint.")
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
            except (MAError, ValueError) as exc:
                if self._active:
                    state = self._state(self._active["plan_id"])
                    state["error"] = str(exc)
                    state["status"] = "Connection interrupted — progress saved"
                    self._save(state)
                active = self._active or self._pending_recovery
                self._event("engine_poll_failed", active=active, stage=self._tick_stage,
                            throttle_key="engine-poll:"+str((active or {}).get("plan_id", "none")), throttle_seconds=60,
                            **self._failure_fields(exc, "ma_or_state_update_failed"))

    def scheduler_ready(self):
        # The monotonic heartbeat measures loop progress, not MA availability.
        return (not self._closed and not self._checkpoint_failed and self._last_tick is not None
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
            if self._checkpoint_failed:
                return
            if self._active:
                closing_state = self._state(self._active["plan_id"])
                try:
                    await self._pause("Paused: service stopped", hold=True)
                except (MAError, ValueError):
                    # A managed stop can already have moved active ownership
                    # into durable recovery before reporting an unconfirmed
                    # pause. Cleanup must not dereference the now-empty slot.
                    self._save(closing_state)
            paused = [state for state in self._plans.values()
                      if state.get("session") and state["session"]["status"] == "paused"]
            if paused:
                self._hold_automatic()
                for state in paused:
                    self._consume_current_window(state)
                    self._save(state)
