"""Pure playback decisions. The engine owns all commands and commits."""
from enum import StrEnum


class Pause(StrEnum):
    PAUSED = "pause"
    DAY = "day_boundary"
    FINISHED = "time_budget_exhausted"
    SHUTDOWN = "service_shutdown"
    REPLACED = "another_plan_started"
    RESET = "progress_reset"
    SEEK_UNCERTAIN = "seek_unconfirmed"
    SEEK_EXPIRED = "seek_expired"
    RECONNECTED = "reconnect_cursor_changed"
    TRACK_CHANGED = "external_track_change"
    EARLY_END = "unexpected_queue_end"

    def reason(self, action):
        if self is Pause.SEEK_EXPIRED:
            return "seek_unconfirmed"
        return {"pause": "user_pause", "skip_today": "skip_today", "undo_skip": "undo_skip",
                "reset": "progress_reset"}.get(action, self.value)


def cue_language(config):
    if not config.get("announcements", True):
        return None
    language = config.get("announcement_language", "page")
    return config.get("page_language", "en") if language == "page" else language


def opening_cue(*, continuing, scheduled, resumable):
    return not continuing and (scheduled or not resumable)


def batch_result(completed, remaining):
    if completed:
        return "complete"
    return "continue" if remaining > 0 else "end"


def queue_state(queue, identifiers):
    # Offline devices can still report stale or foreign queue items.
    if not queue or not queue.get("available", True):
        return "unavailable"
    return "owned" if queue.get("item_id") in identifiers else "foreign"


def seek_observation(pending, queue, same_item, now):
    """Only a fresh observation near the expected position can advance time."""
    if pending.get("uncertain"):
        return Pause.SEEK_UNCERTAIN, None
    if not same_item or queue.get("ended") or now - pending["started"] > 10:
        return Pause.SEEK_EXPIRED, None
    reported = queue.get("local_sample_time") or queue.get("elapsed_time_last_updated")
    try:
        fresh = reported is None or float(reported) >= pending["issued_at"]
        position = max(0.0, float(queue.get("elapsed_time") or 0))
        distance = position - pending["target"]
        # A dated report may include time spent waiting for the seek RPC.
        anchor = (pending.get("request_started", pending["started"])
                  if reported is not None else pending["started"])
        close = -.25 <= distance <= max(0.0, now - anchor) + 2
    except (TypeError, ValueError, OverflowError):
        return None, None
    if fresh and close and queue.get("state") == "playing":
        return None, position
    return None, None


MANAGED_EOF_METADATA_TOLERANCE = .25
MANAGED_EOF_METADATA_FRACTION = .01


def managed_distance(active, index, position=0.0):
    return (sum(float(entry["duration"]) for entry in active["entries"][:index])
            + position-active.get("managed_start_position", 0.0))


def plausible_completion(active, target_index, include_target=False, *, drained_tail=False, rendered, now):
    if rendered is not None:
        # Managed playback may intentionally trail MA while its authorized
        # first chunks or final output buffer drain. MA's earlier idle_at
        # is not the end of actual local audio; use renderer evidence for
        # the expected occurrence boundary instead of the MA wall clock.
        position = float(active["entries"][target_index]["duration"]) if include_target else 0.0
        boundary = max(0.0, managed_distance(active, target_index, position))
        tolerance = min(MANAGED_EOF_METADATA_TOLERANCE, boundary*MANAGED_EOF_METADATA_FRACTION)
        allowed_tail = (drained_tail and rendered > 0 and include_target and target_index == len(active["entries"])-1
                        and 0 <= boundary-rendered <= tolerance)
        return target_index >= active["index"] and (rendered+1e-6 >= boundary or allowed_tail)
    if not active["last_playing"]:
        return False
    old = active["index"]
    if target_index < old:
        return False
    expected = max(0, active["entries"][old]["duration"]-active["last_position"])
    stop = target_index + (1 if include_target else 0)
    expected += sum(entry["duration"] for entry in active["entries"][old+1:stop])
    observed_until = active["idle_at"] if active["idle_at"] is not None else now
    return observed_until-active["last_observed"]+.35 >= expected
