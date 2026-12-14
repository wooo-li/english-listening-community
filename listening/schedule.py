"""Listening calendar rules. Callers supply local time and own all state changes."""

from datetime import UTC, datetime, timedelta


DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def calendar_start(day: datetime, clock: str) -> datetime | None:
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


def next_start(config, now: datetime, skipped_date: str | None = None) -> str | None:
    """Return the next strictly future start, including this weekday next week."""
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


def window_expired(start: datetime, minutes: int, now: datetime) -> bool:
    """The end is exclusive, measured in elapsed minutes across clock changes."""
    return now.timestamp() >= start.timestamp() + minutes * 60


def due_start(now: datetime, rule, *, last_schedule: str | None, pending: bool) -> datetime | None:
    """Return today's candidate before plan, weekday and output eligibility checks.

    A pending session already qualified earlier. It can outlive its start
    window and have a recorded start. The engine owns its original settings.
    """
    start = calendar_start(now, rule["start"])
    if start is None or pending:
        return start
    if last_schedule == start.isoformat() or now.timestamp() < start.timestamp():
        return None
    if window_expired(start, rule["minutes"], now):
        return None
    return start


def consumable_start(now: datetime, rule) -> datetime | None:
    """A pause or skip can consume an enabled start even after its window closes."""
    start = calendar_start(now, rule["start"])
    if rule["enabled"] and start is not None and start.timestamp() <= now.timestamp():
        return start
    return None
