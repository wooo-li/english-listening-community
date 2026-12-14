"""Load compatible snapshots in checkpoint order without touching playback."""

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
import secrets
import uuid

from .checkpoints import CheckpointStore
from .plans import PLAN_COVER_COUNT, normalize_session_config, normalize_stored_configs
from .schedule import DAYS


@dataclass
class Prepared:
    state: dict
    archived: bool = False
    completed: bool = False
    completed_at: str | None = None
    restored: bool = False


def paused(state):
    return not state.get("archived") and (state.get("session") or {}).get("status") == "paused"


@dataclass
class Startup:
    store: CheckpointStore
    player_id: str
    now: datetime
    history_since: str
    pending: dict | None
    hold: str | None

    def hold_paused(self, plans):
        return any(paused(state) and state["session"]["date"] == self.now.date().isoformat()
                   for state in plans)

    def plans(self, managed, new_progress):
        stored = self.store.items("plan:")
        for plan_id in dict.fromkeys(["plan_1", "plan_2", "plan_3", *(key[5:] for key in stored)]):
            key = "plan:" + plan_id
            saved = stored.get(key)
            plan = prepare(saved, plan_id, self.player_id, self.now, self.pending, managed, new_progress)
            if plan.archived and "fallback_cover" not in saved:
                self.store.set(key, plan.state)
            yield plan


def load(store, player_id, now):
    since = store.get("history:since")
    if since is None:
        since = now.isoformat()
        store.set("history:since", since)
    pending = store.get("engine:active")
    if pending:
        pending.setdefault("config", {}).setdefault("player_id", player_id)
        pending.setdefault("player_id", pending["config"]["player_id"])
    return Startup(store, player_id, now, since, pending, store.get("engine:automatic_hold"))


def prepare(saved, plan_id, player_id, now, pending, managed, new_progress):
    """Normalize a copy and attach the recovered session only to its owner."""
    state = deepcopy(saved) if saved is not None else {
        "id": plan_id,
        "status": "Not started", "error": "", "progress": new_progress(),
    }
    migrate_cover = "fallback_cover" not in state
    if migrate_cover:
        state["fallback_cover"] = secrets.randbelow(PLAN_COVER_COUNT) + 1
    state["config"], state["draft"] = normalize_stored_configs(state, plan_id, player_id)
    state.setdefault("progress", new_progress())
    state.setdefault("revision", 0)
    state.setdefault("session", None)
    state.setdefault("daily", None)
    if state["daily"] and state["daily"].get("pending_config"):
        state["daily"]["pending_config"].setdefault("player_id", player_id)
    if state.get("archived"):
        return Prepared(state, archived=True)
    progress = state["progress"]
    if managed and progress.get("completed") and state.get("daily"):
        date = (state.get("session") or {}).get("date") or state["daily"].get("date")
        return Prepared(state, completed=True, completed_at=date)
    progress.setdefault("cursor_id", uuid.uuid4().hex)
    # Upgrade legacy paused sessions without discarding the learning cursor.
    if (not state["session"] and progress.get("session_remaining", 0) > 0
            and progress.get("session_date") == now.date().isoformat()):
        recovered = pending or {}
        old_config = state["config"]
        if recovered.get("plan_id") == plan_id:
            old_config = recovered.get("config") or old_config
        amount = old_config["days"][DAYS[now.weekday()]]["minutes"] * 60
        state["session"] = {"kind": "manual", "date": progress["session_date"],
            "status": "paused", "allocated_seconds": amount,
            "remaining_seconds": min(amount, float(progress["session_remaining"])),
            "shared": False, "config": old_config}
    if state["session"]:
        state["session"].setdefault("id", uuid.uuid4().hex)
        state["session"]["config"] = normalize_session_config(state["session"]["config"], player_id)
        if state["session"]["status"] == "playing":
            state["session"]["status"] = "paused"
            state["status"] = "Paused after service restart"
    if progress.get("was_running"):
        state["status"] = "Paused after service restart"
    if (pending or {}).get("plan_id") == plan_id:
        session = state.get("session") or {}
        pending.setdefault("session_id", session.get("id") or uuid.uuid4().hex)
    restored = bool(state["session"] and (progress.get("was_running")
                                          or state["status"] == "Paused after service restart"))
    return Prepared(state, restored=restored)
