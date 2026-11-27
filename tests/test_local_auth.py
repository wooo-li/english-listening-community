import asyncio
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening import setup_handoff
from listening import password_reset
from listening.auth import AUTH_REQUEST, CSRF_HEADER
from listening.local_auth import (ACCOUNT_KEY, BOOTSTRAP_HEADER, COOKIE_NAME, IDLE_TTL,
                                  LocalAuth, SESSION_PREFIX, SESSION_TTL, _derive)
from listening.store import Store


class LocalAuthTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "state.sqlite3")
        self.clock = 1000.0
        self.code = "fixture-private-bootstrap-code-0123456789"
        self.credentials = {"username": "Family", "password": "a household passphrase"}
        self.writes = 0
        self.auth = LocalAuth(self.store, "http://app.test:8098", bootstrap_secret=self.code,
                              now=lambda: self.clock)
        self.client = await self.make_client(self.auth)

    def test_mac_family_origin_requires_explicit_ip_host_and_port(self):
        from aiohttp.test_utils import make_mocked_request
        auth = LocalAuth(self.store, "http://127.0.0.1:58270", family_address="10.0.0.8")
        origin = "http://10.0.0.8:58270"
        def req(host="10.0.0.8:58270", source=origin, path="/auth/login"):
            return make_mocked_request("POST", path, headers={"Host": host, "Origin": source})
        self.assertTrue(auth.accepts_origin(req()))
        self.assertFalse(self.auth.accepts_origin(req()))
        self.assertFalse(auth.accepts_origin(req(host="another.test:58270")))
        self.assertFalse(auth.accepts_origin(req(source="http://10.0.0.8:58271")))
        self.assertFalse(auth.accepts_origin(req(path="/auth/setup")))
        self.assertFalse(auth.accepts_origin(req(source="null")))

    async def asyncTearDown(self):
        await self.client.close()
        self.store.close()
        self.temp.cleanup()

    async def make_client(self, auth):
        app = web.Application(middlewares=[auth.middleware])
        auth.setup_routes(app)
        app.router.add_get("/", lambda request: web.Response(text="Public login shell"))
        app.router.add_get("/health", lambda request: web.json_response({"status": "ok"}))
        app.router.add_get("/static/control.js", lambda request: web.Response(text="public JS"))
        app.router.add_get("/api/private", self.private)
        app.router.add_post("/api/write", self.write)
        app.router.add_get("/library", lambda request: web.Response(text="Private Library"))
        client = TestClient(TestServer(app), cookie_jar=aiohttp.CookieJar(unsafe=True))
        try:
            await client.start_server()
        except Exception:
            await client.close()
            raise
        return client

    async def private(self, request):
        return web.json_response(request[AUTH_REQUEST])

    async def write(self, request):
        self.writes += 1
        return web.json_response({"saved": True})

    def csrf(self, **changes):
        return {"Origin": self.auth.origin, "X-Requested-With": CSRF_HEADER, **changes}

    async def setup(self):
        response = await self.client.post("/auth/setup", json=self.credentials,
            headers=self.csrf(**{BOOTSTRAP_HEADER: self.code}))
        self.assertEqual(response.status, 201, await response.text())
        return response

    async def login(self, credentials=None):
        return await self.client.post("/auth/login", json=credentials or self.credentials,
                                      headers=self.csrf())

    async def reset_request(self, code, password="new-pass", *, headers=None):
        return await self.client.post("/auth/reset-password", json={"code": code, "password": password},
                                      headers=self.csrf() if headers is None else headers)

    async def test_admin_reset_replaces_earlier_code_and_revokes_sessions(self):
        await self.setup()
        await self.login()
        sessions = set(self.store.items(SESSION_PREFIX))
        revoked = []
        self.auth.on_session_revoked = revoked.append
        self.store.set("plan:plan_3", {"test": "preserve"})
        admin = Store(self.store.path)
        try:
            old, new = [password_reset.issue_code(admin, lambda: self.clock) for _ in range(2)]
        finally:
            admin.close()
        self.assertNotIn(new.replace("-", ""), json.dumps(self.store.get(password_reset.RESET_KEY)))
        self.assertEqual((await self.reset_request(old)).status, 403)
        self.assertEqual((await self.client.get("/api/private")).status, 200)
        self.assertEqual((await self.reset_request(new, "1234567")).status, 400)
        self.assertEqual((await self.reset_request(new.lower())).status, 200)
        self.assertEqual(set(revoked), sessions)
        self.assertEqual(self.store.items(SESSION_PREFIX), {})
        self.assertEqual(self.store.get("plan:plan_3"), {"test":"preserve"})
        self.assertEqual((await self.client.get("/api/private")).status, 401)
        self.assertEqual((await self.reset_request(new)).status, 403)
        self.assertEqual((await self.login()).status, 401)
        self.assertEqual((await self.login({**self.credentials, "password":"new-pass"})).status, 200)

    async def test_reset_expiry_origin_and_concurrent_redemption(self):
        with self.assertRaises(ValueError):
            password_reset.issue_code(self.store)
        await self.setup()
        code = password_reset.issue_code(self.store, lambda: self.clock)
        self.assertEqual((await self.reset_request(code, headers={})).status, 403)
        self.clock += 900
        self.assertEqual((await self.reset_request(code)).status, 403)
        code = password_reset.issue_code(self.store, lambda: self.clock)
        self.clock += 899
        responses = await asyncio.gather(self.reset_request(code), self.reset_request(code))
        self.assertEqual(sorted(r.status for r in responses), [200,403])

    async def test_code_replaced_during_password_hash_cannot_commit(self):
        await self.setup()
        code = password_reset.issue_code(self.store, lambda: self.clock)
        original = self.auth._password_record
        async def rotate_while_hashing(password):
            password_reset.issue_code(self.store, lambda: self.clock)
            return await original(password)
        with patch.object(self.auth, "_password_record", rotate_while_hashing):
            self.assertEqual((await self.reset_request(code)).status, 403)
        self.assertEqual((await self.login()).status, 200)

    async def test_reset_attempts_are_rate_limited(self):
        await self.setup()
        for _ in range(5):
            self.assertEqual((await self.reset_request("invalid")).status, 403)
        limited = await self.reset_request("invalid")
        self.assertEqual(limited.status, 429)
        self.assertIn("Retry-After", limited.headers)

    async def test_public_shell_does_not_expose_private_routes_or_anonymous_owner(self):
        status = await self.client.get("/auth/status")
        self.assertEqual(await status.json(), {"configured": False, "authenticated": False,
                                               "setup_available": True})
        for path in ("/", "/static/control.js", "/health"):
            self.assertEqual((await self.client.get(path)).status, 200)
        response = await self.client.get("/api/private")
        self.assertEqual(response.status, 401)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual((await self.client.get("/library", allow_redirects=False)).status, 302)
        self.assertEqual((await self.client.post("/static/control.js", allow_redirects=False)).status, 302)
        self.assertEqual((await self.client.get("/staticity/private", allow_redirects=False)).status, 302)

    async def test_setup_requires_private_code_same_origin_and_csrf_header(self):
        for headers in (self.csrf(), self.csrf(**{BOOTSTRAP_HEADER: "wrong-code"}),
                        {BOOTSTRAP_HEADER: self.code, "X-Requested-With": CSRF_HEADER},
                        self.csrf(Origin="http://other.test", **{BOOTSTRAP_HEADER: self.code})):
            response = await self.client.post("/auth/setup", json=self.credentials, headers=headers)
            self.assertEqual(response.status, 403, await response.text())
            self.assertIsNone(self.store.get(ACCOUNT_KEY))
        await self.setup()

    async def test_installer_grant_is_scoped_expiring_and_first_claim_only(self):
        origin = self.auth.origin
        grant = setup_handoff.issue(self.code, origin, self.clock)
        for invalid in (setup_handoff.issue(self.code, "http://elsewhere.test", self.clock),
                        setup_handoff.issue(self.code, origin, self.clock - setup_handoff.TTL),
                        grant + "x"):
            response = await self.client.post("/auth/setup", json=self.credentials,
                headers=self.csrf(**{BOOTSTRAP_HEADER: invalid}))
            self.assertEqual(response.status, 403)
        for status in (201, 409):
            response = await self.client.post("/auth/setup", json=self.credentials,
                headers=self.csrf(**{BOOTSTRAP_HEADER: grant}))
            self.assertEqual(response.status, status)

    async def test_setup_without_server_code_is_disabled(self):
        auth = LocalAuth(self.store, self.auth.origin)
        client = await self.make_client(auth)
        try:
            status = await client.get("/auth/status")
            self.assertFalse((await status.json())["setup_available"])
            response = await client.post("/auth/setup", json=self.credentials, headers=self.csrf())
            self.assertEqual(response.status, 503)
            self.assertIsNone(self.store.get(ACCOUNT_KEY))
        finally:
            await client.close()

    async def test_setup_hashes_password_and_cookie_and_consumes_first_claim(self):
        response = await self.setup()
        cookie = response.cookies[COOKIE_NAME]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(cookie["path"], "/")
        self.assertEqual(await response.json(), {"authenticated": True, "username": "Family"})
        serialized = json.dumps(self.store.items())
        self.assertNotIn(self.credentials["password"], serialized)
        self.assertNotIn(cookie.value, serialized)
        self.assertNotIn(self.code, serialized)
        self.assertEqual(self.store.get(ACCOUNT_KEY)["password"]["algorithm"], "scrypt")
        self.assertEqual(len(self.store.items(SESSION_PREFIX)), 1)
        rejected = await self.client.post("/auth/setup", json={"username": "Other", "password": "another passphrase"},
            headers=self.csrf(**{BOOTSTRAP_HEADER: self.code}))
        self.assertEqual(rejected.status, 409)
        self.assertEqual(self.store.get(ACCOUNT_KEY)["username"], "Family")

    async def test_concurrent_owner_claims_create_exactly_one_account(self):
        async def claim(name):
            response = await self.client.post("/auth/setup", json={"username": name, "password": "another household passphrase"},
                headers=self.csrf(**{BOOTSTRAP_HEADER: self.code}))
            return response.status
        results = await asyncio.gather(claim("First"), claim("Second"))
        self.assertEqual(sorted(results), [201, 409])
        self.assertIn(self.store.get(ACCOUNT_KEY)["username"], {"First", "Second"})
        self.assertEqual(len(self.store.items(SESSION_PREFIX)), 1)

    async def test_cookie_authentication_is_csrf_protected_and_has_no_bearer_fallback(self):
        await self.setup()
        identity = await self.client.get("/api/private")
        self.assertEqual((await identity.json())["method"], "cookie")
        for headers in ({}, {"Origin": self.auth.origin}, self.csrf(Origin="http://other.test")):
            self.assertEqual((await self.client.post("/api/write", json={}, headers=headers)).status, 403)
        self.assertEqual(self.writes, 0)
        self.assertEqual((await self.client.post("/api/write", json={}, headers=self.csrf())).status, 200)
        self.assertEqual(self.writes, 1)
        self.assertEqual((await self.client.get("/api/private", headers={"Authorization": "Bearer unused"})).status, 401)

    async def test_login_failure_is_generic_and_login_works_without_ha(self):
        await self.setup()
        await self.client.post("/auth/logout", headers=self.csrf())
        responses = []
        for data in ({"username": "Unknown", "password": self.credentials["password"]},
                     {"username": "Family", "password": "incorrect passphrase"}):
            response = await self.login(data)
            self.assertEqual(response.status, 401)
            responses.append(await response.json())
        self.assertEqual(responses[0], responses[1])
        response = await self.login({**self.credentials, "username": "family"})
        self.assertEqual(response.status, 200)
        status = await self.client.get("/auth/status")
        self.assertEqual((await status.json())["username"], "Family")

    async def test_logout_revokes_cookie_and_replay_fails(self):
        response = await self.setup()
        raw = response.cookies[COOKIE_NAME].value
        response = await self.client.post("/auth/logout", headers=self.csrf())
        self.assertEqual(response.status, 200)
        self.assertEqual(self.store.items(SESSION_PREFIX), {})
        replay = await self.client.get("/api/private", headers={"Cookie": COOKIE_NAME + "=" + raw})
        self.assertEqual(replay.status, 401)
        status = await self.client.get("/auth/status")
        self.assertNotIn("username", await status.json())
        self.assertEqual((await self.client.post("/auth/logout", headers=self.csrf())).status, 200)

    async def test_idle_and_absolute_session_expiry(self):
        await self.setup()
        self.clock += IDLE_TTL
        self.assertEqual((await self.client.get("/api/private")).status, 401)
        self.assertEqual(self.store.items(SESSION_PREFIX), {})
        response = await self.login()
        self.assertEqual(response.status, 200)
        # Frequent use must not extend a session beyond its absolute lifetime.
        for _ in range(6):
            self.clock += 6 * 86400
            response = await self.client.get("/api/private")
        self.assertEqual(response.status, 401)

    async def test_account_and_session_survive_application_restart(self):
        response = await self.setup()
        sid = response.cookies[COOKIE_NAME].value
        auth = LocalAuth(self.store, self.auth.origin, bootstrap_secret=self.code, now=lambda: self.clock)
        client = await self.make_client(auth)
        try:
            response = await client.get("/api/private", headers={"Cookie": COOKIE_NAME + "=" + sid})
            self.assertEqual(response.status, 200)
            response = await client.post("/auth/setup", json=self.credentials,
                headers=self.csrf(**{BOOTSTRAP_HEADER: self.code}))
            self.assertEqual(response.status, 409)
        finally:
            await client.close()

    async def test_login_rate_limit_is_bounded_and_recovers(self):
        await self.setup()
        for _ in range(5):
            response = await self.login({**self.credentials, "password": "incorrect passphrase"})
            self.assertEqual(response.status, 401)
        response = await self.login()
        self.assertEqual(response.status, 429)
        self.assertGreater(int(response.headers["Retry-After"]), 0)
        self.clock += 61
        self.assertEqual((await self.login()).status, 200)

    async def test_invalid_or_oversized_credentials_do_not_start_password_work(self):
        with patch("listening.local_auth._derive", side_effect=AssertionError("KDF should not start")):
            for payload in ({"username": "Family", "password": "short"},
                            {"username": "\u0000Family", "password": self.credentials["password"]},
                            {"username": "\ud800", "password": self.credentials["password"]},
                            {"username": "Family", "password": "x" * 5000}):
                response = await self.client.post("/auth/setup", json=payload,
                    headers=self.csrf(**{BOOTSTRAP_HEADER: self.code}))
                self.assertIn(response.status, {400, 413})
        self.assertIsNone(self.store.get(ACCOUNT_KEY))

    async def test_password_work_does_not_block_health_requests(self):
        entered, release = threading.Event(), threading.Event()
        def controlled(password, salt):
            entered.set()
            release.wait(2)
            return _derive(password, salt)
        with patch("listening.local_auth._derive", side_effect=controlled):
            setup_task = asyncio.create_task(self.setup())
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 1))
                health = await asyncio.wait_for(self.client.get("/health"), timeout=.5)
                self.assertEqual(health.status, 200)
            finally:
                release.set()
                await setup_task

    async def test_cancelling_password_request_does_not_release_worker_capacity_early(self):
        entered, release = threading.Event(), threading.Event()
        count = 0
        lock = threading.Lock()
        def controlled(password, salt):
            nonlocal count
            with lock:
                count += 1
                if count == 2:
                    entered.set()
            release.wait(2)
            return b"x" * 32
        with patch("listening.local_auth._derive", side_effect=controlled):
            tasks = [asyncio.create_task(self.auth._password("a passphrase", b"x" * 16)) for _ in range(2)]
            self.assertTrue(await asyncio.to_thread(entered.wait, 1))
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            third = asyncio.create_task(self.auth._password("a passphrase", b"x" * 16))
            try:
                await asyncio.sleep(.05)
                self.assertEqual(count, 2)
            finally:
                release.set()
                await third

    async def test_https_configuration_marks_cookie_secure(self):
        auth = LocalAuth(self.store, "https://app.test", bootstrap_secret=self.code, now=lambda: self.clock)
        client = await self.make_client(auth)
        try:
            response = await client.post("/auth/setup", json=self.credentials, headers={
                "Origin": auth.origin, "X-Requested-With": CSRF_HEADER, BOOTSTRAP_HEADER: self.code})
            self.assertEqual(response.status, 201)
            self.assertTrue(response.cookies[COOKIE_NAME]["secure"])
        finally:
            await client.close()
