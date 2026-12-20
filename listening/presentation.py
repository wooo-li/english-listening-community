"""Detached household plan views. No commands, persistence or player reads."""
import copy
import math

from . import progress as cursor, sessions
from .schedule import next_start
from .decisions import Pause


PAUSE_STATUS = {
    Pause.PAUSED: "Paused",
    Pause.DAY: "Previous day's session ended",
    Pause.FINISHED: "Session finished",
    Pause.SHUTDOWN: "Paused: service stopped",
    Pause.REPLACED: "Paused: another plan started",
    Pause.RESET: "Paused: progress reset",
    Pause.SEEK_UNCERTAIN: "Paused: track seek was not confirmed",
    Pause.SEEK_EXPIRED: "Paused: player did not confirm the requested track position",
    Pause.RECONNECTED: "Paused after reconnection — resume from saved progress",
    Pause.TRACK_CHANGED: "Paused: track was changed outside this plan",
    Pause.EARLY_END: "Paused: playback ended before this track was completed",
}


def unknown_player(player_id):
    return {"player_id": player_id, "available": None if player_id else False,
            "volume_level": None, "muted": False}


def observation(active, application_state):
    confirmed = bool(active and active.get("logged_observed_state") == "playing")
    if active and not confirmed and application_state == "Playing":
        application_state = "Starting"
    return {"application_state": application_state, "playback_confirmed": confirmed}


def plan_view(record, now, players, active, *, recovering):
    plan_id = record['id']
    if active and active['plan_id'] != plan_id:
        active = None
    state = copy.deepcopy(record)
    if not state.get("archived"):
        state.update(sessions.day_changes(state, now))
        if state.get("skipped_date") != now.date().isoformat():
            state.pop("skipped_date", None)
    session = state.get("session")
    state["session_config"] = copy.deepcopy(session["config"]) if session else None
    state["dirty"] = state["draft"] != state["config"]
    state["next_run"] = None if state.get("archived") or state["progress"].get("completed") else next_start(
        state["config"], now, state.get("skipped_date"))
    if state.get("archived", {}).get("reason") == "cancelled":
        label = "Cancelled"
    elif state.get("skipped_date") == now.date().isoformat():
        label = "Skipped today"
    elif state["progress"].get("completed"):
        label = "Completed"
    elif session and session["status"] == "playing" and active:
        label = "Playing"
    elif (session and session["status"] == "paused" and session["remaining_seconds"] > 0
          and session["date"] == now.date().isoformat()):
        label = "Paused"
    elif session and session["status"] == "ended":
        label = "Session ended"
    else:
        label = "Ready"
    state["playback_confirmed"] = observation(active, label)["playback_confirmed"]
    state["playback_state"] = label
    state["actions"] = {"Playing": ["pause", "skip_today"], "Paused": ["play", "skip_today"],
        "Skipped today": ["undo_skip"], "Ready": ["play"], "Session ended": ["play"]}.get(label, [])
    if state.get("archived"):
        state["actions"] = []
    state["progress"]["session_remaining"] = session["remaining_seconds"] if session else 0.0
    tracks = state["progress"].get("snapshot") or []
    index = state["progress"].get("track_index", 0)
    track = tracks[index] if 0 <= index < len(tracks) else {}
    state["progress"]["track_duration"] = track.get("duration")
    state["progress"]["track_uri"] = track.get("uri")
    player_id = sessions.output(state, now)
    player = players.get(player_id) or unknown_player(player_id)
    state["seek"] = seek_info(state, label, player, active, recovering)
    if (not state.get("archived") and label in ("Playing", "Paused")
            and state["seek"]["track_token"] and not recovering
            and (label == "Paused" or (player.get("available") is not False and not active.get("seek_pending")))
            and cursor.next_track(state["progress"], session["config"])):
        state["actions"].insert(1, "skip_track")
    state["progress"].pop("snapshot", None)
    state["progress"].pop("was_running", None)
    state["progress"].pop("cursor_id", None)
    state["progress"].pop("seek_position_override", None)
    state["player"] = copy.deepcopy(player)
    return state


def seek_info(state, label, player, active, recovering):
    result = cursor.seek_info(state)
    duration = result["duration_seconds"]
    if duration is None:
        return result
    result["available"] = bool(label in ("Playing", "Paused") and math.floor(duration-1) >= 1
        and player.get("available") is not False and not recovering
        and not (active and active.get("seek_pending")))
    return result
