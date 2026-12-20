"""Plan transitions. Return changes for the engine to apply under its lock."""

from copy import deepcopy
from datetime import date
import re

from .plans import PLAN_COVER_COUNT, draft_path, validate_config


def creation_config(plan_id, settings):
    if not isinstance(plan_id, str) or not re.fullmatch(r"plan_[0-9a-f]{32}", plan_id):
        raise ValueError("Invalid plan identifier.")
    config = validate_config(settings)
    if not config["playlist_uri"]:
        raise ValueError("Choose a playlist before creating a plan.")
    return config


def check_creation_retry(saved, config):
    if saved["config"] != config or saved["revision"] != 0:
        raise ValueError("This plan already exists.")


def inherits_output(source, config):
    """An archived plan's existing speaker can be asleep when copied."""
    if source is None:
        return False
    if not source.get("archived"):
        raise ValueError("Choose a past plan to copy.")
    return source["config"]["player_id"] == config["player_id"]


def new_plan(plan_id, config, progress):
    # The last byte also determines the cover in the unsaved preview.
    return {"id": plan_id, "fallback_cover": int(plan_id[-2:], 16) % PLAN_COVER_COUNT + 1,
            "config": config, "draft": deepcopy(config), "revision": 0,
            "status": "Not started", "error": "", "progress": progress, "session": None}


def check_editable(state):
    if state.get("archived"):
        raise ValueError("Archived plans are read-only.")


def check_revision(state, revision):
    if revision is not None and (type(revision) is not int or revision != state["revision"]):
        raise ValueError("This plan changed on another device. Reload the plan before saving.")


def archive(state, reason, at, catalog):
    playlist = next((p["name"] for p in catalog if p.get("uri") == state["config"]["playlist_uri"]), "")
    changes = {"archived": {"reason": reason, "at": at, "playlist": playlist}, "revision": state["revision"] + 1}
    if reason == "cancelled":
        changes["status"] = "Cancelled"
    return changes


def schedule_change(state, enabled, *, resume_on=None, today=None):
    if resume_on is not None:
        try:
            day = date.fromisoformat(resume_on)
        except (TypeError, ValueError):
            day = None
        if enabled is not False or day is None or day.isoformat() != resume_on or today is None or day <= today:
            raise ValueError("Choose a future date to resume the plan.")
        if not state["config"].get("playlist_uri"):
            raise ValueError("Choose a playlist before enabling this plan.")
    config = validate_config({**state["config"], "enabled": enabled})
    changes = {"config": config, "revision": state["revision"] + 1}
    if resume_on or state.get("resume_on"):
        changes["resume_on"] = resume_on
    if state["draft"]["enabled"] == state["config"]["enabled"]:
        changes["draft"] = {**state["draft"], "enabled": enabled}
    if not enabled:
        daily = {**state["daily"], "scheduled_pending": False}
        daily.pop("pending_config", None)
        changes["daily"] = daily
    return changes


def edit_draft(state, path, value):
    *parents, key = draft_path(path)
    draft = deepcopy(state["draft"])
    target = draft
    for part in parents:
        target = target[part]
    if target.get(key) == value:
        return {"error": ""}
    target[key] = value
    return {"draft": draft, "revision": state["revision"] + 1, "error": ""}


def discard_draft(state):
    return {"draft": deepcopy(state["config"]), "revision": state["revision"] + 1}


def playlist_changed(state, candidate, allow_reset):
    previous = state["config"]["playlist_uri"]
    changed = candidate["playlist_uri"] != previous
    if changed and previous and not allow_reset:
        raise ValueError("Changing the playlist resets this plan's progress. Confirm Save and reset.")
    return changed


def saved_settings(state, candidate, *, output_only, transferred):
    """Commit settings after any required player stop or progress reset."""
    changes = {"config": candidate, "revision": state["revision"] + 1, "error": ""}
    if (candidate["enabled"] or not candidate.get("playlist_uri")) and state.get("resume_on"):
        changes["resume_on"] = None
    if not output_only:
        changes["draft"] = deepcopy(candidate)
    elif state["draft"].get("player_id") == state["config"]["player_id"]:
        changes["draft"] = {**state["draft"], "player_id": candidate["player_id"]}
    session = state.get("session")
    changes["status"] = ("Output changed — playback remains paused" if transferred
                         else "Saved for next session" if session and session["status"] in ("playing", "paused")
                         else "Plan saved")
    return changes
