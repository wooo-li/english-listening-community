"""Short-lived control feedback, separate from the durable listening clock."""
from dataclasses import dataclass

MIN_FEEDBACK = 2.0
CONFIRM_TIMEOUT = 5.0


@dataclass
class PlaybackTransition:
    action: str
    player_id: str
    session_id: str
    identifiers: tuple[str, ...]
    started: float
    confirmed: bool = False
    request_id: str | None = None

    def phase(self, now):
        elapsed = now - self.started
        if self.confirmed and elapsed >= MIN_FEEDBACK:
            return None
        return "unconfirmed" if elapsed >= CONFIRM_TIMEOUT else "pending"

    @staticmethod
    def present(view, action, phase):
        view["playback_transition"] = {"action": action, "phase": phase}
        view["seek"]["available"] = False
        view["actions"] = []
        if phase == "unconfirmed":
            # A failed pause must never turn the same tap into a play command.
            view["actions"] = ["pause"] if action == "pause" else ["play", "pause"]

    async def check_output(self, playback, playing):
        # During resume the regular poll verifies the queue's ownership and
        # progress. Never infer playback from a different stream on this device.
        if self.action == "play" and not playing:
            return False
        player = await playback.player(self.player_id)
        if not player or not player.get("available", True):
            return False
        output = player.get("playback_state", player.get("state"))
        if self.action == "play":
            return output == "playing"
        if output not in ("idle", "paused"):
            return False
        queue = await playback.queue(self.player_id)
        return bool(queue and queue.get("available", True) and queue.get("state") in ("idle", "paused"))
