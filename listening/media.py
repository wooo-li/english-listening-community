"""Catalog and mutation ports. Receipts stay with the calling application service."""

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


class MediaWriter(Protocol):
    async def sync(self, provider, kinds): ...
    async def task(self, task_id): ...
    async def create(self, name): ...
    async def update(self, item_id, changes): ...
    async def remove(self, item_id, *, file_removed): ...
    async def add_tracks(self, item_id, uris): ...
    async def remove_tracks(self, item_id, positions): ...


class MusicAssistantWriter:
    def __init__(self, client):
        self.client = client

    async def sync(self, provider, kinds):
        return await self.client.call("music/sync", {"providers": [provider], "media_types": list(kinds)})

    async def task(self, task_id):
        return await self.client.call("tasks/get", {"task_id": task_id})

    async def create(self, name):
        return await self.client.call("music/playlists/create_playlist", {
            "name": name, "media_types": ["track"], "provider_instance_or_domain": "builtin"})

    async def update(self, item_id, changes):
        return await self.client.call("music/playlists/update", {
            "item_id": item_id, "update": changes, "overwrite": True})

    async def remove(self, item_id, *, file_removed):
        if file_removed:
            return await self.client.call("music/playlists/remove", {"item_id": item_id, "recursive": False})
        return await self.client.call("music/library/remove_item", {
            "media_type": "playlist", "library_item_id": item_id, "recursive": False})

    async def add_tracks(self, item_id, uris):
        return await self.client.call("music/playlists/add_playlist_tracks", {
            "db_playlist_id": item_id, "uris": uris})

    async def remove_tracks(self, item_id, positions):
        return await self.client.call("music/playlists/remove_playlist_tracks", {
            "db_playlist_id": item_id, "positions_to_remove": positions})
