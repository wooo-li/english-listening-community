import base64
import copy
import hashlib
import time
import unittest
from urllib.parse import parse_qs, urlsplit

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening.auth import COOKIE_NAME, CSRF_HEADER, HAAuth, NONCE_COOKIE, STATE_TTL


class MemoryStore:
    def __init__(self):
        self.data = {}

    def get(self, key, default=None):
        return copy.deepcopy(self.data.get(key, default))

    def set(self, key, value):
        self.data[key] = copy.deepcopy(value)

    def delete(self, key):
        self.data.pop(key, None)

    def items(self, prefix=""):
        return {k: copy.deepcopy(v) for k, v in self.data.items() if k.startswith(prefix)}


class HAAuthTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = MemoryStore()
        self.accepted_tokens = {"integration-token"}
        self.refresh_tokens = set()
        self.issued = 0
        self.token_requests = []
        self.api_requests = 0
        self.api_unavailable = False
        self.revocation_unavailable = False
        self.revocations = []
        self.handler_writes = 0
        self.challenge = ""
        fake_ha = web.Application()
        fake_ha.router.add_get("/api/", self.ha_api)
        fake_ha.router.add_post("/auth/token", self.ha_token)
        fake_ha.router.add_post("/auth/revoke", self.ha_revoke)
        self.ha_server = TestServer(fake_ha)
        await self.ha_server.start_server()
        self.outgoing = aiohttp.ClientSession()
        self.auth = HAAuth(self.store, self.outgoing, str(self.ha_server.make_url("/")), "http://app.test:8097/")
        app = web.Application(middlewares=[self.auth.middleware])
        self.auth.setup_routes(app)
        app.router.add_get("/", self.home)
        app.router.add_get("/health", self.health)
        app.router.add_get("/api/state", self.state)
        app.router.add_post("/api/write", self.write)
        self.client = TestClient(TestServer(app), cookie_jar=aiohttp.CookieJar(unsafe=True))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        await self.outgoing.close()
        await self.ha_server.close()

    async def home(self, request):
        return web.Response(text="Listening content")

    async def health(self, request):
        return web.json_response({"healthy": True})

    async def state(self, request):
        return web.json_response({"authenticated": True})

    async def write(self, request):
        self.handler_writes += 1
        return web.json_response({"saved": True})

    async def ha_api(self, request):
        self.api_requests += 1
        if self.api_unavailable:
            return web.Response(status=503)
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        return web.json_response({"message": "API running"}, status=200 if token in self.accepted_tokens else 401)

    async def ha_token(self, request):
        form = dict(await request.post())
        self.token_requests.append(form)
        if form.get("client_id") != self.auth.client_id:
            return web.json_response({"error": "invalid_client"}, status=400)
        if form.get("grant_type") == "authorization_code":
            verifier = form.get("code_verifier", "")
            computed = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            if form.get("code") != "good-code" or computed != self.challenge:
                return web.json_response({"error": "invalid_grant"}, status=400)
            refresh = "refresh-1"
            self.refresh_tokens.add(refresh)
        elif form.get("grant_type") == "refresh_token":
            refresh = form.get("refresh_token")
            if refresh not in self.refresh_tokens:
                return web.json_response({"error": "invalid_grant"}, status=400)
        else:
            return web.json_response({"error": "invalid_request"}, status=400)
        self.issued += 1
        token = f"access-{self.issued}"
        self.accepted_tokens.add(token)
        result = {"access_token": token, "expires_in": 1800, "token_type": "Bearer"}
        if form["grant_type"] == "authorization_code":
            result["refresh_token"] = refresh
        return web.json_response(result)

    async def ha_revoke(self, request):
        if self.revocation_unavailable:
            return web.Response(status=503)
        form = dict(await request.post())
        refresh = form.get("token")
        self.revocations.append(refresh)
        self.refresh_tokens.discard(refresh)
        self.accepted_tokens = {token for token in self.accepted_tokens if not token.startswith("access-")}
        return web.Response()

    async def begin_login(self):
        response = await self.client.get("/auth/login", allow_redirects=False)
        self.assertEqual(response.status, 302)
        query = parse_qs(urlsplit(response.headers["Location"]).query)
        self.challenge = query["code_challenge"][0]
        return response, query

    async def login(self):
        _, query = await self.begin_login()
        response = await self.client.get("/auth/callback", params={"code": "good-code", "state": query["state"][0]},
                                         allow_redirects=False)
        self.assertEqual(response.status, 302, await response.text())
        return response

    def csrf(self, origin=None):
        return {"Origin": origin or self.auth.origin, "X-Requested-With": CSRF_HEADER}

    async def test_unauthenticated_browser_redirects_api_401_and_health_public(self):
        home = await self.client.get("/", allow_redirects=False)
        self.assertEqual(home.status, 302)
        self.assertEqual(home.headers["Location"], "/auth/login")
        api = await self.client.get("/api/state")
        self.assertEqual(api.status, 401)
        self.assertEqual((await api.json())["login_url"], "/auth/login")
        health = await self.client.get("/health")
        self.assertEqual(health.status, 200)

    async def test_login_binds_nonce_uses_pkce_and_keeps_tokens_server_side(self):
        response, query = await self.begin_login()
        self.assertEqual(query["client_id"], ["http://app.test:8097/"])
        self.assertEqual(query["redirect_uri"], ["http://app.test:8097/auth/callback"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        cookie = response.cookies[NONCE_COOKIE]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertNotEqual(cookie.value, query["state"][0])
        callback = await self.client.get("/auth/callback", params={"code": "good-code", "state": query["state"][0]}, allow_redirects=False)
        self.assertEqual(callback.status, 302)
        self.assertEqual(callback.headers["Location"], "/")
        session_cookie = callback.cookies[COOKIE_NAME]
        self.assertTrue(session_cookie["httponly"])
        self.assertEqual(session_cookie["samesite"], "Lax")
        self.assertNotIn("access-", session_cookie.value)
        self.assertNotIn("refresh-", await callback.text())
        self.assertEqual(len(self.store.items("auth/session:")), 1)
        state = await self.client.get("/api/state")
        self.assertEqual(state.status, 200)
        self.assertEqual(state.headers["Cache-Control"], "no-store")

    async def test_ha_ui_language_survives_signin_without_becoming_session_preference(self):
        home = await self.client.get("/?language=zh-Hans", allow_redirects=False)
        self.assertEqual(home.headers["Location"], "/auth/login?language=zh-Hans")
        response = await self.client.get(home.headers["Location"], allow_redirects=False)
        query = parse_qs(urlsplit(response.headers["Location"]).query)
        self.challenge = query["code_challenge"][0]
        pending = next(iter(self.store.items("auth/state:").values()))
        self.assertEqual(pending["language"], "zh-Hans")
        callback = await self.client.get("/auth/callback", params={"code": "good-code", "state": query["state"][0]}, allow_redirects=False)
        self.assertEqual(callback.status, 302)
        self.assertEqual(callback.headers["Location"], "/?language=zh-Hans")
        self.assertEqual(self.store.items("auth/state:"), {})
        record = next(iter(self.store.items("auth/session:").values()))
        self.assertNotIn("language", record)

    async def test_oauth_language_is_allowlisted_and_never_used_as_redirect_target(self):
        response = await self.client.get("/auth/login", params={"language": "//elsewhere.test/path"}, allow_redirects=False)
        query = parse_qs(urlsplit(response.headers["Location"]).query)
        self.challenge = query["code_challenge"][0]
        callback = await self.client.get("/auth/callback", params={"code": "good-code", "state": query["state"][0]}, allow_redirects=False)
        self.assertEqual(callback.status, 302)
        self.assertEqual(callback.headers["Location"], "/?language=en")
        self.assertEqual(callback.headers["Referrer-Policy"], "no-referrer")

    async def test_callback_requires_browser_nonce_and_rejects_expired_state(self):
        _, query = await self.begin_login()
        self.client.session.cookie_jar.clear()
        missing = await self.client.get("/auth/callback", params={"code": "good-code", "state": query["state"][0]})
        self.assertEqual(missing.status, 400)
        self.assertEqual(self.token_requests, [])
        _, query = await self.begin_login()
        for key, value in self.store.items("auth/state:").items():
            value["created"] = time.time() - STATE_TTL - 1
            self.store.set(key, value)
        expired = await self.client.get("/auth/callback", params={"code": "good-code", "state": query["state"][0]})
        self.assertEqual(expired.status, 400)
        self.assertEqual(self.token_requests, [])

    async def test_callback_state_and_code_are_single_use(self):
        _, query = await self.begin_login()
        params = {"code": "good-code", "state": query["state"][0]}
        response = await self.client.get("/auth/callback", params=params, allow_redirects=False)
        self.assertEqual(response.status, 302)
        replay = await self.client.get("/auth/callback", params=params, allow_redirects=False)
        self.assertEqual(replay.status, 400)
        self.assertEqual(len(self.token_requests), 1)

    async def test_cookie_mutations_require_custom_header_and_exact_origin(self):
        await self.login()
        missing = await self.client.post("/api/write")
        cross_site = await self.client.post("/api/write", headers=self.csrf("http://other.test"))
        no_origin = await self.client.post("/api/write", headers={"X-Requested-With": CSRF_HEADER})
        self.assertEqual([missing.status, cross_site.status, no_origin.status], [403, 403, 403])
        self.assertEqual(self.handler_writes, 0)
        valid = await self.client.post("/api/write", headers=self.csrf())
        self.assertEqual(valid.status, 200)
        self.assertEqual(self.handler_writes, 1)

    async def test_expired_access_refreshes_with_original_client_id(self):
        await self.login()
        key, record = next(iter(self.store.items("auth/session:").items()))
        record["expires_at"] = time.time() - 1
        self.store.set(key, record)
        response = await self.client.get("/api/state")
        self.assertEqual(response.status, 200)
        self.assertEqual(self.token_requests[-1], {"grant_type": "refresh_token", "refresh_token": "refresh-1", "client_id": self.auth.client_id})
        self.assertEqual(self.store.get(key)["access_token"], "access-2")

    async def test_revoked_session_is_rejected_and_cookie_deleted(self):
        await self.login()
        key, record = next(iter(self.store.items("auth/session:").items()))
        record["last_validated"] = 0
        self.store.set(key, record)
        self.accepted_tokens.discard(record["access_token"])
        self.refresh_tokens.clear()
        response = await self.client.get("/api/state")
        self.assertEqual(response.status, 401)
        self.assertIsNone(self.store.get(key))
        self.assertEqual(response.cookies[COOKIE_NAME]["max-age"], "0")

    async def test_ha_outage_fails_closed_without_deleting_session(self):
        await self.login()
        key, record = next(iter(self.store.items("auth/session:").items()))
        record["last_validated"] = 0
        self.store.set(key, record)
        self.api_unavailable = True
        response = await self.client.get("/api/state")
        self.assertEqual(response.status, 503)
        self.assertIsNotNone(self.store.get(key))

    async def test_bearer_mode_checks_ha_and_still_requires_mutation_header(self):
        headers = {"Authorization": "Bearer integration-token"}
        read = await self.client.get("/api/state", headers=headers)
        self.assertEqual(read.status, 200)
        rejected = await self.client.post("/api/write", headers=headers)
        self.assertEqual(rejected.status, 403)
        write = await self.client.post("/api/write", headers={**headers, "X-Requested-With": CSRF_HEADER})
        self.assertEqual(write.status, 200)
        bad = await self.client.get("/api/state", headers={"Authorization": "Bearer revoked"})
        self.assertEqual(bad.status, 401)

    async def test_logout_revokes_refresh_and_removes_local_session(self):
        await self.login()
        response = await self.client.post("/auth/logout", headers=self.csrf())
        self.assertEqual(response.status, 200)
        self.assertEqual(await response.json(), {"signed_out": True, "revoked": True})
        self.assertEqual(self.revocations, ["refresh-1"])
        self.assertEqual(self.store.items("auth/session:"), {})
        self.assertEqual((await self.client.get("/api/state")).status, 401)

    async def test_logout_clears_local_session_even_when_ha_is_unavailable(self):
        await self.login()
        key, record = next(iter(self.store.items("auth/session:").items()))
        record["last_validated"] = 0
        self.store.set(key, record)
        self.api_unavailable = True
        self.revocation_unavailable = True
        before = self.api_requests
        response = await self.client.post("/auth/logout", headers=self.csrf())
        self.assertEqual(response.status, 503)
        self.assertEqual(await response.json(), {"signed_out": True, "revoked": False})
        self.assertEqual(self.store.items("auth/session:"), {})
        self.assertEqual(response.cookies[COOKIE_NAME]["max-age"], "0")
        self.assertEqual(self.api_requests, before, "Sign-out must not depend on validating with an offline HA")
        self.assertEqual((await self.client.get("/api/state")).status, 401)

    def test_public_url_rejects_credentials_or_path_based_apps(self):
        for url in ("http://u:p@app.test/", "file:///tmp/test", "http://app.test/listening/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                HAAuth(self.store, self.outgoing, str(self.ha_server.make_url("/")), url)


if __name__ == "__main__":
    unittest.main()
