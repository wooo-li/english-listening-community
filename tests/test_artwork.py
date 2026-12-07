import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock

from listening.artwork import Cover, PlaylistArtwork, isbn


class ArtworkTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.album = {"name":"The Secret Garden","provider":"library","item_id":"2",
                      "artists":[{"name":"Frances Hodgson Burnett"}]}
        self.track = {"media_type":"track","album":self.album, "metadata":{"genres":["Audiobook"]}}
        ma = SimpleNamespace(call=AsyncMock(return_value=self.album),session=MagicMock())
        self.art = PlaylistArtwork(SimpleNamespace(ma=ma,tag_source=lambda _: None))

    async def test_first_only_and_invalidate_order(self):
        self.art.ma.call.return_value=[{"name":"first"},{"name":"second"}]
        self.art.resolve = AsyncMock(return_value=Cover(jpeg=b"first"))
        uri="library://playlist/14"
        self.assertEqual((await self.art.get(uri)).jpeg, b"first")
        await self.art.get(uri)
        self.art.resolve.assert_awaited_once_with({"name":"first"})
        self.art.invalidate()
        self.art.ma.call.return_value.reverse()
        self.art.resolve.return_value=Cover()
        self.assertEqual(await self.art.get(uri), Cover())
        self.art.resolve.assert_awaited_with({"name":"second"})

    async def test_ma_priority_then_isbn_then_book_title(self):
        self.art.fetch_thumb = AsyncMock(return_value=b"jpeg")
        self.album["external_ids"]=[["isbn","978-0-439-55493-0"]]
        self.art.book_search = AsyncMock(return_value=Cover(book_url="match"))
        self.assertEqual((await self.art.resolve(self.track)).jpeg, b"jpeg")
        self.art.fetch_thumb.return_value=b""
        self.assertIn("/isbn/9780439554930-M.jpg", (await self.art.resolve(self.track)).book_url)
        self.art.book_search.assert_not_awaited()
        self.album["external_ids"]=[]
        self.assertEqual((await self.art.resolve(self.track)).book_url, "match")
        self.art.book_search.assert_awaited_once_with("The Secret Garden","Frances Hodgson Burnett")
        self.track["metadata"]={}
        self.assertEqual(await self.art.resolve(self.track),Cover())
        self.art.book_search.assert_awaited_once()
        self.assertFalse(isbn("9780439554931"))

    async def test_current_track_prefers_its_art_and_caches_by_uri(self):
        self.art.ma.call.return_value = self.track
        self.art.fetch_thumb = AsyncMock(return_value=b"track")
        self.assertEqual((await self.art.track_cover("library://track/3")).jpeg, b"track")
        await self.art.track_cover("library://track/3")
        self.art.fetch_thumb.assert_awaited_once_with([self.track])
        self.art.ma.call.assert_awaited_once_with("music/tracks/get", {
            "provider_instance_id_or_domain": "library", "item_id": "3", "allow_update_metadata": False})

    async def test_track_falls_back_to_its_own_album_then_empty(self):
        self.art.ma.call.side_effect = [self.track, self.album, {}]
        self.art.fetch_thumb = AsyncMock(side_effect=[b"", b"", b"album", b""])
        self.assertEqual((await self.art.track_cover("library://track/3")).jpeg, b"album")
        self.assertEqual(await self.art.track_cover("library://track/4"), Cover())
        self.assertEqual(await self.art.track_cover("library://playlist/3"), Cover())

    async def test_search_matches_exact_title_and_author_and_caches(self):
        doc={"cover_i":12345,"title":"The Secret Garden","author_name":["Frances Hodgson Burnett"]}
        response=self.art.ma.session.get.return_value.__aenter__.return_value
        response.raise_for_status=MagicMock()
        response.json=AsyncMock(return_value={"docs":[doc,dict(doc,author_name=["Other"])]})
        url=await self.art.book_search(doc["title"], doc["author_name"][0])
        self.assertIn("/id/12345-M.jpg",url.book_url)
        self.assertEqual(await self.art.book_search(doc["title"],doc["author_name"][0]),url)
        self.art.ma.session.get.assert_called_once()
        self.art.last_search=0
        self.assertEqual(await self.art.book_search(doc["title"],""),Cover())
        self.art.last_search=0
        self.assertEqual(await self.art.book_search("Garden",""),Cover())

    async def test_invalid_empty_and_timeout_fallback(self):
        self.assertEqual(await self.art.get("library://track/3"),Cover())
        self.art.ma.call.assert_not_awaited()
        self.art.ma.call.return_value=[]
        self.assertEqual(await self.art.get("library://playlist/8"),Cover())
        self.art.ma.call.side_effect=asyncio.TimeoutError
        self.assertEqual(await self.art.get("library://playlist/9"),Cover())
