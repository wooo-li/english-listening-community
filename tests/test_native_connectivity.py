"""Separate scheduler health from authenticated MA probes."""
from pathlib import Path
import tempfile
import unittest

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from cuckoocue.native import deployment_for
from listening.app import create_app
from listening.config import Config


class Connectivity(unittest.IsolatedAsyncioTestCase):
    async def test_authenticated_probe_survives_denial_outage_empty_library_and_recovery(self):
        status = 403
        outputs = []

        async def api(request):
            self.assertEqual(request.headers["Authorization"], "Bearer test-only")
            command = (await request.json())["command"]
            self.assertIn(command, {"music/playlists/library_items", "players/all"})
            return web.json_response(outputs if command == "players/all" else [], status=status)

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "audio").mkdir()
        ma = web.Application()
        ma.router.add_post("/api", api)
        async with TestServer(ma) as server:
            config = Config(str(server.make_url("/")), "test-only", "", "http://localhost:19098",
                            "", "builtin", root / "audio", root, auth_mode="local")
            config._deployment = deployment_for(root / "config.json")
            app = await create_app(config, background=False)
            async with TestClient(TestServer(app), cookie_jar=aiohttp.CookieJar(unsafe=True)) as client:
                path = "/api/native/connectivity"
                self.assertEqual((await client.get(path)).status, 401)
                response = await client.post("/auth/setup", headers={
                    "Origin": config.public_url, "X-Requested-With": "EnglishListening"},
                    json={"username": "family", "password": "temporary-only"})
                self.assertEqual(response.status, 201)
                for status, state in [(403, "access_denied"), (503, "unavailable"), (200, "connected")]:
                    self.assertEqual((await client.get("/health")).status, 200)
                    result = await (await client.get(path)).json()
                    self.assertEqual(result["ma"], state)
                    self.assertNotIn("test-only", str(result))
                self.assertFalse(result["has_playlists"])
                self.assertEqual(result["online_outputs"], 0)
                outputs.extend([{"player_id": "a", "available": True},
                                {"player_id": "b", "available": True, "enabled": False}])
                self.assertEqual((await (await client.get(path)).json())["online_outputs"], 1)
