"""Reconcile a persisted queue before allowing another playback start."""

from collections.abc import Awaitable, Callable
from typing import Literal

from .playback import Playback, QueueObservation


RecoveryResult = Literal["recovered", "unknown", "stop_unconfirmed"]


async def reconcile(playback: Playback, player_id: str, recovered: dict, queue: QueueObservation, *,
                    managed: bool, wait_quiet: Callable[[str], Awaitable[QueueObservation | None]],
                    checkpoint: Callable[[QueueObservation, int], None]) -> RecoveryResult:
    """Reconcile an available output. Never charge unobserved time.

    Managed receivers own their rendering clock. Never copy the server's
    reported position into that cursor, even for an owned queue.
    """
    identifiers = recovered.get("identifiers", [])
    item = queue.get("item_id")
    owned = item in identifiers
    playing = queue.get("state") in ("playing", "buffering")
    quiet = queue.get("state") in ("paused", "idle")
    if managed and not quiet and (not playing or not identifiers):
        return "unknown"

    def observe(sample):
        item_id = sample.get("item_id")
        if not managed and item_id in identifiers:
            index = identifiers.index(item_id)
            if index == recovered.get("index"):
                checkpoint(sample, index)

    if not queue.get("ended"):
        observe(queue)
    confirm = (owned and playing) if managed else recovered.get("require_stop_confirmation", False)
    if owned and playing:
        try:
            await playback.pause(player_id)
        except Exception:
            # A lost response can still be followed by a confirmed stop.
            if not confirm:
                raise
    if confirm:
        try:
            stopped = await wait_quiet(player_id)
        except Exception:
            if managed:
                raise
            stopped = None
        if stopped is None:
            return "stop_unconfirmed"
        observe(stopped)
    return "recovered"
