"""Translate playback operations and queue observations to and from Music Assistant."""

from .ma import MAError
from .ma_audio import audio_snapshot
from .media_uri import item_matches_uri
from .playback import QueueObservation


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
                      "local_sample_time", "playback_speed", "resume_pos"):
            if field in raw:
                sample[field] = raw[field]
        sample["audio"] = audio_snapshot(raw, player_id)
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
