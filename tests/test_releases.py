import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening import releases


class ReleaseTests(unittest.IsolatedAsyncioTestCase):
    def test_numeric_and_preview_versions(self):
        for installed, latest, status in [
            ("3.0.9", "3.0.10", "new"), ("3.0.10", "3.0.9", "ahead"),
            ("3.0.5", "3.0.5", "current"), ("3.0.5.dev0", "3.0.5", "new"),
            ("3.1.0rc1", "3.0.5", "ahead"), ("custom", "3.0.5", "unknown"),
        ]:
            with self.subTest(installed=installed, latest=latest):
                self.assertEqual(releases.compare_release(installed, latest), status)

    async def test_unavailable_retry_and_cache_for_multiple_clients(self):
        from aiohttp import ClientSession

        replies = [
            {"tag_name": "v3.0.6", "draft": False, "prerelease": True},
            {"tag_name": "v3.0.10", "draft": False, "prerelease": False},
        ]

        async def upstream(request):
            return web.json_response(replies.pop(0))

        github = web.Application()
        github.router.add_get("/latest", upstream)
        async with TestServer(github) as server, ClientSession() as session:
            app = web.Application()
            app["session"] = session
            app.router.add_get("/check", releases.release_handler())
            with patch.object(releases, "LATEST_RELEASE", str(server.make_url("/latest"))), patch.object(releases, "__version__", "3.0.9"):
                async with TestClient(TestServer(app)) as client:
                    for expected in ["offline", "new", "new"]:
                        response = await client.get("/check")
                        data = await response.json()
                        self.assertEqual(data["status"], expected)
                        self.assertEqual(data["latest"], None if expected == "offline" else "3.0.10")
            self.assertEqual(replies, [])
