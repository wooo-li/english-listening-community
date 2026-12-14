"""Read-only catalog access. Mutations and sync receipts stay with their owners."""

from typing import Protocol


class MediaCatalog(Protocol):
    async def item(self, kind, provider, item_id): ...
    async def items(self, kind, **filters): ...
    async def rows(self, item_id, *, refresh=False): ...
    async def tracks(self, uri): ...


class MusicAssistantCatalog:
    def __init__(self, client):
        self.client = client

    async def item(self, kind, provider, item_id):
        return await self.client.call(f"music/{kind}s/get", {
            "item_id": item_id, "provider_instance_id_or_domain": provider, "allow_update_metadata": False})

    async def items(self, kind, **filters):
        return await self.client.call(f"music/{kind}s/library_items", filters)

    async def rows(self, item_id, *, refresh=False):
        args = {"item_id": item_id, "provider_instance_id_or_domain": "library", "allow_dynamic_tracks": False}
        if refresh:
            args["force_refresh"] = True
        return await self.client.call("music/playlists/playlist_tracks", args)

    async def tracks(self, uri):
        return await self.client.playlist_tracks(uri)
