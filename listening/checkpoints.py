"""Durable listening state and the engine's per-process write barrier."""

from datetime import datetime
from typing import Protocol


class CheckpointStore(Protocol):
    """Snapshot reads and a single atomic write for all playback state."""

    def get(self, key, default=None): ...
    def set(self, key, value): ...
    def items(self, prefix=""): ...
    def listening_by_plan(self, start, end): ...

    def save_plan(self, state, *, active, automatic_hold):
        """Commit plan, history, queue and hold together.

        A queue owned by another plan must keep its last committed snapshot.
        An absent queue clears ownership.
        """
        ...


def queue_snapshot(active):
    if active is None:
        return None
    snapshot = active.copy()
    if isinstance(snapshot.get("account_wall"), datetime):
        snapshot["account_wall"] = snapshot["account_wall"].isoformat()
    return snapshot


class CheckpointWriter:
    """Only a new writer after reload can resume writes after a failed commit."""

    def __init__(self, store: CheckpointStore):
        self.store = store
        self.failed = False
        self._last_saved = {}

    def due(self, plan_id, stamp):
        return stamp - self._last_saved.get(plan_id, 0) >= 5

    def commit(self, state, *, active, pending, automatic_hold, stamp):
        if self.failed:
            raise RuntimeError("Cannot save after an interrupted checkpoint.")
        try:
            self.store.save_plan(state, active=queue_snapshot(active or pending), automatic_hold=automatic_hold)
        except Exception:
            # The in-memory state may be ahead of disk. A later tick, an
            # unrelated command or shutdown must never flush that state.
            self.failed = True
            raise
        self._last_saved[state["id"]] = stamp
