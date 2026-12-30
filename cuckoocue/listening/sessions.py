"""Session budgets and accounting. The caller supplies local and monotonic time."""

from copy import deepcopy
from datetime import datetime, timedelta

from .schedule import DAYS


def resumable(session, now):
    return bool(session and session["date"] == now.date().isoformat()
                and session["status"] in ("paused", "playing") and session["remaining_seconds"] > 0)


def _target(config, now):
    return config["days"][DAYS[now.weekday()]]["minutes"] * 60


def daily_budget(daily, config, now, *, initialize=False):
    """Freeze the target on the first shared session, even if the plan changes later."""
    today = now.date().isoformat()
    if not daily or daily.get("date") != today:
        daily = {"date": today, "played_seconds": 0.0, "initialized": False,
                 "scheduled_started": False, "scheduled_pending": False}
    else:
        daily = daily.copy()
    if not daily.get("initialized"):
        daily["target_seconds"] = _target(config, now)
        if initialize:
            daily["initialized"] = True
    daily["remaining_seconds"] = max(0.0, daily["target_seconds"] - daily["played_seconds"])
    return daily


def stopped(session, *, finish):
    remaining = 0.0 if finish else session["remaining_seconds"]
    return {"status": "ended" if remaining <= 0 else "paused", "remaining_seconds": remaining}


def day_changes(state, now):
    """Return rollover changes without rewriting an archived plan or its progress."""
    if state.get("archived"):
        return {}
    daily = daily_budget(state.get("daily"), state["config"], now)
    changes = {"daily": daily}
    session = state.get("session")
    if session and session["date"] != daily["date"] and session["status"] != "ended":
        changes.update(session={**session, **stopped(session, finish=True)},
                       progress={**state["progress"], "session_remaining": 0.0},
                       status="Previous day's session ended")
    return changes


def allocate(daily, config, now, session_id, *, scheduled):
    """Prepare a new session. The engine commits its budget only after playback starts."""
    shared = scheduled or config["manual_time_mode"] == "shared"
    budget = daily_budget(daily, config, now, initialize=True) if shared else None
    amount = float(budget["remaining_seconds"] if shared else _target(config, now))
    session = {"id": session_id, "kind": "scheduled" if scheduled else "manual",
               "date": now.date().isoformat(), "status": "paused", "allocated_seconds": amount,
               "remaining_seconds": amount, "shared": shared, "config": deepcopy(config)}
    return session, budget


def account(session, daily, active, index, position, *, now, monotonic, rendered):
    """Charge only confirmed movement, capped by elapsed time and receiver output."""
    old_index = active.get("account_index", active["index"])
    previous = active.get("account_position", active["last_position"])
    # A lagging queue report must not charge the same audio again when it catches up.
    if index == old_index:
        position = max(position, previous)
    distance = position - previous
    if index > old_index:
        distance += sum(float(e["duration"]) for e in active["entries"][old_index:index])
    if index < old_index:
        distance = 0.0
    elapsed = max(0.0, monotonic - active.get("account_observed", monotonic))
    if session["date"] != now.date().isoformat():
        wall = active.get("account_wall", now)
        if isinstance(wall, str):
            wall = datetime.fromisoformat(wall)
        midnight = datetime.fromisoformat(session["date"]).replace(tzinfo=now.tzinfo) + timedelta(days=1)
        elapsed = min(elapsed, max(0.0, (midnight - wall).total_seconds()))
    # Coarse reports can leave credit until a later observation confirms movement.
    credit = active.get("account_credit", 0.0) + elapsed
    charged = min(max(0.0, distance), credit, session["remaining_seconds"])
    anchors = dict(account_index=index, account_position=position, account_observed=monotonic, account_wall=now)
    if rendered is not None:
        prior = active.get("managed_charged", 0.0)
        charged = min(charged, max(0.0, rendered - prior))
        anchors["managed_charged"] = prior + charged
    anchors["account_credit"] = max(0.0, credit - charged) if distance >= 0 else 0.0
    remaining, changes = apply_charge(session, daily, charged)
    return remaining, changes, anchors


def apply_charge(session, daily, charged):
    """Apply already confirmed seconds to session and calendar budgets."""
    remaining = max(0.0, session["remaining_seconds"] - charged)
    changes = {}
    if daily["date"] == session["date"]:
        if charged > 0:
            totals = dict(daily.get("listening_seconds", {"scheduled": 0.0, "manual": 0.0}))
            totals[session["kind"]] += charged
            changes["listening_seconds"] = totals
        if session["shared"]:
            played = min(daily["target_seconds"], daily["played_seconds"] + charged)
            available = max(0.0, daily["target_seconds"] - played)
            changes.update(played_seconds=played, remaining_seconds=available)
            remaining = min(remaining, available)
    return remaining, changes


def output(state, now):
    """A resumable session owns its output independently of saved edits."""
    session = state.get("session")
    if resumable(session, now):
        return session["config"].get("player_id", "")
    return state["config"].get("player_id", "")
