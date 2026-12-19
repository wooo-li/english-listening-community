"""Plan settings shared by the control page, compatibility clients and engine."""

import copy
import re

from .media_uri import split_uri
from .schedule import DAYS


PLAN_COVER_COUNT = 32
ANNOUNCEMENT_DEFAULTS = {"announcements": True, "announcement_language": "page", "page_language": "en"}


def default_plan(plan_id, player_id=None):
    result = {
        "name": "Plan " + plan_id.rsplit("_", 1)[-1], "enabled": False,
        "cover_illustration": 0, "playlist_uri": "", "track_repeats": 1, "group_rounds": 1,
        "resume": "position", "manual_time_mode": "separate", **ANNOUNCEMENT_DEFAULTS,
        "days": {day: {"enabled": True, "start": "09:00" if i > 4 else "18:00",
                       "minutes": 45 if i > 4 else 30} for i, day in enumerate(DAYS)},
    }
    if player_id is not None:
        result["player_id"] = player_id
    return result


# The optional output is a valid setting even when no instance default exists.
_CONFIG_FIELDS = (*default_plan("plan_1"), "player_id")


def normalize_session_config(value, player_id):
    """Keep the settings in effect when playback started, including legacy fields."""
    result = copy.deepcopy(value)
    result.pop("volume", None)
    result.setdefault("manual_time_mode", "separate")
    result.setdefault("player_id", player_id)
    return result


def normalize_stored_configs(state, plan_id, player_id):
    """Load saved settings and an independent draft without validating unfinished edits."""
    defaults = default_plan(plan_id, player_id)

    def load(key, fallback_player):
        result = normalize_session_config(state.get(key, defaults), fallback_player)
        for field, default in ANNOUNCEMENT_DEFAULTS.items():
            result.setdefault(field, default)
        return result

    config = load("config", player_id)
    # A missing draft starts fresh. Only an existing draft without an output
    # inherits the saved selection.
    return config, load("draft", config["player_id"])


def draft_path(path):
    """Allow partial edits only at known settings. Validate their values on save."""
    parts = path.split(".")
    if len(parts) == 1 and path in _CONFIG_FIELDS and path != "days":
        return parts
    if len(parts) == 3 and parts[0] == "days" and parts[1] in DAYS and parts[2] in ("enabled", "start", "minutes"):
        return parts
    raise ValueError("Unknown plan setting.")


def validate_config(value, *, saved=None):
    """Return independent settings for a new plan or an edit to a saved plan."""
    if not isinstance(value, dict):
        raise ValueError("Invalid plan settings.")
    result = {key: copy.deepcopy(value[key]) for key in _CONFIG_FIELDS if key in value}
    if saved is not None:
        # Earlier clients omit these fields. An explicit invalid value must
        # still be rejected, even when the saved plan has a valid value.
        result.setdefault("cover_illustration", saved.get("cover_illustration", 0))
        result.setdefault("player_id", saved["player_id"])
    result.setdefault("manual_time_mode", "separate")
    for key, default in ANNOUNCEMENT_DEFAULTS.items():
        result.setdefault(key, saved.get(key, default) if saved is not None else default)
    if (type(result["announcements"]) is not bool or result["announcement_language"] not in ("page", "zh", "en")
            or result["page_language"] not in ("zh", "en")):
        raise ValueError("Choose valid voice announcement settings.")
    cover = result.setdefault("cover_illustration", 0)
    if type(cover) is not int or not 0 <= cover <= PLAN_COVER_COUNT:
        raise ValueError("Choose a valid plan cover.")
    player_id = result.get("player_id")
    if (not isinstance(player_id, str) or not player_id.strip() or len(player_id) > 256
            or any(ord(char) < 32 or ord(char) == 127 for char in player_id)):
        raise ValueError("Choose a valid output device.")
    name = result.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
        raise ValueError("Enter a plan name containing 1–64 characters.")
    result["name"] = name.strip()
    if type(result.get("enabled")) is not bool:
        raise ValueError("Plan enabled must be true or false.")
    uri = result.get("playlist_uri", "")
    if uri:
        split_uri(uri)
    elif result["enabled"]:
        raise ValueError("Choose a playlist before enabling this plan.")
    for field, low, high in (("track_repeats", 1, 20), ("group_rounds", 1, 100)):
        if type(result.get(field)) is not int or not low <= result[field] <= high:
            raise ValueError(f"{field.replace('_', ' ').capitalize()} must be between {low} and {high}.")
    if result.get("manual_time_mode") not in ("separate", "shared"):
        raise ValueError("Choose a valid manual listening mode.")
    if result.get("resume") not in ("position", "restart_track"):
        raise ValueError("Choose a valid resume mode.")
    if not isinstance(result.get("days"), dict) or set(result["days"]) != set(DAYS):
        raise ValueError("Configure all seven days independently.")
    for day in DAYS:
        rule = result["days"][day]
        if not isinstance(rule, dict) or type(rule.get("enabled")) is not bool:
            raise ValueError("Invalid daily schedule.")
        if not isinstance(rule.get("start"), str) or not re.fullmatch(r"(?:[01]?[0-9]|2[0-3]):[0-5][0-9]", rule["start"]):
            raise ValueError(f"Enter a valid start time for {day.capitalize()} (HH:MM).")
        rule["start"] = rule["start"].zfill(5)
        if type(rule.get("minutes")) is not int or not 1 <= rule["minutes"] <= 120:
            raise ValueError("Session duration must be between 1 and 120 minutes.")
    return result
