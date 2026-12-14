"""Read-only estimates of content progress and scheduled calendar days."""
import math
from datetime import timedelta

from .schedule import DAYS, calendar_start, window_expired


def listening_estimate(config, state, tracks, now, *, reset=False):
    progress = {} if reset else state["progress"]
    current = progress.get("snapshot") or tracks
    repeats, rounds = config["track_repeats"], config["group_rounds"]
    if not tracks or not current:
        return {"reason": "empty"}
    for items in (tracks, current):
        if any(type(t.get("duration")) not in (int, float) or not math.isfinite(t["duration"])
               or t["duration"] <= 0 for t in items):
            return {"reason": "unknown_duration"}
    full_round = sum(t["duration"] for t in tracks) * repeats
    completed_rounds = min(rounds, progress.get("round_index", 0))
    if progress.get("completed") or completed_rounds == rounds:
        total = rounds * full_round
        return {"total": total, "done": total, "remaining": 0, "reason": "complete"}

    # Earlier and future rounds are valued at the current list and repeat settings.
    # The engine keeps the current round's track order pinned across list edits.
    total = (rounds - 1) * full_round + sum(t["duration"] for t in current) * repeats
    index = min(progress.get("track_index", 0), len(current))
    done = completed_rounds * full_round + sum(t["duration"] for t in current[:index]) * repeats
    if index < len(current):
        duration = current[index]["duration"]
        done += min(progress.get("repeat_index", 0), repeats - 1) * duration
        done += min(max(progress.get("position", 0), 0), duration)
    remaining = max(0, total - done)
    return {"total": total, "done": done, "remaining": remaining,
            **completion_date(config, state, now, remaining, reset)}


def completion_date(config, state, now, remaining, reset):
    if not remaining:
        return {"reason": "complete"}
    if not config["enabled"]:
        return {"reason": "disabled"}
    if not any(day["enabled"] for day in config["days"].values()):
        return {"reason": "no_days"}
    today = now.date().isoformat()
    session = state.get("session") or {}
    daily = state.get("daily") or {}
    # Each later eligible day contributes its configured duration. Resolve real
    # local start times so a nonexistent daylight-saving start contributes zero.
    for offset in range(3661):
        day = now + timedelta(days=offset)
        rule = config["days"][DAYS[day.weekday()]]
        start = calendar_start(day, rule["start"]) if rule["enabled"] else None
        capacity = rule["minutes"] * 60 if start else 0
        if offset == 0:
            if state.get("skipped_date") == today:
                capacity = 0
            elif (not reset and session.get("date") == today and session.get("kind") == "scheduled"
                  and session.get("status") == "playing"):
                capacity = session["remaining_seconds"]
            elif start:
                same_day = daily.get("date") == today
                pending = same_day and daily.get("scheduled_pending") and not reset
                consumed = state.get("last_schedule") == start.isoformat()
                if reset:
                    old = state["config"]["days"][DAYS[now.weekday()]]
                    old_start = calendar_start(now, old["start"])
                    consumed |= bool(old["enabled"] and old_start == start and start <= now)
                if not pending and (consumed or window_expired(start, rule["minutes"], now)):
                    capacity = 0
                elif same_day and daily.get("initialized"):
                    capacity = max(0, daily["target_seconds"] - daily["played_seconds"])
        remaining -= capacity
        if remaining <= 0:
            return {"date": day.date().isoformat(), "days": offset}
    return {"reason": "over_ten_years"}
