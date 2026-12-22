"""Import safety and recovery tests; all MA operations are local fakes."""

import asyncio
import io
import json
import math
import stat
import struct
import tempfile
import time
import unittest
import uuid
import wave
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

from aiohttp import FormData, web
from aiohttp.test_utils import TestClient, TestServer

from listening.imports import Importer, ImportProblem, _extract_sources, natural_key, safe_relative_name, setup_import_routes
from listening.store import Store


def wave_bytes():
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(8000)
        stream.writeframes(b"".join(struct.pack("<h", int(10000 * math.sin(index / 10))) for index in range(2000)))
    return output.getvalue()


class FakeMA:
    def __init__(self, audio_root):
        self.root = audio_root
        self.playlists = {}
        self.commands = []
        self.fail_sync_once = False

    async def call(self, command, args=None):
        self.commands.append(command)
        args = args or {}
        if command == "music/tracks/get":
            path = self.root / args["item_id"]
            if not path.is_file():
                raise FileNotFoundError
            return {"uri": "filesystem_local--test://track/" + args["item_id"], "available": True}
        if command == "music/sync":
            for path in self.root.glob("*.m3u8"):
                if path.name not in self.playlists:
                    number = len(self.playlists) + 1
                    self.playlists[path.name] = {"uri": "library://playlist/" + str(number), "item_id": str(number), "name": path.stem, "provider": "library"}
            if self.fail_sync_once:
                self.fail_sync_once = False
                raise TimeoutError("response lost after MA indexed the source")
            return []
        if command == "music/playlists/get":
            return self.playlists[args["item_id"]]
        raise AssertionError("Unexpected MA mutation: " + command)

    async def playlist_tracks(self, uri):
        name = next(key for key, item in self.playlists.items() if item["uri"] == uri)
        lines = (self.root / name).read_text(encoding="utf-8-sig").splitlines()
        result = []
        for line in lines:
            if not line or line.startswith("#"):
                continue
            # Match the installed MA parser: parse_m3u replaces %20, then the
            # filesystem provider tries the path as-is and URL-decoded once.
            parsed = line.strip().replace("%20", " ")
            for candidate in (parsed, unquote(parsed)):
                if (self.root / candidate).is_file():
                    result.append({"name": Path(candidate).stem, "duration": 0.25})
                    break
        return result

    async def catalog(self):
        return list(self.playlists.values())


class PathTests(unittest.TestCase):
    def test_rejects_cross_platform_traversal(self):
        for filename in ("../escape.mp3", "/escape.mp3", "C:/escape.mp3", "a\\b.mp3", "a/../../escape.mp3", "a\x00b.mp3"):
            with self.subTest(filename=filename), self.assertRaises(ImportProblem):
                safe_relative_name(filename)

    def test_natural_order(self):
        names = ["lesson10.wav", "lesson2.wav", "lesson1.wav"]
        self.assertEqual(sorted(names, key=natural_key), ["lesson1.wav", "lesson2.wav", "lesson10.wav"])

    def test_zip_traversal_and_symlink_are_rejected_before_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for label, member in (("path", "../escape.wav"), ("link", "link.wav")):
                archive = root / (label + ".zip")
                with zipfile.ZipFile(archive, "w") as output:
                    info = zipfile.ZipInfo(member)
                    if label == "link":
                        info.create_system = 3
                        info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    output.writestr(info, b"not audio")
                with self.subTest(label=label), self.assertRaises(ImportProblem):
                    _extract_sources([{"path": str(archive), "name": archive.name}], root / label)
            self.assertFalse((root / "escape.wav").exists())

    def test_case_collisions_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "resources.zip"
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("A.wav", wave_bytes())
                output.writestr("a.wav", wave_bytes())
            with self.assertRaises(ImportProblem):
                _extract_sources([{"path": str(archive), "name": archive.name}], root / "prepared")

    def test_expanded_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audio = root / "audio.wav"
            audio.write_bytes(wave_bytes())
            with patch("listening.imports.MAX_AUDIO_BYTES", 100), self.assertRaises(ImportProblem):
                _extract_sources([{"path": str(audio), "name": audio.name}], root / "prepared")


class ImportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.audio_root = self.root / "audio"
        self.audio_root.mkdir()
        self.store = Store(self.root / "state.sqlite")
        self.ma = FakeMA(self.audio_root)
        self.importer = Importer(self.audio_root, self.root / "uploads", self.ma, "filesystem_local--test", self.store)

    async def asyncTearDown(self):
        self.store.close()
        self.temporary.cleanup()

    async def prepare(self, names=("lesson10.wav", "lesson2.wav", "lesson1.wav")):
        job_id = uuid.uuid4().hex
        incoming = self.root / "uploads" / job_id / "incoming"
        incoming.mkdir(parents=True)
        uploads = []
        for index, name in enumerate(names):
            path = incoming / (str(index) + ".wav")
            path.write_bytes(wave_bytes())
            uploads.append({"path": str(path), "name": name})
        job = await self.importer.prepare(job_id, uploads, "Story time")
        return job

    async def test_preview_and_reordered_commit_are_idempotent(self):
        job = await self.prepare()
        self.assertEqual([item["filename"] for item in job["tracks"]], ["lesson1.wav", "lesson2.wav", "lesson10.wav"])
        order = [item["id"] for item in reversed(job["tracks"])]
        result, simultaneous = await asyncio.gather(
            self.importer.commit(job["id"], "Story time", order),
            self.importer.commit(job["id"], "Story time", order),
        )
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["playlist"], simultaneous["playlist"])
        again = await self.importer.commit(job["id"], "Story time", order)
        self.assertEqual(result["playlist"], again["playlist"])
        playlists = list(self.audio_root.glob("*.m3u8"))
        self.assertEqual(len(playlists), 1)
        content = playlists[0].read_text()
        self.assertLess(content.index("lesson10.wav"), content.index("lesson2.wav"))
        self.assertLess(content.index("lesson2.wav"), content.index("lesson1.wav"))
        self.assertEqual(len(self.ma.playlists), 1)
        self.assertFalse((self.root / "uploads" / job["id"]).exists())
        self.assertNotIn("create_playlist", " ".join(self.ma.commands))

    async def test_sync_response_loss_recovers_same_files_and_playlist(self):
        job = await self.prepare(("one.wav",))
        order = [job["tracks"][0]["id"]]
        self.ma.fail_sync_once = True
        with self.assertRaises(ImportProblem):
            await self.importer.commit(job["id"], "Story time", order)
        self.assertEqual(len(list(self.audio_root.glob("*.m3u8"))), 1)
        restarted = Importer(self.audio_root, self.root / "uploads", self.ma, "filesystem_local--test", self.store)
        ready = await restarted.commit(job["id"], "Story time", order)
        self.assertEqual(ready["status"], "ready")
        self.assertEqual(len(list(self.audio_root.glob("*.m3u8"))), 1)
        self.assertEqual(len(self.ma.playlists), 1)

    async def test_m3u_paths_preserve_spaces_chinese_and_literal_percent_names(self):
        names = ("01 - Real space.wav", "02%20Literal.wav", "03-中文.wav", "04%2520Double.wav")
        job = await self.prepare(names)
        order = [item["id"] for item in job["tracks"]]
        result = await self.importer.commit(job["id"], "Unicode collection", order)
        self.assertEqual(result["status"], "ready")
        playlist = self.audio_root / "Unicode collection.m3u8"
        raw = playlist.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        text = raw.decode("utf-8-sig")
        self.assertIn("01%20-%20Real%20space.wav", text)
        self.assertIn("02%2520Literal.wav", text)
        self.assertIn("03-%E4%B8%AD%E6%96%87.wav", text)
        self.assertIn("04%252520Double.wav", text)
        found = await self.ma.playlist_tracks(result["playlist"]["uri"])
        self.assertEqual([track["name"] for track in found], [Path(name).stem for name in names])

    async def test_existing_filename_is_preserved(self):
        existing = self.audio_root / "Story time.m3u8"
        existing.write_text("original content")
        job = await self.prepare(("one.wav",))
        result = await self.importer.commit(job["id"], "Story time", [job["tracks"][0]["id"]])
        self.assertEqual(existing.read_text(), "original content")
        self.assertEqual(result["playlist"]["name"], "Story time (2)")

    async def test_invalid_audio_is_reported_and_not_copied(self):
        job_id = uuid.uuid4().hex
        incoming = self.root / "uploads" / job_id / "incoming"
        incoming.mkdir(parents=True)
        good, bad = incoming / "good.wav", incoming / "bad.wav"
        good.write_bytes(wave_bytes()); bad.write_bytes(b"broken")
        job = await self.importer.prepare(job_id, [{"path":str(good),"name":"good.wav"},{"path":str(bad),"name":"bad.wav"}], "Story time")
        self.assertEqual(len(job["tracks"]), 1)
        self.assertEqual(len(job["errors"]), 1)
        await self.importer.commit(job_id, "Story time", [job["tracks"][0]["id"]])
        self.assertTrue((self.audio_root / "imports" / job_id / "good.wav").exists())
        self.assertFalse((self.audio_root / "imports" / job_id / "bad.wav").exists())

    async def test_bad_order_is_rejected_without_library_changes(self):
        job = await self.prepare()
        repeated = [job["tracks"][0]["id"]] * len(job["tracks"])
        with self.assertRaises(ImportProblem):
            await self.importer.commit(job["id"], "Story time", repeated)
        self.assertEqual(self.ma.commands, [])
        self.assertFalse((self.audio_root / "imports").exists())

    async def test_discard_removes_unpublished_preview_only(self):
        job = await self.prepare(("one.wav",))
        self.assertFalse((self.root / "uploads" / job["id"] / "incoming").exists())
        self.assertTrue((self.root / "uploads" / job["id"] / "prepared").is_dir())
        await self.importer.discard(job["id"])
        self.assertFalse((self.root / "uploads" / job["id"]).exists())
        with self.assertRaises(ImportProblem):
            self.importer.job(job["id"])
        self.assertEqual(self.ma.commands, [])

    async def test_expired_preview_cleanup_preserves_fresh_and_retry_jobs(self):
        old = await self.prepare(("old.wav",))
        stored = self.importer.job(old["id"])
        stored["created_at"] = time.time() - 25 * 3600
        self.store.set("import:" + old["id"], stored)
        fresh = await self.prepare(("fresh.wav",))
        retry = await self.prepare(("retry.wav",))
        self.ma.fail_sync_once = True
        with self.assertRaises(ImportProblem):
            await self.importer.commit(retry["id"], "Retry collection", [retry["tracks"][0]["id"]])
        stored = self.importer.job(retry["id"])
        stored["created_at"] = time.time() - 25 * 3600
        self.store.set("import:" + retry["id"], stored)
        with self.assertRaises(ImportProblem):
            await self.importer.discard(retry["id"])
        self.assertEqual(await self.importer.cleanup_expired(), 1)
        self.assertFalse((self.root / "uploads" / old["id"]).exists())
        self.assertEqual(self.importer.job(fresh["id"])["status"], "preview")
        self.assertEqual(self.importer.job(retry["id"])["status"], "retry")
        self.assertTrue((self.audio_root / "Retry collection.m3u8").is_file())
        self.assertTrue((self.audio_root / "imports" / retry["id"] / "retry.wav").is_file())

    async def test_native_upload_requires_a_live_matching_provider(self):
        from unittest.mock import AsyncMock
        self.importer.native = True
        probe = AsyncMock()
        self.importer.media.item = probe
        probe.return_value = {"provider_mappings": []}
        app = web.Application()
        setup_import_routes(app, self.importer, page_path="/library")
        async with TestClient(TestServer(app)) as client:
            self.assertIn('data-native="true"', await (await client.get("/library")).text())
            response = await client.post("/api/uploads", data=b"no file")
            self.assertEqual(response.status, 409)
            self.assertEqual((await response.json())["library_error"], "shared_folder_required")
            self.assertFalse(list(self.importer.staging_root.iterdir()))
        self.assertFalse(list(self.audio_root.iterdir()))

        async def valid(kind, provider, name):
            self.assertTrue((self.audio_root / name).is_file())
            return {"provider_mappings": [{"provider_instance":provider, "item_id":name}]}

        probe.side_effect = valid
        self.assertTrue(await self.importer.can_upload())
        self.assertFalse(list(self.audio_root.iterdir()))
        probe.side_effect = RuntimeError("disconnected")
        self.assertFalse(await self.importer.can_upload())
        self.assertFalse(list(self.audio_root.iterdir()))
        self.audio_root.rmdir()
        self.assertFalse(await self.importer.can_upload())
        self.assertFalse(self.audio_root.exists())
        self.importer.provider_id = "builtin"
        probe.reset_mock()
        self.assertFalse(await self.importer.can_upload())
        probe.assert_not_called()

    async def test_http_upload_preview_and_unknown_job(self):
        app = web.Application(client_max_size=1024 * 1024)
        setup_import_routes(app, self.importer)
        async with TestClient(TestServer(app)) as client:
            form = FormData()
            form.add_field("title", "Story time")
            form.add_field("files", wave_bytes(), filename="01.wav", content_type="audio/wav")
            response = await client.post("/api/uploads", data=form)
            self.assertEqual(response.status, 201)
            body = await response.json()
            self.assertEqual(body["status"], "preview")
            self.assertEqual(len(body["tracks"]), 1)
            self.assertNotIn("files", body)
            response = await client.delete("/api/imports/" + body["id"])
            self.assertEqual(response.status, 200)
            self.assertFalse((self.root / "uploads" / body["id"]).exists())
            response = await client.get("/api/imports/" + body["id"])
            self.assertEqual(response.status, 404)
            response = await client.get("/api/imports/invalid")
            self.assertEqual(response.status, 404)


if __name__ == "__main__":
    unittest.main()
