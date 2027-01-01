"""Learning cursor and repeat rules. No player or persistence dependencies."""

import hashlib
import json
import math


def new_progress(cursor_id):
    return {"track_name": "", "track_index": 0, "track_count": 0, "position": 0.0,
            "repeat_index": 0, "round_index": 0, "completed": False,
            "session_remaining": 0.0, "snapshot": [], "was_running": False,
            "cursor_id": cursor_id}


def seek_info(state):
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
    return result


def seek_target(info, track_token, position_seconds):
    if track_token != info["track_token"]:
        raise ValueError("The track changed. Refresh its position before seeking.")
    if not info["available"]:
        raise ValueError("Track seeking is unavailable for this playback state.")
    # Leave at least one second before EOF. A drag alone must never
    # look like a naturally completed play or playlist round.
    return min(position_seconds, math.floor(info["duration_seconds"]-1))


def prepare_batch(progress, config, *, continuing, limit):
    progress = progress.copy()
    tracks = progress["snapshot"]
    if progress["track_index"] >= len(tracks):
        progress["track_index"] = progress["repeat_index"] = 0
        progress["position"] = 0
    progress["repeat_index"] = min(progress["repeat_index"], config["track_repeats"] - 1)
    if config["resume"] == "restart_track" and not continuing and not progress.get("seek_position_override"):
        progress["position"] = 0
    entries = []
    track_index, repeat_index = progress["track_index"], progress["repeat_index"]
    while track_index < len(tracks) and len(entries) < limit:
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
    changes = dict(track_index=progress["track_index"], repeat_index=progress["repeat_index"],
                   position=float(start_position))
    return changes, entries, saved_position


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


def checkpoint(active, index, position, session):
    """Keep confirmed movement when a terminal report briefly resets to zero."""
    entry = active["entries"][index]
    if index == active.get("account_index"):
        position = max(position, active.get("account_position", position))
    changes = dict(track_index=entry["track_index"], repeat_index=entry["repeat_index"],
                   position=position, track_name=entry["name"])
    if session:
        changes["session_remaining"] = session["remaining_seconds"]
    return changes


def complete(progress, config):
    return progress["completed"] or progress["round_index"] >= config["group_rounds"]


def selection_token(state, tracks, playback_state, day):
    """Bind a list to its plan, round, occurrence and order, never to elapsed time."""
    progress = state["progress"]
    identity = [state["id"], state["revision"], day, playback_state,
                progress.get("cursor_id"), progress["round_index"], progress["track_index"],
                seek_info(state)["track_token"], state["config"]["playlist_uri"],
                [(t["uri"], t["name"], t["duration"]) for t in tracks]]
    return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()


def select_track(index, tracks):
    """Start the chosen occurrence in this round without spending any listening time."""
    if type(index) is not int or not 0 <= index < len(tracks):
        raise ValueError("Choose a track from this plan.")
    return dict(track_index=index, track_name=tracks[index]["name"], track_count=len(tracks),
                position=0.0, repeat_index=0, was_running=False)


def next_track(progress, config):
    """Skip the remaining plays of this track without completing the plan."""
    tracks = progress.get("snapshot") or []
    index = progress["track_index"]
    if len(tracks) < 2 or not 0 <= index < len(tracks) or complete(progress, config):
        return None
    changes = advance(progress, {"track_index": index, "repeat_index": config["track_repeats"] - 1}, config)
    if changes.get("completed"):
        return None
    if changes["track_index"]:
        changes["track_name"] = tracks[changes["track_index"]]["name"]
    return changes


def advance(progress, entry, config):
    """Move past a confirmed batch end. Refresh the snapshot only between rounds."""
    index, repeat = entry["track_index"], entry["repeat_index"] + 1
    if repeat >= config["track_repeats"]:
        index, repeat = index + 1, 0
    changes = dict(track_index=index, repeat_index=repeat, position=0, was_running=False)
    count = len(progress["snapshot"])
    if index >= count:
        changes.update(finished_round_tracks=count, round_index=progress["round_index"] + 1,
                       track_index=0, repeat_index=0, snapshot=[], track_count=0, track_name="")
    if complete({**progress, **changes}, config):
        changes["completed"] = True
    return changes
