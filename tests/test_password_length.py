"""Inclusive password-length boundary and existing-account compatibility."""
import asyncio
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening.auth import AUTH_REQUEST, CSRF_HEADER
from listening.local_auth import ACCOUNT_KEY, BOOTSTRAP_HEADER, LocalAuth, _derive
from listening.store import Store


class PasswordLengthTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "auth.sqlite")
        self.code = "fixture-private-bootstrap-code-0123456789"
        self.auth = LocalAuth(self.store, "http://password.test:8098", bootstrap_secret=self.code)
        self.ma_call = AsyncMock(side_effect=AssertionError("Password handling must not contact Music Assistant"))
        self.ma_patch = patch("listening.ma.MusicAssistant.call", new=self.ma_call)
        self.ma_patch.start()
        self.addCleanup(self.ma_patch.stop)
        app = web.Application(middlewares=[self.auth.middleware])
        self.auth.setup_routes(app)

        async def private(request):
            return web.json_response({"username": request[AUTH_REQUEST]["username"]})

        app.router.add_get("/api/private", private)
        self.client = TestClient(TestServer(app), cookie_jar=aiohttp.CookieJar(unsafe=True))
        try:
            await self.client.start_server()
        except Exception:
            await self.client.close()
            self.store.close()
            self.temp.cleanup()
            raise
        self.headers = {"Origin": self.auth.origin, "X-Requested-With": CSRF_HEADER}

    async def asyncTearDown(self):
        try:
            await self.client.close()
        finally:
            self.store.close()
            self.temp.cleanup()
        self.ma_call.assert_not_awaited()

    async def test_seven_characters_are_rejected_before_password_work_for_setup_and_login(self):
        credentials = {"username": "Family", "password": "seven77"}
        self.assertEqual(len(credentials["password"]), 7)
        with patch("listening.local_auth._derive", side_effect=AssertionError("Rejected passwords must not start KDF")):
            for path in ("/auth/setup", "/auth/login"):
                with self.subTest(path=path):
                    response = await self.client.post(path, json=credentials,
                        headers={**self.headers, BOOTSTRAP_HEADER: self.code})
                    self.assertEqual(response.status, 400, await response.text())
        self.assertIsNone(self.store.get(ACCOUNT_KEY))

    async def test_exactly_eight_characters_create_account_and_authenticate_after_signout(self):
        credentials = {"username": "Family", "password": "eight888"}
        self.assertEqual(len(credentials["password"]), 8)
        response = await self.client.post("/auth/setup", json=credentials,
            headers={**self.headers, BOOTSTRAP_HEADER: self.code})
        self.assertEqual(response.status, 201, await response.text())
        self.assertEqual((await self.client.get("/api/private")).status, 200)
        response = await self.client.post("/auth/logout", headers=self.headers)
        self.assertEqual(response.status, 200)
        self.assertEqual((await self.client.get("/api/private")).status, 401)
        response = await self.client.post("/auth/login", json=credentials, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        response = await self.client.get("/api/private")
        self.assertEqual(response.status, 200)
        self.assertEqual(await response.json(), {"username": "Family"})

    async def test_existing_twelve_character_and_longer_scrypt_accounts_still_authenticate(self):
        # Seed the unchanged account format directly: compatibility must not
        # depend on creating/replacing an account with the new minimum.
        for index, password in enumerate(("twelve-chars", "legacy household passphrase")):
            with self.subTest(length=len(password)):
                self.assertGreaterEqual(len(password), 12)
                salt = secrets.token_bytes(16)
                digest = await asyncio.to_thread(_derive, password, salt)
                account = {"id": f"existing-account-{index}", "username": "Existing family",
                    "password": {"algorithm": "scrypt", "n": 32768, "r": 8, "p": 1,
                                 "salt": salt.hex(), "digest": digest.hex()}}
                self.store.set(ACCOUNT_KEY, account)
                response = await self.client.post("/auth/login", headers=self.headers,
                    json={"username": "Existing family", "password": password})
                self.assertEqual(response.status, 200, await response.text())
                response = await self.client.get("/api/private")
                self.assertEqual(response.status, 200)
                self.assertEqual(await response.json(), {"username": "Existing family"})
                self.assertEqual(self.store.get(ACCOUNT_KEY), account)
                self.assertEqual((await self.client.post("/auth/logout", headers=self.headers)).status, 200)


if __name__ == "__main__":
    unittest.main()
