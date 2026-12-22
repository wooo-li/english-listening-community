import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening import releases


class ReleaseTests(unittest.IsolatedAsyncioTestCase):
    def test_container_before_and_after_first_stable_release(self):
        from test_release_channels import release

        stable = release("5.0.0")
        history = [release("3.0.13"), dict(stable, prerelease=True), dict(stable, draft=True)]
        self.assertEqual(releases.container_release(history, "5.0.0"), ("prerelease", None))
        self.assertEqual(releases.container_release(history, "3.0.13"), ("available", "3.0.13"))
        self.assertEqual(releases.container_release(history, "5.0.0", more_pages=True), ("unpublished", None))
        for incomplete in [dict(stable, assets=[]), stable, {}, None]:
            with self.subTest(incomplete=incomplete):
                self.assertEqual(releases.container_release([incomplete, *history], "5.0.0"), ("unpublished", None))
        asset = stable["assets"][0]
        for field in ("name", "browser_download_url"):
            asset[field] = asset[field].replace("Cue-Compose-", "Cue-Server-Compose-")
        asset["digest"] = "sha256:" + "a" * 64
        self.assertEqual(releases.container_release([stable, *history], "5.0.0"), ("available", "5.0.0"))

    def test_numeric_and_preview_versions(self):
        for installed, latest, status in [
            ("3.0.13", "5.0.0", "migration"), ("3.0.13", "3.0.14", "new"),
            ("3.0.9", "3.0.10", "new"), ("3.0.10", "3.0.9", "ahead"),
            ("3.0.5", "3.0.5", "current"), ("3.0.5.dev0", "3.0.5", "new"),
            ("3.1.0rc1", "3.0.5", "ahead"), ("custom", "3.0.5", "unknown"),
        ]:
            with self.subTest(installed=installed, latest=latest):
                self.assertEqual(releases.compare_release(installed, latest), status)

    async def test_unavailable_retry_and_cache_for_multiple_clients(self):
        from aiohttp import ClientSession

        replies = [
            {"tag_name": "v5.0.0", "draft": False, "prerelease": False},
            {"tag_name": "v3.0.6", "draft": False, "prerelease": True},
            {"tag_name": "v3.0.9", "draft": False, "prerelease": False},
            {"tag_name": "v3.0.10", "draft": False, "prerelease": False},
            {"tag_name": "v5.0.0", "draft": False, "prerelease": False},
        ]

        from test_release_channels import release
        replies[2:] = [release("3.0.9"), release("3.0.10"), release("5.0.0"), release("5.0.0")]

        async def upstream(request):
            return web.json_response(replies.pop(0))

        github = web.Application()
        github.router.add_get("/latest", upstream)
        async with TestServer(github) as server, ClientSession() as session:
            app = web.Application()
            app["session"] = session
            check = releases.release_handler()
            app.router.add_get("/check", check)
            app.router.add_post("/check", check)
            with patch.object(releases, "LATEST_RELEASE", str(server.make_url("/latest"))), patch.object(releases, "__version__", "3.0.9"):
                async with TestClient(TestServer(app)) as client:
                    for method, expected, latest in [
                        ("GET", "migration", None), ("GET", "unpublished", None), ("GET", "current", "3.0.9"),
                        ("GET", "current", "3.0.9"), ("POST", "new", "3.0.10"),
                        ("GET", "new", "3.0.10"),
                        ("POST", "migration", None), ("GET", "migration", None),
                    ]:
                        response = await client.request(method, "/check")
                        data = await response.json()
                        self.assertEqual(data["status"], expected)
                        self.assertEqual(data["latest"], latest)
            self.assertEqual(replies, [])
