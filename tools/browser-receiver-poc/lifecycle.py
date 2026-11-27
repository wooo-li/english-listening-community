"""Isolated receiver lifecycle experiment; not a production Engine extension.

The gateway must call ``rendering_allowed`` before opening its local render gate
and regularly while active, and ``disconnect`` when its transport/audio lease is
lost. Admission means connected, never play. Explicit Resume uses Engine.command.

This PoC intentionally uses private Engine APIs. Its durable loss marker masks
normal recovery's queue identifiers, preventing stale receiver telemetry from
moving the last rendered checkpoint. Exact owned IDs remain in the marker for
conditional stop reconciliation. No production module is changed by this helper.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
import uuid


class ReceiverRecoveryPending(RuntimeError):
    """Admission failed closed because the old output is not confirmed safe."""


@dataclass
class _Lease:
    receiver_id: str
    player_id: str
    generation: str
    connected: bool = False
    plan_id: str | None = None
    session_id: str | None = None


class ReceiverLifecycleGuard:
    def __init__(self, engine):
        self.engine = engine
        self._leases: dict[str, _Lease] = {}

    @staticmethod
    def _identifier(value, label):
        if (not isinstance(value, str) or not value.strip() or len(value) > 256
                or any(ord(char) < 32 or ord(char) == 127 for char in value)):
            raise ValueError(f"Provide a valid {label}.")
        return value

    async def admit(self, receiver_id: str, player_id: str) -> str:
        """Fence the prior generation and reconcile old audio before admission.

        The caller must verify the actual SDK identity -> MA player relation.
        This helper does not perform or trust a client-asserted identity lookup.
        """
        receiver_id = self._identifier(receiver_id, "receiver identity")
        player_id = self._identifier(player_id, "MA player ID")
        async with self.engine._lock:
            previous = self._leases.get(receiver_id)
            if previous and previous.player_id != player_id:
                raise ValueError("The receiver mapping changed; verify and explicitly rebind it.")
            if any(lease.player_id == player_id and key != receiver_id
                   for key, lease in self._leases.items()):
                raise ValueError("This player is already associated with another receiver identity.")
            lease = _Lease(receiver_id, player_id, uuid.uuid4().hex)
            self._leases[receiver_id] = lease

            # An active queue already on this player is an interrupted old
            # connection, even after a PoC process restart lost its lease map.
            active = self.engine._active
            if active and self.engine._active_player(active) == player_id:
                state = self.engine._state(active["plan_id"])
                session = state.get("session")
                if session and session["status"] == "playing":
                    self._freeze(lease, active, state)

            if self.engine._pending_recovery:
                marker = self.engine._pending_recovery.get("receiver_loss")
                if not marker or marker.get("receiver_id") != receiver_id or marker.get("player_id") != player_id:
                    raise ReceiverRecoveryPending("Another output still requires playback recovery.")
                result = await self._reconcile(marker)
                if result["status"] == "recovery_pending":
                    raise ReceiverRecoveryPending(result["reason"])
            lease.connected = True
            return lease.generation

    def rendering_allowed(self, receiver_id: str, generation: str) -> bool:
        """Check the current lease and bind its exact active session ownership.

        This permission is not physical audibility or a hardware-mute check.
        Recheck rather than caching it across a session/output/generation change.
        """
        lease = self._leases.get(receiver_id)
        active = self.engine._active
        if (not lease or lease.generation != generation or not lease.connected
                or self.engine._pending_recovery or not active
                or active.get("availability_wait")
                or self.engine._active_player(active) != lease.player_id):
            return False
        state = self.engine._state(active["plan_id"])
        session = state.get("session")
        if (not session or session["status"] != "playing"
                or session["config"]["player_id"] != lease.player_id
                or session["remaining_seconds"] <= 0):
            return False
        lease.plan_id, lease.session_id = state["id"], session["id"]
        return True

    def is_admitted(self, receiver_id: str, generation: str) -> bool:
        """Check audio readiness before accepting an explicit Play/Resume.

        The gateway must reject starts for an unready receiver. Render gating
        alone cannot stop an Engine caller from starting an MA queue clock.
        """
        lease = self._leases.get(receiver_id)
        return bool(lease and lease.generation == generation and lease.connected
                    and not self.engine._pending_recovery)

    async def disconnect(self, receiver_id: str, generation: str) -> dict:
        """Conditionally pause only the still-owned session, retaining its cursor.

        ``recovery_pending`` is not a pause acknowledgement. The render gate is
        closed immediately for the lost generation, while durable recovery keeps
        other starts blocked until the old owned stream is reconciled.
        """
        async with self.engine._lock:
            lease = self._leases.get(receiver_id)
            if not lease or lease.generation != generation:
                return {"status": "ignored", "reason": "stale_generation"}
            if not lease.connected:
                return {"status": "ignored", "reason": "already_disconnected"}
            lease.connected = False
            active = self.engine._active
            if not self._matches(lease, active):
                return {"status": "ignored", "reason": "session_or_output_changed"}
            state = self.engine._state(lease.plan_id)
            marker = self._freeze(lease, active, state)
            return await self._reconcile(marker)

    async def lost_audio(self, receiver_id: str, generation: str) -> dict:
        """A suspended/interrupted AudioContext invalidates the same audio lease.

        The browser must close its render gate immediately and obtain a fresh
        admission after audio unlock; resuming AudioContext alone is not Resume.
        Loss detection is bounded by telemetry/lease timing, not sample-exact.
        """
        return await self.disconnect(receiver_id, generation)

    def _matches(self, lease, active):
        if (not active or active["plan_id"] != lease.plan_id
                or self.engine._active_player(active) != lease.player_id):
            return False
        session = self.engine._state(lease.plan_id).get("session")
        return bool(session and session["id"] == lease.session_id
                    and session["config"]["player_id"] == lease.player_id)

    def _freeze(self, lease, active, state):
        """Freeze before a network await; never checkpoint unrendered queue time."""
        session = state["session"]
        marker = {"receiver_id": lease.receiver_id, "generation": lease.generation,
                  "player_id": lease.player_id, "plan_id": state["id"],
                  "session_id": session["id"],
                  "owned_identifiers": list(active.get("identifiers", []))}
        lease.plan_id, lease.session_id = state["id"], session["id"]
        pending = copy.deepcopy(active)
        pending["receiver_loss"] = marker
        # Normal Engine._recover must not advance the cursor from a clock that
        # kept moving after the receiver stopped rendering. It can confirm quiet
        # and clear this record; only this helper may conditionally pause using
        # the exact owned IDs retained above.
        pending["identifiers"] = []
        pending["account_credit"] = 0.0
        session["status"] = "paused"
        state["progress"]["was_running"] = False
        self.engine._consume_current_window(state)
        self.engine._retain_output_recovery(state, pending)
        state["status"] = "Receiver disconnected — awaiting confirmed stop"
        self.engine._save(state)
        return marker

    async def _reconcile(self, marker):
        engine = self.engine
        state = engine._state(marker["plan_id"])
        session = state.get("session")
        if (not session or session["id"] != marker["session_id"]
                or session["config"]["player_id"] != marker["player_id"]):
            return {"status": "recovery_pending", "reason": "The owned session changed; recovery needs review."}
        player_id = marker["player_id"]
        try:
            queue = await engine.ma.queue(player_id)
            if not queue or not queue.get("available", True):
                return {"status": "recovery_pending", "reason": "The old output is unavailable; its stopped state is unconfirmed."}
            owned = engine._queue_item_id(queue) in marker["owned_identifiers"]
            if owned and queue.get("state") in ("playing", "buffering"):
                try:
                    await engine.ma.call("player_queues/pause", {"queue_id": player_id})
                except Exception:
                    # MA might have applied pause before its response was lost.
                    pass
                quiet = await engine._quiet_output(player_id)
                if quiet is None:
                    return {"status": "recovery_pending", "reason": "The old output did not confirm it stopped."}
            elif owned and queue.get("state") not in ("idle", "paused"):
                return {"status": "recovery_pending", "reason": "The old output returned an unknown playback state."}
            elif not owned and queue.get("state") not in ("idle", "paused", "playing", "buffering"):
                return {"status": "recovery_pending", "reason": "The old output returned an unknown playback state."}
            # A replaced foreign queue is not ours to pause. The engine's own
            # session remains paused; an explicit Resume retains normal policy.
        except Exception:
            return {"status": "recovery_pending", "reason": "The old output could not be checked."}

        pending = engine._pending_recovery
        if pending and pending.get("receiver_loss") == marker:
            engine._pending_recovery = None
            engine.store.delete("engine:active")
        state["progress"]["was_running"] = False
        state["status"] = "Paused after receiver disconnect — resume when ready"
        state["error"] = ""
        engine._save(state)
        return {"status": "paused", "plan_id": state["id"], "session_id": session["id"],
                "player_id": player_id, "foreign_queue": not owned}
