"""Audio operations used by the application. Commands do not confirm playback."""

from typing import Protocol, TypedDict


class MAError(RuntimeError):
    """Historical exception name retained for log consumers and integrations."""


PlaybackError = MAError


class QueueObservation(TypedDict, total=False):
    """One queue sample. An item ID identifies an occurrence, not a track URI."""

    item_id: str | None
    available: bool
    state: str
    ended: bool
    elapsed_time: float
    elapsed_time_last_updated: float
    local_sample_time: float | None  # None when the remote clock is unknown.
    playback_speed: float
    resume_pos: float
    audio: dict  # Optional, sanitized audio properties for diagnostics only.


class Playback(Protocol):
    """Implementations report unavailable observations separately from command failures."""

    async def players(self) -> list[dict]: ...
    async def player(self, player_id: str) -> dict | None: ...
    async def playlist_tracks(self, uri: str) -> list[dict]: ...
    async def queue(self, player_id: str) -> QueueObservation | None: ...

    async def prepare(self, player_id: str, uris: list[str]) -> list[str]:
        """Load without playing. Return verified occurrence IDs in requested order."""
        ...

    async def start(self, player_id: str, position: int) -> None: ...
    async def pause(self, player_id: str) -> None: ...
    async def seek(self, player_id: str, position: int) -> None: ...
    async def set_volume(self, player_id: str, value: int) -> None: ...
    async def announce(self, player_id: str, language: str, cue: str) -> None: ...
