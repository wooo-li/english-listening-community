"""Transport-independent validation for listening commands."""

import math
from typing import Any

PLAYBACK_ACTIONS = {"play", "pause", "skip_today", "undo_skip"}


def seek_options(body: dict[str, Any]) -> dict[str, Any]:
    """Reject malformed seek requests before they can reach the player or cursor."""
    position = body.get("position_seconds")
    try:
        valid_position = type(position) is int and position >= 0 and math.isfinite(position)
    except OverflowError:
        valid_position = False
    if not valid_position:
        raise ValueError("Track position must be a whole number of seconds from zero.")
    return {"position_seconds": position, "track_token": current_track_token(body)}


def current_track_token(body):
    track_token = body.get("track_token")
    if not isinstance(track_token, str) or not track_token.strip() or len(track_token) > 256:
        raise ValueError("Provide the current track token before changing its position.")
    return track_token


def save_options(body: dict[str, Any], *, full_config_required: bool = False) -> dict[str, Any]:
    """Validate transport fields before an atomic engine save can mutate state."""
    if not isinstance(body, dict):
        raise ValueError("Provide a plan configuration object.")
    for key in ("reset_playlist", "reset_progress"):
        if key in body and type(body[key]) is not bool:
            raise ValueError("Confirm whether to reset learning progress.")
    revision = expected_revision(body) if "expected_revision" in body else None
    if "player_id" in body:
        if (set(body) - {"action", "request_id", "player_id", "expected_revision"}
                or type(revision) is not int or not isinstance(body["player_id"], str)
                or not body["player_id"].strip()):
            raise ValueError("Invalid output device change.")
        return {"output_player_id": body["player_id"], "expected_revision": revision}
    config = body.get("config")
    if full_config_required or "config" in body:
        if not isinstance(config, dict) or type(revision) is not int:
            raise ValueError("Provide the full plan configuration and its saved revision.")
    options = {"reset_playlist": body.get("reset_playlist", False)}
    if "config" in body:
        options["config"] = config
    if "reset_progress" in body:
        options["reset_progress"] = body["reset_progress"]
    if "expected_revision" in body:
        options["expected_revision"] = revision
    return options


def expected_revision(body):
    revision = body.get("expected_revision") if isinstance(body, dict) else None
    if type(revision) is not int or revision < 0:
        raise ValueError("Provide the saved plan revision.")
    return revision


def volume_options(body):
    value = body.get("value")
    if type(value) is not int or not 0 <= value <= 100:
        raise ValueError("Volume must be a whole number from 0 to 100.")
    expected = body.get("expected_player_id")
    if expected is not None and (not isinstance(expected, str) or not expected.strip()
            or len(expected) > 256 or any(ord(char) < 32 or ord(char) == 127 for char in expected)):
        raise ValueError("Provide a valid expected output device before changing volume.")
    return value, expected
