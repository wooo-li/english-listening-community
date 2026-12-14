"""Parse the media references stored in plans without contacting a player."""

from urllib.parse import unquote


def split_uri(uri: str, media_type="playlist"):
    if not isinstance(uri, str) or "://" not in uri:
        raise ValueError("Select a valid Music Assistant playlist.")
    provider, path = uri.split("://", 1)
    kind, separator, item_id = path.partition("/")
    if not provider or not separator or kind != media_type or not item_id:
        raise ValueError("Select a valid Music Assistant " + media_type + ".")
    return provider, unquote(item_id)
