"""Read-only eligibility shared by live cutover and offline preflight."""

from datetime import datetime

from .schedule import DAYS, due_start, next_start
from .sessions import daily_budget


def upgrade_block_reason(plan, now, automatic_hold=None):
    if (plan.get("session") or {}).get("status") == "playing":
        return "playing"
    config = plan["config"]
    if plan.get("archived") or plan["progress"].get("completed") or not config["enabled"]:
        return None

    def eligible(start):
        return (not automatic_hold or
                start.timestamp() > datetime.fromisoformat(automatic_hold).timestamp())

    today = now.date().isoformat()
    rule = config["days"][DAYS[now.weekday()]]
    skipped = plan.get("skipped_date")
    last = plan.get("last_schedule")
    daily = daily_budget({"played_seconds": 0, **(plan.get("daily") or {})}, config, now)
    if rule["enabled"] and skipped != today and daily["remaining_seconds"] > 0:
        pending = daily.get("scheduled_pending", False)
        start = due_start(now, rule, last_schedule=last, pending=pending)
        if start is not None:
            if pending and daily.get("pending_start"):
                start = datetime.fromisoformat(daily["pending_start"])
            if eligible(start):
                return "pending" if pending else "due"

    future = next_start(config, now, skipped)
    if future and future != last:
        start = datetime.fromisoformat(future)
        if (start.timestamp() - now.timestamp() <= 300 and eligible(start)
                and (start.date() != now.date() or daily["remaining_seconds"] > 0)):
            return "imminent"
    return None
