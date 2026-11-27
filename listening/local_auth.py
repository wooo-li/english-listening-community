"""Single-owner sign-in for standalone installations; no HA or MA credentials.

The service is a single writer. A setup code delivered privately by the server
installer authorizes the initial claim; merely reaching the LAN page does not.
Passwords use scrypt off the event loop and only hashes of session cookies are
stored. The existing HA sign-in module remains a separate authentication mode.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
from ipaddress import IPv4Address
import json
import math
import secrets
import time
from functools import wraps
from typing import Any
from urllib.parse import urlsplit

from aiohttp import web

from . import setup_handoff
from . import password_reset
from .password_reset import ACCOUNT_KEY, SESSION_PREFIX
from .auth import AUTH_REQUEST, CLEAR_COOKIE_REQUEST, CSRF_HEADER
from .eventlog import log_context, log_event, opaque_id, register_secrets


COOKIE_NAME = "el_local_session"
BOOTSTRAP_HEADER = "X-Bootstrap-Token"
SESSION_TTL = 30 * 86400
IDLE_TTL = 7 * 86400
MAX_SESSIONS = 20
BODY_LIMIT = 4096
ATTEMPT_WINDOW = 60
PEER_ATTEMPTS = 5
GLOBAL_ATTEMPTS = 20
SCRYPT_N, SCRYPT_R, SCRYPT_P = 32768, 8, 1


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _error(status: int, message: str, *, headers=None):
    return web.json_response({"error": message}, status=status, headers=headers)


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R,
                          p=SCRYPT_P, dklen=32, maxmem=64 * 1024 * 1024)


def _valid_sid(value: str) -> bool:
    return (isinstance(value, str) and 32 <= len(value) <= 128
            and all(char.isascii() and (char.isalnum() or char in "-_") for char in value))


def _audit_auth(action):
    """Record authentication outcomes without ever inspecting credential bodies."""
    def decorate(handler):
        @wraps(handler)
        async def audited(self, request):
            peer = opaque_id(request.remote or "unknown")
            started = time.monotonic()
            status, error_type = 500, None
            with log_context(source="auth", peer_id=peer):
                try:
                    response = await handler(self, request)
                    status = response.status
                    return response
                except web.HTTPException as error:
                    status = error.status
                    raise
                except asyncio.CancelledError:
                    status = 499
                    raise
                except Exception as error:
                    error_type = type(error).__name__
                    raise
                finally:
                    category = {400: "invalid_input", 401: "invalid_credentials", 403: "request_rejected",
                                408: "request_timeout", 409: "already_configured", 413: "body_too_large",
                                429: "rate_limit", 499: "cancelled", 503: "setup_unavailable"}.get(status)
                    outcome = "succeeded" if status < 400 else "rate_limited" if status == 429 else "cancelled" if status == 499 else "rejected" if status < 500 else "failed"
                    fields = {"outcome": outcome, "http_status": status,
                              "elapsed_ms": round((time.monotonic()-started)*1000, 3)}
                    if category:
                        fields["category"] = category
                    if error_type:
                        fields["error_type"] = error_type
                    log_event("auth." + action, level="WARNING" if status >= 400 and status != 499 else "INFO",
                              throttle_key=f"auth:{action}:{peer}:{status}" if status >= 400 else None,
                              throttle_seconds=30 if status >= 400 else 0, **fields)
        return audited
    return decorate


class LocalAuth:
    def __init__(self, store: Any, public_url: str, *, bootstrap_secret: str | None = None, family_address: str | None = None,
                 public_paths: tuple[str, ...] = ("/", "/static/"), now=None) -> None:
        parsed = urlsplit(public_url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
            raise ValueError("Configure an HTTP or HTTPS public URL at the service root.")
        if bootstrap_secret is not None and (not isinstance(bootstrap_secret, str)
                or not 32 <= len(bootstrap_secret) <= 256
                or any(ord(char) < 33 or ord(char) > 126 for char in bootstrap_secret)):
            raise ValueError("The private setup code must contain 32–256 printable non-space characters.")
        if any(not isinstance(path, str) or not path.startswith("/")
               or "?" in path or "#" in path for path in public_paths):
            raise ValueError("Public paths must be absolute application paths.")
        self.store, self.origin = store, parsed.scheme.lower() + "://" + parsed.netloc.lower()
        self.family_origin = None
        if family_address:
            address = IPv4Address(family_address)
            if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port
                    or not address.is_private or address.is_loopback or address.is_link_local
                    or address.is_multicast or address.is_reserved or address.is_unspecified):
                raise ValueError("Family access requires a household IPv4 address and a loopback installation.")
            self.family_origin = f"http://{address}:{parsed.port}"
        self.secure_cookie = parsed.scheme == "https"
        self.public_paths = public_paths
        self._now = now or time.time
        self._bootstrap_hash = _hash(bootstrap_secret) if bootstrap_secret is not None else None
        if bootstrap_secret is not None:
            register_secrets(bootstrap_secret)
        self._setup_lock = asyncio.Lock()
        self._kdf_slots = asyncio.Semaphore(2)
        self._dummy_salt = secrets.token_bytes(16)
        self._dummy_digest = secrets.token_bytes(32)
        self._attempts: dict[str, list[float]] = {}
        self._global_attempts: list[float] = []
        self.on_session_revoked = None
        log_event("auth.ready", source="auth", configured=self.store.get(ACCOUNT_KEY) is not None,
                  setup_available=self.store.get(ACCOUNT_KEY) is None and self._bootstrap_hash is not None)

    def setup_routes(self, app: web.Application) -> None:
        app.router.add_get("/auth/status", self.status)
        app.router.add_post("/auth/setup", self.setup)
        app.router.add_post("/auth/login", self.login)
        app.router.add_post("/auth/reset-password", self.reset_password)
        app.router.add_post("/auth/logout", self.logout)

    def _public(self, request: web.Request) -> bool:
        if request.method in {"GET", "HEAD"}:
            if request.path in {"/health", "/auth/status"}:
                return True
            return any(request.path == path or (path != "/" and path.endswith("/")
                and request.path.startswith(path)) for path in self.public_paths)
        return request.method == "POST" and request.path in {
            "/auth/setup", "/auth/login", "/auth/logout", "/auth/reset-password"}

    @web.middleware
    async def middleware(self, request: web.Request, handler):
        try:
            if not self._public(request):
                identity = self._identity(request)
                if identity is None:
                    if request.path.startswith("/api/"):
                        response = web.json_response({"error": "Authentication required", "login_url": "/"}, status=401)
                    else:
                        response = web.HTTPFound("/?return_to=receiver" if request.path == "/receiver" else "/")
                else:
                    self._csrf(request)
                    request[AUTH_REQUEST] = identity
                    response = await handler(request)
            else:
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

    def accepts_origin(self, request: web.Request) -> bool:
        origin = request.headers.get("Origin")
        if origin == self.origin:
            return True
        return (self.family_origin is not None and origin == self.family_origin
                and request.path != "/auth/setup" and origin == "http://" + request.host)

    def _csrf(self, request: web.Request) -> None:
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return
        if (not self.accepts_origin(request)
                or request.headers.get("X-Requested-With") != CSRF_HEADER):
            raise web.HTTPForbidden(text=json.dumps({"error": "The request could not be verified. Reload the page and try again."}),
                                    content_type="application/json")

    def _identity(self, request: web.Request) -> dict[str, Any] | None:
        if request.headers.get("Authorization") is not None:
            return None
        sid = request.cookies.get(COOKIE_NAME, "")
        if not _valid_sid(sid):
            if sid:
                request[CLEAR_COOKIE_REQUEST] = True
            return None
        key = SESSION_PREFIX + _hash(sid)
        identity = self.session_identity(key, touch=True)
        if identity is None:
            request[CLEAR_COOKIE_REQUEST] = True
        return identity

    def session_identity(self, key: str, *, touch: bool = False) -> dict[str, Any] | None:
        """Validate an already-admitted long-lived connection without its cookie.

        A connection carries the private hashed session reference, never the raw
        cookie. Recheck both expiry limits and account ownership on each lease;
        merely finding a session row is insufficient after revocation or expiry.
        """
        if (not isinstance(key, str) or not key.startswith(SESSION_PREFIX)
                or len(key) != len(SESSION_PREFIX)+64
                or any(c not in "0123456789abcdef" for c in key[len(SESSION_PREFIX):])):
            return None
        record = self.store.get(key)
        account = self.store.get(ACCOUNT_KEY)
        now = self._now()
        valid = isinstance(record, dict) and isinstance(account, dict)
        if valid:
            try:
                created, seen = float(record["created"]), float(record["last_seen"])
                valid = (math.isfinite(created) and math.isfinite(seen)
                         and 0 <= now-created < SESSION_TTL and 0 <= now-seen < IDLE_TTL
                         and record["account_id"] == account["id"])
            except (KeyError, TypeError, ValueError, OverflowError):
                valid = False
        if not valid:
            self.store.delete(key)
            return None
        if touch and now-seen >= 1:
            record["last_seen"] = now
            self.store.set(key, record)
        return {"method": "cookie", "session_key": key, "username": account["username"]}

    def _reserve_attempt(self, request: web.Request, action: str) -> int | None:
        now = self._now()
        cutoff = now-ATTEMPT_WINDOW
        self._global_attempts = [stamp for stamp in self._global_attempts if stamp > cutoff]
        # Limit both expensive KDF work and unbounded attacker-controlled map keys.
        self._attempts = {key: [stamp for stamp in stamps if stamp > cutoff]
                          for key, stamps in self._attempts.items() if any(stamp > cutoff for stamp in stamps)}
        key = action + ":" + _hash(request.remote or "unknown")
        stamps = self._attempts.get(key, [])
        if len(stamps) >= PEER_ATTEMPTS or len(self._global_attempts) >= GLOBAL_ATTEMPTS:
            oldest = stamps[0] if len(stamps) >= PEER_ATTEMPTS else self._global_attempts[0]
            return max(1, math.ceil(oldest+ATTEMPT_WINDOW-now))
        self._attempts[key] = [*stamps, now]
        self._global_attempts.append(now)
        return None

    async def _read_json(self, request: web.Request):
        if request.content_type != "application/json":
            raise web.HTTPBadRequest(text='{"error":"Send a JSON username and password."}', content_type="application/json")
        if request.content_length is not None and request.content_length > BODY_LIMIT:
            raise web.HTTPRequestEntityTooLarge(max_size=BODY_LIMIT, actual_size=request.content_length)
        async def read():
            data = bytearray()
            async for chunk in request.content.iter_chunked(1024):
                data.extend(chunk)
                if len(data) > BODY_LIMIT:
                    raise web.HTTPRequestEntityTooLarge(max_size=BODY_LIMIT, actual_size=len(data))
            return data
        try:
            data = json.loads(await asyncio.wait_for(read(), timeout=10))
        except (ValueError, UnicodeDecodeError):
            raise web.HTTPBadRequest(text='{"error":"Send a JSON username and password."}', content_type="application/json") from None
        except asyncio.TimeoutError:
            raise web.HTTPRequestTimeout(text='{"error":"The request took too long. Please try again."}', content_type="application/json") from None
        return data

    @staticmethod
    def _valid_password(password):
        return isinstance(password, str) and 8 <= len(password) <= 128 and bool(password.strip())

    async def _body(self, request: web.Request) -> dict[str, Any]:
        data = await self._read_json(request)
        if not isinstance(data, dict) or set(data) != {"username", "password"}:
            raise web.HTTPBadRequest(text='{"error":"Send a username and password."}', content_type="application/json")
        username, password = data.get("username"), data.get("password")
        try:
            username_bytes = username.encode() if isinstance(username, str) else b""
            password_bytes = password.encode() if isinstance(password, str) else b""
        except UnicodeEncodeError:
            raise web.HTTPBadRequest(text='{"error":"Enter valid text for the username and password."}', content_type="application/json") from None
        if (not isinstance(username, str) or not 1 <= len(username.strip()) <= 64
                or any(ord(char) < 32 or ord(char) == 127 for char in username)
                or not self._valid_password(password) or len(password_bytes) > 512 or not username_bytes):
            raise web.HTTPBadRequest(text='{"error":"Use a username of 1–64 characters and a password of 8–128 characters."}', content_type="application/json")
        return {"username": username.strip(), "password": password}

    async def _password(self, password: str, salt: bytes) -> bytes:
        await self._kdf_slots.acquire()
        task = asyncio.create_task(asyncio.to_thread(_derive, password, salt))
        def completed(future):
            self._kdf_slots.release()
            if not future.cancelled():
                future.exception()
        task.add_done_callback(completed)
        # A disconnected request must not release its expensive worker slot early.
        return await asyncio.shield(task)

    async def _password_record(self, password):
        salt = secrets.token_bytes(16)
        digest = await self._password(password, salt)
        return {"algorithm": "scrypt", "n": SCRYPT_N, "r": SCRYPT_R,
                "p": SCRYPT_P, "salt": salt.hex(), "digest": digest.hex()}

    def _issue_session(self, response: web.Response, account: dict) -> None:
        now = self._now()
        rows = self.store.items(SESSION_PREFIX)
        for key, record in rows.items():
            try:
                expired = now-record["created"] >= SESSION_TTL or now-record["last_seen"] >= IDLE_TTL
            except (KeyError, TypeError):
                expired = True
            if expired:
                self.store.delete(key)
        rows = self.store.items(SESSION_PREFIX)
        for key in sorted(rows, key=lambda key: rows[key].get("created", 0))[:max(0, len(rows)-MAX_SESSIONS+1)]:
            self.store.delete(key)
        sid = secrets.token_urlsafe(32)
        self.store.set(SESSION_PREFIX + _hash(sid), {"account_id": account["id"], "created": now, "last_seen": now})
        response.set_cookie(COOKIE_NAME, sid, max_age=SESSION_TTL, path="/", httponly=True,
                            secure=self.secure_cookie, samesite="Lax")

    async def status(self, request: web.Request) -> web.Response:
        configured = isinstance(self.store.get(ACCOUNT_KEY), dict)
        identity = self._identity(request)
        data = {"configured": configured, "authenticated": identity is not None,
                "setup_available": not configured and self._bootstrap_hash is not None}
        if identity:
            data["username"] = identity["username"]
        return web.json_response(data)

    @_audit_auth("setup")
    async def setup(self, request: web.Request) -> web.Response:
        self._csrf(request)
        if self.store.get(ACCOUNT_KEY) is not None:
            return _error(409, "This server is already configured. Sign in instead.")
        if self._bootstrap_hash is None:
            return _error(503, "Initial setup is unavailable. Open the server installer to obtain a setup code.")
        retry = self._reserve_attempt(request, "setup")
        if retry is not None:
            return _error(429, "Too many attempts. Please try again shortly.", headers={"Retry-After": str(retry)})
        supplied = request.headers.get(BOOTSTRAP_HEADER, "")
        if not (hmac.compare_digest(_hash(supplied), self._bootstrap_hash) or
                setup_handoff.valid(supplied, self._bootstrap_hash, self.origin, self._now())):
            return _error(403, "The setup code could not be verified.")
        credentials = await self._body(request)
        async with self._setup_lock:
            if self.store.get(ACCOUNT_KEY) is not None:
                return _error(409, "This server is already configured. Sign in instead.")
            account = {"id": secrets.token_hex(16), "username": credentials["username"],
                       "password": await self._password_record(credentials["password"])}
            self.store.set(ACCOUNT_KEY, account)
            self._bootstrap_hash = None
            response = web.json_response({"authenticated": True, "username": account["username"]}, status=201)
            self._issue_session(response, account)
            return response

    @_audit_auth("login")
    async def login(self, request: web.Request) -> web.Response:
        self._csrf(request)
        retry = self._reserve_attempt(request, "login")
        if retry is not None:
            return _error(429, "Too many attempts. Please try again shortly.", headers={"Retry-After": str(retry)})
        credentials = await self._body(request)
        account = self.store.get(ACCOUNT_KEY)
        if not isinstance(account, dict):
            return _error(503, "Complete initial setup before signing in.")
        valid = False
        salt, expected = self._dummy_salt, self._dummy_digest
        record = account.get("password", {})
        try:
            record_valid = (record["algorithm"] == "scrypt" and record["n"] == SCRYPT_N
                            and record["r"] == SCRYPT_R and record["p"] == SCRYPT_P
                            and len(record["salt"]) == 32 and len(record["digest"]) == 64)
            if record_valid:
                salt, expected = bytes.fromhex(record["salt"]), bytes.fromhex(record["digest"])
                valid = hmac.compare_digest(credentials["username"].casefold().encode(), account["username"].casefold().encode())
        except (KeyError, ValueError, TypeError, AttributeError):
            valid = False
        actual = await self._password(credentials["password"], salt)
        # A reset may have completed while the password hash was running.
        if not (valid and hmac.compare_digest(actual, expected) and self.store.get(ACCOUNT_KEY) == account):
            return _error(401, "The username or password is incorrect.")
        response = web.json_response({"authenticated": True, "username": account["username"]})
        self._issue_session(response, account)
        return response

    @_audit_auth("password_reset")
    async def reset_password(self, request: web.Request):
        self._csrf(request)
        retry = self._reserve_attempt(request, "password_reset")
        if retry is not None:
            return _error(429, "Too many attempts. Please try again shortly.", headers={"Retry-After": str(retry)})
        data = await self._read_json(request)
        invalid_code = "The reset code is invalid or expired. Ask your administrator for a new code."
        if not isinstance(data, dict) or set(data) != {"code", "password"}:
            return _error(400, "Enter the reset code and a new password.")
        code, password = data["code"], data["password"]
        if not password_reset.valid(self.store.get(password_reset.RESET_KEY), code, self._now()):
            return _error(403, invalid_code)
        if not self._valid_password(password) or any(0xD800 <= ord(c) <= 0xDFFF for c in password):
            return _error(400, "Use a password of 8–128 characters.")
        record = await self._password_record(password)
        revoked = password_reset.redeem(self.store, code, record, self._now)
        if revoked is None:
            return _error(403, invalid_code)
        if self.on_session_revoked:
            for key in revoked:
                self.on_session_revoked(key)
        response = web.json_response({"authenticated": False})
        response.del_cookie(COOKIE_NAME, path="/")
        return response

    @_audit_auth("logout")
    async def logout(self, request: web.Request) -> web.Response:
        self._csrf(request)
        sid = request.cookies.get(COOKIE_NAME, "")
        if _valid_sid(sid):
            key = SESSION_PREFIX + _hash(sid)
            self.store.delete(key)
            if self.on_session_revoked is not None:
                # The subscriber invalidates its leases synchronously, then
                # schedules transport/engine cleanup without delaying sign-out.
                self.on_session_revoked(key)
        response = web.json_response({"authenticated": False})
        response.del_cookie(COOKIE_NAME, path="/")
        return response
