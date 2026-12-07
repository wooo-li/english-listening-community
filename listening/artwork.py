"""Resolve the first playlist item's artwork on demand, without a second image library."""
import asyncio
from collections import OrderedDict
from dataclasses import dataclass
import re
import time
import unicodedata

import aiohttp

from .ma import MAError, split_uri


def norm(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


def isbn(value):
    digits = re.sub(r"[\s-]", "", str(value)).upper()
    if re.fullmatch(r"97[89]\d{10}", digits):
        if sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits)) % 10 == 0:
            return digits
    if re.fullmatch(r"\d{9}[\dX]", digits):
        if sum((10-i) * (10 if d == "X" else int(d)) for i, d in enumerate(digits)) % 11 == 0:
            return digits
    return ""


def file_book_tags(path):
    """MA doesn't expose all custom ISBN tags on tracks imported as music."""
    import mutagen
    try:
        audio = mutagen.File(path)
        tags = audio.tags if audio else {}
        result = {}
        for key in ("isbn", "TXXX:ISBN", "----:com.apple.iTunes:ISBN", "ISBN"):
            value = (tags or {}).get(key)
            value = getattr(value, "text", value)
            if isinstance(value, (tuple, list)) and value:
                value = value[0]
            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="replace")
            if found := isbn(value):
                result["isbn"] = found
                break
        return result
    except (OSError, ValueError, mutagen.MutagenError):
        return {}


@dataclass(frozen=True)
class Cover:
    jpeg: bytes = b""
    book_url: str = ""


def remember(cache, key, value, seconds, limit):
    cache[key] = (time.monotonic() + seconds, value)
    cache.move_to_end(key)
    if len(cache) > limit:
        cache.popitem(last=False)
    return value


def cached(cache, key):
    entry = cache.get(key)
    if entry and entry[0] > time.monotonic():
        cache.move_to_end(key)
        return entry[1]
    return None


class PlaylistArtwork:
    def __init__(self, library):
        self.library = library
        self.ma = library.ma
        self.covers = OrderedDict()
        self.books = OrderedDict()
        self.slots = asyncio.Semaphore(4)
        self.search_lock = asyncio.Lock()
        self.last_search = 0.0

    def invalidate(self):
        # Old in-flight reads may finish, but cannot populate the new cache.
        self.covers = OrderedDict()

    async def get(self, uri):
        if not re.fullmatch(r"library://playlist/[0-9]+", uri):
            return Cover()
        cache = self.covers
        async with self.slots:
            existing = cached(cache, uri)
            if existing is not None:
                return existing
            try:
                rows = await self.ma.call("music/playlists/playlist_tracks", {
                    "provider_instance_id_or_domain":"library", "item_id":uri.rsplit("/", 1)[1],
                    "allow_dynamic_tracks":False})
                value = await self.resolve(rows[0]) if rows else Cover()
            except (MAError, aiohttp.ClientError, TimeoutError):
                value = Cover()
            return remember(cache, uri, value, 60, 64)

    async def track_cover(self, uri):
        try:
            provider, item_id = split_uri(uri, "track")
        except ValueError:
            return Cover()
        cache = self.covers
        async with self.slots:
            existing = cached(cache, uri)
            if existing is not None:
                return existing
            try:
                track = await self.full_item({"provider": provider, "item_id": item_id}, "track")
                jpeg = await self.fetch_thumb([track])
                album = track.get("album")
                if not jpeg and album:
                    jpeg = await self.fetch_thumb([album])
                    if not jpeg and album.get("item_id"):
                        jpeg = await self.fetch_thumb([await self.full_item(album, "album")])
            except (MAError, aiohttp.ClientError, TimeoutError):
                jpeg = b""
            return remember(cache, uri, Cover(jpeg=jpeg), 60, 64)

    async def fetch_thumb(self, items):
        seen = set()
        for item in items:
            metadata = item.get("metadata") or {}
            images = [item.get("image"), *(metadata.get("images") or [])]
            for image in images:
                if not image or image.get("type") != "thumb":
                    continue
                key = image.get("proxy_id")
                if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key) or key in seen:
                    continue
                seen.add(key)
                try:
                    async with self.ma.session.get(f"{self.ma.base_url}/imageproxy/{key}",
                            params={"size":"256","fmt":"jpeg"}, allow_redirects=False,
                            timeout=aiohttp.ClientTimeout(total=6)) as response:
                        if response.status == 200 and response.content_type == "image/jpeg":
                            data = bytearray()
                            async for chunk in response.content.iter_chunked(65536):
                                data.extend(chunk)
                                if len(data) > 512 * 1024:
                                    break
                            if len(data) <= 512 * 1024 and data.startswith(b"\xff\xd8\xff"):
                                return bytes(data)
                except (aiohttp.ClientError, TimeoutError):
                    continue
        return b""

    async def full_item(self, item, kind):
        if item.get("provider") and item.get("item_id"):
            try:
                return await self.ma.call(f"music/{kind}s/get", {"item_id":item["item_id"],
                    "provider_instance_id_or_domain":item["provider"], "allow_update_metadata":False}) or item
            except MAError:
                pass
        return item

    async def resolve(self, first):
        kind = first.get("media_type", "track")
        if kind not in {"track","audiobook"}:
            return Cover()
        item = await self.full_item(first, kind)
        album = item.get("album") or first.get("album") or {}
        if album and not (album.get("metadata") or {}).get("images"):
            album = await self.full_item(album, "album")
        if photo := await self.fetch_thumb([album, item, first]):
            return Cover(jpeg=photo)
        title = album.get("name") or (item.get("name") if kind == "audiobook" else "")
        book_id = ""
        for record in (item, album):
            for key, value in record.get("external_ids") or []:
                if ("isbn" in key.lower() or key.lower() == "barcode") and (book_id := isbn(value)):
                    break
            if book_id:
                break
        source = self.library.tag_source(first) or self.library.tag_source(item)
        if source:
            # Prefer the current shared file's tags over MA's playlist snapshot.
            try:
                info = await asyncio.to_thread(self.library.file_tags, source)
                title = info["album"]
                path = self.library.uploaded_path(source)
                if not book_id:
                    book_id = (await asyncio.to_thread(file_book_tags, path)).get("isbn", "")
            except ValueError:
                pass
        if book_id:
            return Cover(book_url=f"https://covers.openlibrary.org/b/isbn/{book_id}-M.jpg?default=false")
        genres = {norm(g) for record in (item,album) for g in (record.get("metadata") or {}).get("genres") or []}
        mappings = item.get("provider_mappings") or []
        book = (kind == "audiobook" or album.get("album_type") == "audiobook" or any(str(pm.get("item_id","")).lower().endswith(".m4b") for pm in mappings)
                or re.search(r"\b(audio ?books?|narration|spoken word|stories|story|chapters?|tales)\b|有声书|有聲書|故事|朗读|朗讀",
                             " ".join(genres) if genres else title or "", flags=re.I))
        if not book or not title or len(title) > 200:
            return Cover()
        authors = item.get("authors") or album.get("artists") or item.get("artists") or []
        author = next((name for a in authors if (name := (a if isinstance(a,str) else a.get("name","")))
                       and norm(name) not in {"english listening","various artists","unknown artist","unknown"}), "")
        return await self.book_search(title, author)

    async def book_search(self, title, author):
        key = (norm(title), norm(author))
        async with self.search_lock:
            hit = cached(self.books, key)
            if hit is not None:
                return hit
            await asyncio.sleep(max(0, self.last_search + 1 - time.monotonic()))
            self.last_search = time.monotonic()
            params = {"title":title, "limit":"8", "fields":"title,author_name,cover_i"}
            if author:
                params["author"] = author
            try:
                async with self.ma.session.get("https://openlibrary.org/search.json", params=params,
                        headers={"User-Agent":"EnglishListening/2.1 (playlist artwork)"}, allow_redirects=False,
                        timeout=aiohttp.ClientTimeout(total=5)) as response:
                    response.raise_for_status()
                    payload = await response.json()
                matches = [doc for doc in payload.get("docs", []) if norm(doc.get("title","")) == key[0]
                           and (not author or key[1] in [norm(n) for n in doc.get("author_name",[])])]
                cover_id = matches[0].get("cover_i") if len(matches) == 1 else None
                url = (f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg?default=false"
                       if type(cover_id) is int and cover_id > 0 else "")
                return remember(self.books, key, Cover(book_url=url), 86400, 512)
            except (aiohttp.ClientError, ValueError, TimeoutError):
                return remember(self.books, key, Cover(), 60, 512)
