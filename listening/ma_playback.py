"""Translate playback operations and queue observations to and from Music Assistant."""

from urllib.parse import unquote

from .ma import MAError
from .media_uri import split_uri
from .playback import QueueObservation


def item_matches_uri(item, expected):
    """MA may resolve a provider URI to its corresponding library track."""
    media = item.get("media_item") or {}
    if unquote(media.get("uri", "")) == unquote(expected):
        return True
    provider, item_id = split_uri(expected, "track")
    return any(
        provider in (mapping.get("provider_instance"), mapping.get("provider_domain"))
        and unquote(str(mapping.get("item_id", ""))) == item_id
        for mapping in media.get("provider_mappings", [])
    )


class MusicAssistantPlayback:
    def __init__(self, client):
        self.client = client

    async def players(self):
        return await self.client.players()

    async def player(self, player_id):
        if hasattr(self.client, "player"):
            return await self.client.player(player_id)
        return await self.client.call("players/get", {"player_id": player_id})

    async def playlist_tracks(self, uri):
        return await self.client.playlist_tracks(uri)

    async def queue(self, player_id) -> QueueObservation | None:
        raw = await self.client.queue(player_id)
        if not raw:
            return None
        sample = QueueObservation(item_id=(raw.get("current_item") or {}).get("queue_item_id"))
        for field in ("available", "state", "ended", "elapsed_time", "elapsed_time_last_updated",
                      "playback_speed", "resume_pos"):
            if field in raw:
                sample[field] = raw[field]
        return sample

    async def prepare(self, player_id, uris):
        await self.client.call("player_queues/clear", {"queue_id": player_id})
        for command, args in (("player_queues/repeat", {"repeat_mode": "off"}),
                              ("player_queues/shuffle", {"shuffle_enabled": False}),
                              ("player_queues/autoplay", {"autoplay_enabled": False}),
                              ("player_queues/crossfade", {"crossfade_enabled": False})):
            await self.client.call(command, {"queue_id": player_id, **args})
        await self.client.call("player_queues/play_media", {"queue_id": player_id,
                               "media": list(uris), "option": "add", "shuffle": False})
        loaded = await self.client.queue_items(player_id)
        if len(loaded) != len(uris) or not all(item_matches_uri(item, uri) for item, uri in zip(loaded, uris)):
            raise MAError("Music Assistant did not preserve the requested listening sequence.")
        return [item["queue_item_id"] for item in loaded]

    async def start(self, player_id, position):
        await self.client.call("player_queues/play_index", {"queue_id": player_id, "index": 0,
                               "seek_position": position, "fade_in": False})

    async def pause(self, player_id):
        await self.client.call("player_queues/pause", {"queue_id": player_id})

    async def seek(self, player_id, position):
        if hasattr(self.client, "seek"):
            await self.client.seek(player_id, position)
        else:
            await self.client.call("player_queues/seek", {"queue_id": player_id, "position": position})

    async def set_volume(self, player_id, value):
        if hasattr(self.client, "set_volume"):
            await self.client.set_volume(player_id, value)
        else:
            await self.client.call("players/cmd/volume_set", {"player_id": player_id, "volume_level": value})

    async def announce(self, player_id, language, cue):
        await self.client.announce(player_id, language, cue)
