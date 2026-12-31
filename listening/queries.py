"""Plan projections. No live state escapes the synchronous read."""

from copy import deepcopy
from itertools import groupby
from math import fsum

from .media_uri import split_uri


def history_breakdown(rows):
    """Round each daily total once, then give spare seconds to the largest fractions."""
    result = {}
    for day, group in groupby(rows, key=lambda row: row[0]):
        entries = [dict(plan_id=plan_id, scheduled=scheduled, manual=manual)
                   for _, plan_id, scheduled, manual in group]
        for key in ("scheduled", "manual"):
            seconds = [item[key] for item in entries]
            remaining = round(fsum(seconds)) - sum(int(value) for value in seconds)
            order = sorted(range(len(entries)), key=lambda i: seconds[i] % 1, reverse=True)
            extra = set(order[:remaining])
            for i, item in enumerate(entries):
                item[key] = int(seconds[i]) + (i in extra)
        result[day] = [item for item in entries if item["scheduled"] or item["manual"]]
    return result


def playlist_keys(item):
    keys = {split_uri(item["uri"])}
    for mapping in item.get("provider_mappings", []):
        keys.add((mapping["provider_instance"], str(mapping["item_id"])))
    return frozenset(keys)


def config_key(config):
    try:
        return split_uri((config or {}).get("playlist_uri"))
    except ValueError:
        return None


def playlist_references(plans, keys):
    names = []
    for state in plans:
        if state.get("archived"):
            continue
        configs = [state["config"], state.get("draft"), (state.get("session") or {}).get("config")]
        daily = state.get("daily") or {}
        if daily.get("scheduled_pending"):
            configs.append(daily.get("pending_config"))
        if any(config_key(config) in keys for config in configs):
            names.append(state["config"]["name"])
    return names


def estimate_snapshot(state):
    view = {key: state.get(key) for key in ("config", "progress", "skipped_date", "last_schedule")}
    for name, fields in (
        ("daily", ("date", "scheduled_pending", "initialized", "target_seconds", "played_seconds")),
        ("session", ("date", "kind", "status", "remaining_seconds")),
    ):
        record = state.get(name) or {}
        view[name] = {key: record[key] for key in fields if key in record}
    return deepcopy(view)
