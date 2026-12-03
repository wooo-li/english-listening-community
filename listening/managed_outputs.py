"""Public lifecycle boundary for outputs owned by this listening instance.

Ordinary MA/network speakers do not implement this contract. A managed browser
receiver must fail closed on connection/audio loss, acknowledge an empty fresh
renderer before MA starts a stream, and supply bounded observed audio progress.
The engine remains the sole owner of plan/session/queue and listening budgets.
"""

from typing import Protocol


class ManagedOutputs(Protocol):
    def is_managed(self, player_id: str) -> bool:
        """Include durable mappings, even while no browser is connected."""
        ...

    def ready(self, player_id: str, generation: str | None = None) -> bool:
        """Current, fresh, audio-running generation; no permit is implied."""
        ...

    async def announce(self, player_id: str, language: str, cue: str) -> None:
        """Play a bundled cue on this receiver, outside the content render clock."""
        ...

    async def prepare_start(self, player_id: str, plan_id: str, session_id: str,
                            attempt_id: str) -> dict:
        """Return generation/permit_id only after renderer reset/permit ACK."""
        ...

    def rendered_seconds(self, player_id: str, generation: str,
                         permit_id: str) -> float:
        """Cumulative observed audio progress per permit, never queued duration."""
        ...

    def drained(self, player_id: str, generation: str, permit_id: str) -> bool:
        """Fresh authorized final stream has no pending/scheduled audio tail."""
        ...

    async def revoke(self, player_id: str, generation: str, permit_id: str) -> None:
        """Close permission; never call back into the locked Engine inline."""
        ...
