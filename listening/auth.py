"""Home Assistant OAuth sign-in; credentials remain on the server."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import math
import secrets
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

import aiohttp
from aiohttp import web

from .messages import normalize_language

COOKIE_NAME = "el_session"
NONCE_COOKIE = "el_oauth_nonce"
STATE_TTL = 600
SESSION_TTL = 30 * 86400
VALIDATION_INTERVAL = 60
CSRF_HEADER = "EnglishListening"
AUTH_REQUEST = web.RequestKey("listening_auth", dict) if hasattr(web, "RequestKey") else "listening_auth"
CLEAR_COOKIE_REQUEST = web.RequestKey("el_clear_cookie", bool) if hasattr(web, "RequestKey") else "el_clear_cookie"


class _Rejected(Exception):
    pass


class _Unavailable(Exception):
    pass


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _origin(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Configure an HTTP or HTTPS Home Assistant and public URL.")
    return parsed.scheme.lower() + "://" + parsed.netloc.lower()


class HAAuth:
    def __init__(self, store: Any, session: aiohttp.ClientSession, ha_url: str, public_url: str) -> None:
        self.store = store
        self.session = session
        self.ha_url = ha_url.rstrip("/")
        _origin(self.ha_url)
        self.origin = _origin(public_url)
        parsed = urlsplit(public_url)
        if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
            raise ValueError("The public URL must refer to the root of the listening service.")
        self.client_id = self.origin + "/"
        self.callback_url = self.origin + "/auth/callback"
        self.secure_cookie = parsed.scheme == "https"
        self._locks: dict[str, asyncio.Lock] = {}

    def setup_routes(self, app: web.Application) -> None:
        app.router.add_get("/auth/login", self.login)
        app.router.add_get("/auth/callback", self.callback)
        app.router.add_post("/auth/logout", self.logout)

    @web.middleware
    async def middleware(self, request: web.Request, handler):
        try:
            announcement = (request.method in {"GET", "HEAD"} and request.path.startswith("/static/announcements/"))
            if not announcement and not ((request.method == "GET" and request.path == "/health") or request.path.startswith("/auth/")):
                identity = await self._authorize(request)
                request[AUTH_REQUEST] = identity
            response = await handler(request)
        except web.HTTPException as error:
            response = error
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.get(CLEAR_COOKIE_REQUEST):
            response.del_cookie(COOKIE_NAME, path="/")
        if isinstance(response, web.HTTPException):
            raise response
        return response

    def _require_csrf(self, request: web.Request, bearer: bool = False) -> None:
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return
        if request.headers.get("X-Requested-With") != CSRF_HEADER:
            raise web.HTTPForbidden(text="The request could not be verified. Reload the page and try again.")
        if not bearer and request.headers.get("Origin") != self.origin:
            raise web.HTTPForbidden(text="The request did not come from the listening service.")

    def _unauthorized(self, request: web.Request):
        if request.path.startswith("/api/") or request.path == "/auth/logout":
            return web.HTTPUnauthorized(text='{"error":"Authentication required","login_url":"/auth/login"}',
                                        content_type="application/json")
        language = request.query.get("language")
        return web.HTTPFound("/auth/login" + ("?" + urlencode({"language": normalize_language(language)}) if language is not None else ""))

    def _unavailable(self, request: web.Request):
        message = "Home Assistant is temporarily unavailable. Please try again."
        if request.path.startswith("/api/") or request.path == "/auth/logout":
            return web.HTTPServiceUnavailable(text='{"error":"' + message + '"}',
                                              content_type="application/json", headers={"Retry-After": "5"})
        return web.HTTPServiceUnavailable(text=message, headers={"Retry-After": "5"})

    async def _authorize(self, request: web.Request) -> dict[str, Any]:
        authorization = request.headers.get("Authorization")
        if authorization is not None:
            if not authorization.startswith("Bearer ") or not authorization[7:].strip():
                raise self._unauthorized(request)
            self._require_csrf(request, bearer=True)
            try:
                await self._validate_access(authorization[7:].strip())
            except _Rejected:
                raise self._unauthorized(request)
            except _Unavailable:
                raise self._unavailable(request)
            return {"method": "bearer"}

        sid = request.cookies.get(COOKIE_NAME, "")
        if not re_valid_secret(sid):
            raise self._unauthorized(request)
        key = "auth/session:" + _hash(sid)
        record = self.store.get(key)
        if not record:
            request[CLEAR_COOKIE_REQUEST] = True
            raise self._unauthorized(request)
        self._require_csrf(request)
        async with self._locks.setdefault(key, asyncio.Lock()):
            # A second request may have refreshed or logged out this session.
            record = self.store.get(key)
            now = time.time()
            if not record or now - record.get("last_seen", 0) > SESSION_TTL:
                self.store.delete(key)
                request[CLEAR_COOKIE_REQUEST] = True
                raise self._unauthorized(request)
            try:
                refreshed = False
                if record.get("expires_at", 0) <= now + 30:
                    record = await self._refresh(record)
                    refreshed = True
                if refreshed or now - record.get("last_validated", 0) >= VALIDATION_INTERVAL:
                    try:
                        await self._validate_access(record["access_token"])
                    except _Rejected:
                        record = await self._refresh(record)
                        await self._validate_access(record["access_token"])
                    record["last_validated"] = now
                record["last_seen"] = now
                # Sign-out is local and must work while HA is unavailable. It may
                # remove this row while a refresh/validation request is in flight.
                if self.store.get(key) is None:
                    request[CLEAR_COOKIE_REQUEST] = True
                    raise self._unauthorized(request)
                self.store.set(key, record)
            except (KeyError, _Rejected):
                self.store.delete(key)
                request[CLEAR_COOKIE_REQUEST] = True
                raise self._unauthorized(request)
            except _Unavailable:
                raise self._unavailable(request)
        return {"method": "cookie", "session_key": key}

    async def _validate_access(self, token: str) -> None:
        try:
            async with self.session.get(self.ha_url + "/api/", headers={"Authorization": "Bearer " + token},
                                        timeout=aiohttp.ClientTimeout(total=10), allow_redirects=False) as response:
                if response.status in {401, 403}:
                    raise _Rejected()
                if response.status != 200:
                    raise _Unavailable()
                await response.read()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as error:
            raise _Unavailable() from error

    async def _tokens(self, data: dict[str, str]) -> dict[str, Any]:
        try:
            async with self.session.post(self.ha_url + "/auth/token", data=data,
                                         timeout=aiohttp.ClientTimeout(total=15), allow_redirects=False) as response:
                if response.status in {400, 401, 403}:
                    raise _Rejected()
                if response.status != 200:
                    raise _Unavailable()
                result = await response.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as error:
            raise _Unavailable() from error
        if not isinstance(result, dict) or not isinstance(result.get("access_token"), str) or not result["access_token"]:
            raise _Rejected()
        try:
            expiry = float(result["expires_in"])
        except (KeyError, TypeError, ValueError) as error:
            raise _Rejected() from error
        if not math.isfinite(expiry) or expiry <= 0:
            raise _Rejected()
        result["expires_at"] = time.time() + expiry
        return result

    async def _refresh(self, record: dict[str, Any]) -> dict[str, Any]:
        refresh = record.get("refresh_token")
        if not isinstance(refresh, str) or not refresh:
            raise _Rejected()
        result = await self._tokens({"grant_type": "refresh_token", "refresh_token": refresh,
                                     "client_id": self.client_id})
        return {**record, "access_token": result["access_token"],
                "refresh_token": result.get("refresh_token", refresh), "expires_at": result["expires_at"]}

    async def login(self, request: web.Request) -> web.StreamResponse:
        now = time.time()
        for key, entry in self.store.items("auth/state:").items():
            if now - entry.get("created", 0) > STATE_TTL:
                self.store.delete(key)
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        record = {"created": now, "nonce_hash": _hash(nonce), "verifier": verifier}
        if "language" in request.query:
            # Carry the requesting HA UI's locale through this single login flow.
            # This is not a session preference or a server-wide language setting.
            record["language"] = normalize_language(request.query["language"])
        self.store.set("auth/state:" + _hash(state), record)
        query = urlencode({"response_type": "code", "client_id": self.client_id,
                           "redirect_uri": self.callback_url, "state": state,
                           "code_challenge": challenge, "code_challenge_method": "S256"})
        response = web.HTTPFound(self.ha_url + "/auth/authorize?" + query)
        response.set_cookie(NONCE_COOKIE, nonce, max_age=STATE_TTL, path="/auth", httponly=True,
                            secure=self.secure_cookie, samesite="Lax")
        return response

    async def callback(self, request: web.Request) -> web.StreamResponse:
        state = request.query.get("state", "")
        nonce = request.cookies.get(NONCE_COOKIE, "")
        code = request.query.get("code", "")
        key = "auth/state:" + _hash(state)
        record = self.store.get(key) if re_valid_secret(state) else None
        if not record or not re_valid_secret(nonce) or not code or len(code) > 4096:
            raise web.HTTPBadRequest(text="Sign-in could not be verified. Open /auth/login to try again.")
        if time.time() - record.get("created", 0) > STATE_TTL or not hmac.compare_digest(record.get("nonce_hash", ""), _hash(nonce)):
            self.store.delete(key)
            raise web.HTTPBadRequest(text="Sign-in expired or could not be verified. Open /auth/login to try again.")
        # OAuth authorization codes and their browser-bound state are single use.
        self.store.delete(key)
        try:
            tokens = await self._tokens({"grant_type": "authorization_code", "code": code,
                                         "client_id": self.client_id, "code_verifier": record["verifier"]})
            refresh = tokens.get("refresh_token")
            if not isinstance(refresh, str) or not refresh:
                raise _Rejected()
            await self._validate_access(tokens["access_token"])
        except (KeyError, _Rejected):
            raise web.HTTPUnauthorized(text="Home Assistant did not approve sign-in. Open /auth/login to try again.")
        except _Unavailable:
            raise self._unavailable(request)
        sid = secrets.token_urlsafe(32)
        now = time.time()
        self.store.set("auth/session:" + _hash(sid), {"access_token": tokens["access_token"],
                       "refresh_token": refresh, "expires_at": tokens["expires_at"],
                       "created": now, "last_seen": now, "last_validated": now})
        response = web.HTTPFound("/" + ("?" + urlencode({"language": normalize_language(record["language"])})
                                        if "language" in record else ""))
        response.set_cookie(COOKIE_NAME, sid, max_age=SESSION_TTL, path="/", httponly=True,
                            secure=self.secure_cookie, samesite="Lax")
        response.del_cookie(NONCE_COOKIE, path="/auth")
        return response

    async def logout(self, request: web.Request) -> web.Response:
        self._require_csrf(request)
        if request.headers.get("Authorization"):
            raise web.HTTPBadRequest(text="Sign out using the browser session.")
        sid = request.cookies.get(COOKIE_NAME, "")
        key = "auth/session:" + _hash(sid) if re_valid_secret(sid) else None
        record = (self.store.get(key) or {}) if key else {}
        # Remove the local session before contacting HA, even if HA is offline.
        if key:
            self.store.delete(key)
            self._locks.pop(key, None)
        request[CLEAR_COOKIE_REQUEST] = True
        refresh = record.get("refresh_token")
        if refresh:
            try:
                async with self.session.post(self.ha_url + "/auth/revoke", data={"token": refresh},
                                             timeout=aiohttp.ClientTimeout(total=10), allow_redirects=False) as response:
                    if response.status != 200:
                        return web.json_response({"signed_out": True, "revoked": False}, status=503)
                    await response.read()
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
                return web.json_response({"signed_out": True, "revoked": False}, status=503)
        return web.json_response({"signed_out": True, "revoked": True})


def re_valid_secret(value: str) -> bool:
    return 32 <= len(value) <= 256 and all(char.isascii() and (char.isalnum() or char in "_-") for char in value)
