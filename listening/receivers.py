"""Authenticated, generation-fenced Web receiver transport and launch registry.

The registry never saves a plan or starts playback. Engine alone issues scoped
render permits, and every browser must acknowledge a cleared renderer before MA
can send that attempt's first audio. MA credentials stay on the server.
"""
from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
import json
import math
import re
import secrets
import time
from typing import Any

import aiohttp
from aiohttp import web

from .auth import AUTH_REQUEST
from .eventlog import log_event
from .ma import MAError

MAPPING_PREFIX = "receiver/mapping:"
LEASE_SECONDS = 5.0
TICKET_SECONDS = 20.0
FLOW_SECONDS = 120.0
MAX_CONNECTIONS = 20
MAX_MAPPINGS = 128
MAX_TICKETS = 64
MAX_FLOWS = 128
BODY_LIMIT = 4096
_ID = re.compile(r"[A-Za-z0-9_-]{32,80}\Z")
_NONCE = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")

# These are application-owned messages, not arbitrary exception text. Log only
# a bounded code so rejection diagnostics cannot disclose a ticket, protocol
# payload, SDK identity, upstream credential or exception detail.
_REJECTION_REASONS = {
    "Expected a receiver admission ticket.": "invalid_admission",
    "The receiver ticket is invalid or expired.": "invalid_ticket",
    "This receiver is already open in another page.": "duplicate_receiver",
    "Expected the receiver identity handshake.": "invalid_init_frame",
    "The receiver protocol identity could not be verified.": "identity_mismatch",
    "This receiver is already connected to Music Assistant.": "ma_already_connected",
    "Receiver text frame exceeds its limit.": "text_frame_too_large",
    "Expected a receiver protocol object.": "invalid_protocol_object",
    "The receiver handshake cannot be replaced.": "duplicate_init",
    "The receiver connection marker did not match.": "hello_marker_mismatch",
    "Invalid upstream protocol namespace.": "invalid_upstream_namespace",
    "Invalid receiver control frame.": "invalid_control",
    "Invalid receiver audio state.": "invalid_audio_state",
    "Invalid receiver stream completion evidence.": "invalid_completion_evidence",
    "Invalid receiver rendering evidence.": "invalid_rendering_evidence",
    "Unknown receiver control frame.": "unknown_control",
    "The receiver mapping changed. Select this device again.": "replaced_mapping",
    "Music Assistant did not verify this local receiver.": "ma_verification_timeout",
}


def _rejection_reason(error):
    if isinstance(error, json.JSONDecodeError):
        return "invalid_json"
    try:
        return _REJECTION_REASONS.get(str(error), "connection_failure")
    except Exception:
        return "connection_failure"


def _reference(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Provide a valid browser receiver reference.")
    return value


@dataclass
class _Connection:
    browser_ref: str
    receiver_id: str
    generation: str
    marker: str
    session_key: str
    ws: Any
    last_seen: float
    upstream: Any = None
    player_id: str | None = None
    verified: bool = False
    connected: bool = True
    audio_running: bool = False
    permit: dict | None = None
    prepared: asyncio.Future | None = None
    cue_id: str | None = None
    cue_done: asyncio.Future | None = None
    loss_reported: bool = False
    tasks: list = field(default_factory=list)
    stream_check_task: asyncio.Task | None = None
    stream_check_key: tuple | None = None


class ReceiverRegistry:
    def __init__(self, store, ma, engine, auth, *, monotonic=None):
        self.store, self.ma, self.engine, self.auth = store, ma, engine, auth
        self._now = monotonic or time.monotonic
        self.mappings = {key[len(MAPPING_PREFIX):]: value
                         for key, value in store.items(MAPPING_PREFIX).items()
                         if isinstance(value, dict)}
        self.connections: dict[str, _Connection] = {}
        self.tickets: dict[str, dict] = {}
        self.flows: dict[str, dict] = {}
        self._tasks: set[asyncio.Task] = set()
        self._monitor_task = None
        self._closed = False
        self.auth.on_session_revoked = self.session_revoked

    def _spawn(self, operation):
        task = asyncio.create_task(operation)
        self._tasks.add(task)
        def completed(done):
            self._tasks.discard(done)
            if not done.cancelled():
                try:
                    done.result()
                except Exception as error:
                    log_event("receiver.background_failed", source="receiver", level="WARNING",
                              error_type=type(error).__name__,
                              throttle_key="receiver.background_failed:"+type(error).__name__,
                              throttle_seconds=30)
        task.add_done_callback(completed)
        return task

    def _prune(self):
        now = self._now()
        self.tickets = {key: row for key, row in self.tickets.items() if row["expires"] > now}
        self.flows = {key: row for key, row in self.flows.items() if row["expires"] > now}

    def _session(self, request):
        identity = request.get(AUTH_REQUEST)
        if not identity or identity.get("method") != "cookie":
            raise web.HTTPForbidden(text="A signed-in browser session is required.")
        return identity["session_key"]

    async def _body(self, request):
        if request.content_type != "application/json":
            raise ValueError("Send a JSON receiver request.")
        if request.content_length is not None and request.content_length > BODY_LIMIT:
            raise web.HTTPRequestEntityTooLarge(max_size=BODY_LIMIT, actual_size=request.content_length)
        data = bytearray()
        async with asyncio.timeout(10):
            async for part in request.content.iter_chunked(1024):
                data.extend(part)
                if len(data) > BODY_LIMIT:
                    raise web.HTTPRequestEntityTooLarge(max_size=BODY_LIMIT, actual_size=len(data))
        try:
            body = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            raise ValueError("Send a valid JSON receiver request.") from None
        if not isinstance(body, dict):
            raise ValueError("Send a valid JSON receiver request.")
        return body

    def _mapping(self, browser_ref, receiver_id):
        mapping = self.mappings.get(browser_ref)
        if mapping is None:
            if len(self.mappings) >= MAX_MAPPINGS:
                raise ValueError("The receiver limit has been reached.")
            if any(row.get("receiver_id") == receiver_id for row in self.mappings.values()):
                raise ValueError("This receiver belongs to a different browser reference.")
            mapping = {"receiver_id": receiver_id, "player_id": None,
                       "name": "Local receiver", "verified": False}
            self.mappings[browser_ref] = mapping
            self.store.set(MAPPING_PREFIX+browser_ref, mapping)
        elif mapping.get("receiver_id") != receiver_id:
            raise ValueError("The browser receiver identity changed. Select a new receiver explicitly.")
        return mapping

    def _for_player(self, player_id):
        return next((connection for connection in self.connections.values()
                     if connection.player_id == player_id), None)

    def is_managed(self, player_id):
        return any(mapping.get("verified") and mapping.get("player_id") == player_id
                   for mapping in self.mappings.values())

    def _can_reconnect_owned_player(self, connection, player):
        """Recognize MA's retained row after our previous transport was lost.

        MA keeps a disconnected Sendspin player available during its reconnect
        grace period. Only a previously verified marker can identify that row;
        ticket issuance changes last_marker before a handshake has been proved.
        The normal authenticated Sendspin key handshake and fresh-marker/queue
        verification still run before this new generation becomes ready.
        """
        mapping = self.mappings.get(connection.browser_ref, {})
        marker = mapping.get("last_verified_marker")
        info = player.get("device_info") or {}
        return bool(mapping.get("verified") is True
                    and mapping.get("receiver_id") == connection.receiver_id
                    and mapping.get("player_id") == connection.receiver_id
                    and isinstance(marker, str)
                    and re.fullmatch(r"el-receiver/2\.[0-9a-f]{32}", marker)
                    and player.get("player_id") == connection.receiver_id
                    and str(player.get("provider", "")).split("--", 1)[0] == "sendspin"
                    and player.get("type") == "player"
                    and player.get("enabled", True)
                    and info.get("software_version") == marker
                    and not any(other is not connection and other.connected
                                and other.receiver_id == connection.receiver_id
                                for other in self.connections.values()))

    def ready(self, player_id, generation=None):
        connection = self._for_player(player_id)
        return bool(not self._closed and connection and connection.connected and connection.verified and connection.audio_running
                    and (generation is None or generation == connection.generation)
                    and self._now()-connection.last_seen <= LEASE_SECONDS
                    and self.auth.session_identity(connection.session_key) is not None)

    def _summary(self, browser_ref):
        mapping = self.mappings.get(browser_ref)
        if not mapping or not mapping.get("verified") or not mapping.get("player_id"):
            return None
        player_id = mapping["player_id"]
        connection = self.connections.get(browser_ref)
        live = bool(connection and connection.connected and connection.verified)
        return {"player_id": player_id, "name": mapping.get("name") or "Local receiver",
                "ready": self.ready(player_id), "connected": live,
                "generation": connection.generation if live else None}

    async def current(self, request):
        self._session(request)
        browser_ref = _reference(request.query.get("browser_ref"))
        rows = []
        for ref in self.mappings:
            summary = self._summary(ref)
            if summary:
                rows.append({**summary, "this_browser": ref == browser_ref})
        return web.json_response({"browser_ref": browser_ref, "receiver": self._summary(browser_ref),
                                  "managed_players": rows})

    async def launch(self, request):
        session_key = self._session(request)
        body = await self._body(request)
        browser_ref = _reference(body.get("browser_ref"))
        plan_id = body.get("plan_id")
        if not isinstance(plan_id, str) or not re.fullmatch(r"plan_(?:[123]|new|[0-9a-f]{32})", plan_id):
            raise ValueError("Choose a valid listening plan.")
        if plan_id != "plan_new":
            self.engine.get_plan(plan_id)
        edit_nonce, selection = body.get("edit_nonce"), body.get("selection_epoch")
        if (not isinstance(edit_nonce, str) or not _NONCE.fullmatch(edit_nonce)
                or type(selection) is not int or not 0 <= selection < 2**31):
            raise ValueError("Provide a valid plan edit context.")
        self._prune()
        if (len(self.flows) >= MAX_FLOWS
                or sum(row["session_key"] == session_key for row in self.flows.values()) >= 32):
            raise web.HTTPTooManyRequests(text="Too many pending receiver launches. Try again shortly.")
        flow = secrets.token_urlsafe(24)
        self.flows[flow] = {"session_key": session_key, "browser_ref": browser_ref,
            "plan_id": plan_id, "edit_nonce": edit_nonce, "selection_epoch": selection,
            "expires": self._now()+FLOW_SECONDS}
        return web.json_response({"flow": flow, "expires_in": int(FLOW_SECONDS)})

    async def launch_status(self, request):
        session_key = self._session(request)
        self._prune()
        flow = request.match_info["flow"]
        row = self.flows.get(flow)
        if not row or row["session_key"] != session_key:
            raise web.HTTPNotFound(text="This receiver launch has expired.")
        receiver = self._summary(row["browser_ref"])
        return web.json_response({"flow": flow, "status": "ready" if receiver and receiver["ready"] else "pending",
            "plan_id": row["plan_id"], "edit_nonce": row["edit_nonce"],
            "selection_epoch": row["selection_epoch"], "receiver": receiver})

    async def ticket(self, request):
        session_key = self._session(request)
        body = await self._body(request)
        browser_ref = _reference(body.get("browser_ref"))
        receiver_id = _reference(body.get("receiver_id"))
        name = body.get("name")
        if name is not None and (not isinstance(name, str) or not 1 <= len(name) <= 128
                or any(ord(c) < 32 or ord(c) == 127 for c in name)):
            raise ValueError("Provide a valid receiver name.")
        self._prune()
        if (len(self.tickets) >= MAX_TICKETS
                or sum(row["session_key"] == session_key for row in self.tickets.values()) >= 8):
            raise web.HTTPTooManyRequests(text="Too many pending receiver connections. Try again shortly.")
        connection = self.connections.get(browser_ref)
        if connection and connection.connected:
            raise web.HTTPConflict(text="This receiver is already open in another page.")
        value, generation = secrets.token_urlsafe(32), secrets.token_hex(16)
        # A client may create this non-secret correlation nonce before its audio
        # gesture so SDK construction/resume need not wait for a network round
        # trip. Admission still binds it to the authenticated one-use ticket.
        marker = body.get("connection_marker", "el-receiver/2." + secrets.token_hex(16))
        if (not isinstance(marker, str) or not re.fullmatch(r"el-receiver/2\.[0-9a-f]{32}", marker)
                or any(row.get("last_marker") == marker for row in self.mappings.values())
                or any(row["marker"] == marker for row in self.tickets.values())
                or any(row.marker == marker for row in self.connections.values())):
            raise ValueError("Provide a fresh receiver connection marker.")
        mapping = self._mapping(browser_ref, receiver_id)
        mapping["last_marker"] = marker
        self.store.set(MAPPING_PREFIX+browser_ref, mapping)
        self.tickets[value] = {"session_key": session_key, "browser_ref": browser_ref,
            "receiver_id": mapping["receiver_id"], "generation": generation,
            "marker": marker, "expires": self._now()+TICKET_SECONDS}
        return web.json_response({"ticket": value, "receiver_id": mapping["receiver_id"],
                                  "generation": generation, "connection_marker": marker})

    async def _send(self, connection, kind, **fields):
        if not connection.ws.closed:
            async with asyncio.timeout(2):
                await connection.ws.send_json({"$receiver": kind, "generation": connection.generation, **fields})

    async def announce(self, player_id, language, cue):
        connection = self._for_player(player_id)
        if not connection or not self.ready(player_id):
            raise MAError("Local receiver unavailable.")
        cue_id = secrets.token_hex(16)
        done = asyncio.get_running_loop().create_future()
        connection.cue_id, connection.cue_done = cue_id, done
        try:
            await self._send(connection, "announcement", cue_id=cue_id, cue=cue, language=language)
            if not await asyncio.wait_for(done, timeout=12):
                raise MAError("Local receiver could not play the announcement.")
        finally:
            connection.cue_id = connection.cue_done = None
            if not done.done() or done.cancelled():
                with suppress(Exception):
                    await self._send(connection, "cancel_announcement", cue_id=cue_id)

    async def prepare_start(self, player_id, plan_id, session_id, attempt_id):
        connection = self._for_player(player_id)
        if not connection or not self.ready(player_id):
            raise MAError("Open the local receiver and enable audio before listening.")
        if connection.permit:
            await self.revoke(player_id, connection.generation, connection.permit["permit_id"])
        permit_id = secrets.token_hex(16)
        connection.permit = {"permit_id": permit_id, "plan_id": plan_id, "session_id": session_id,
            "attempt_id": attempt_id, "rendered": 0.0, "started": self._now(), "acked": False,
            "stream_id": None, "stream_allowed": False, "stream_drained": False}
        prepared = asyncio.get_running_loop().create_future()
        connection.prepared = prepared
        try:
            await self._send(connection, "prepare", permit_id=permit_id, plan_id=plan_id,
                             session_id=session_id, attempt_id=attempt_id)
            async with asyncio.timeout(5):
                await prepared
            if not self.ready(player_id, connection.generation) or not connection.permit:
                raise MAError("The local receiver disconnected before playback could start.")
            connection.permit["acked"] = True
            connection.permit["started"] = self._now()
            return {"generation": connection.generation, "permit_id": permit_id}
        except BaseException as error:
            if connection.permit and connection.permit["permit_id"] == permit_id:
                connection.permit = None
                with suppress(Exception):
                    await self._send(connection, "revoke", permit_id=permit_id)
            if isinstance(error, (TimeoutError, ConnectionError, aiohttp.ClientError)):
                raise MAError("The local receiver did not confirm it was ready. Reconnect and try again.") from None
            raise
        finally:
            if connection.prepared is prepared:
                connection.prepared = None

    def rendered_seconds(self, player_id, generation, permit_id):
        connection = self._for_player(player_id)
        if not connection or not self.ready(player_id, generation):
            return 0.0
        permit = connection.permit
        if not permit or permit["permit_id"] != permit_id or not permit["acked"]:
            return 0.0
        return float(permit["rendered"])

    def drained(self, player_id, generation, permit_id):
        """Report a fresh authorized renderer's completed output tail.

        This is a narrowly scoped EOF hint, not additional listened time and
        not proof of physical audibility. Engine applies its own bounded media
        duration tolerance while retaining the exact rendered-time evidence.
        """
        connection = self._for_player(player_id)
        if not connection or not self.ready(player_id, generation):
            return False
        permit = connection.permit
        return bool(permit and permit["permit_id"] == permit_id and permit["acked"]
                    and permit["stream_allowed"] and permit["stream_drained"])

    async def revoke(self, player_id, generation, permit_id):
        connection = self._for_player(player_id)
        if not connection or connection.generation != generation:
            return
        permit = connection.permit
        if not permit or permit["permit_id"] != permit_id:
            return
        self._cancel_stream_check(connection)
        connection.permit = None
        if connection.prepared and not connection.prepared.done():
            connection.prepared.set_exception(MAError("The receiver start was cancelled."))
        with suppress(Exception):
            await self._send(connection, "revoke", permit_id=permit_id)

    def _lose(self, connection, reason):
        if not connection.connected:
            return
        connection.connected = False
        if connection.cue_done and not connection.cue_done.done():
            connection.cue_done.set_result(False)
        connection.audio_running = False
        self._cancel_stream_check(connection)
        connection.permit = None
        if connection.prepared and not connection.prepared.done():
            connection.prepared.set_exception(MAError("The local receiver disconnected."))
        if not connection.loss_reported and connection.player_id:
            connection.loss_reported = True
            self._spawn(self.engine.managed_output_lost(connection.player_id, connection.generation, reason))
        log_event("receiver.disconnected", source="receiver", reason=reason,
                  generation=connection.generation)

    @staticmethod
    def _cancel_stream_check(connection):
        task = connection.stream_check_task
        connection.stream_check_task = None
        connection.stream_check_key = None
        if task and not task.done() and task is not asyncio.current_task():
            task.cancel()

    def _schedule_stream_check(self, connection, body):
        """Keep SDK time/protocol traffic moving while Engine owns its lock.

        A stream/start can arrive inside MA's play_index request. Awaiting its
        authorization on the forwarding task would deadlock prepare/start and
        stop clock synchronization. Hold at most one independently bounded
        check, and fence its eventual result against the exact lease/permit.
        """
        stream_id = body.get("stream_id")
        if type(stream_id) is not int or not 0 <= stream_id < 2**32:
            raise ValueError("Provide a valid receiver stream reference.")
        permit = connection.permit
        if not permit or body.get("permit_id") != permit["permit_id"] or not permit["acked"]:
            # A stale stream cannot obtain a permit or disturb a newer stream.
            return
        key = (connection.generation, permit["permit_id"], stream_id)
        if connection.stream_check_key == key and connection.stream_check_task:
            return
        self._cancel_stream_check(connection)
        permit["stream_id"], permit["stream_allowed"] = stream_id, False
        permit["stream_drained"] = False
        connection.stream_check_key = key

        async def check():
            allowed = False
            try:
                async with asyncio.timeout(5):
                    allowed = bool(await self.engine.managed_stream_authorized(
                        connection.player_id, connection.generation, permit["permit_id"]))
            except asyncio.CancelledError:
                raise
            except Exception:
                allowed = False
            current = (self.connections.get(connection.browser_ref) is connection
                and connection.connected and connection.permit is permit
                and connection.stream_check_key == key
                and self.ready(connection.player_id, connection.generation))
            if not current:
                return
            permit["stream_allowed"] = allowed
            await self._send(connection, "stream_allowed", permit_id=permit["permit_id"],
                             stream_id=stream_id, allowed=allowed)
            if not allowed and connection.permit is permit:
                # Keep the transport available for an explicit retry, but never
                # let a foreign/replaced queue keep an earlier render permit.
                await self.revoke(connection.player_id, connection.generation, permit["permit_id"])

        task = self._spawn(check())
        connection.stream_check_task = task
        def finished(done):
            if connection.stream_check_task is done:
                connection.stream_check_task = None
        task.add_done_callback(finished)

    def session_revoked(self, session_key):
        for token, row in list(self.tickets.items()):
            if row["session_key"] == session_key:
                self.tickets.pop(token, None)
        for flow, row in list(self.flows.items()):
            if row["session_key"] == session_key:
                self.flows.pop(flow, None)
        for connection in list(self.connections.values()):
            if connection.session_key == session_key:
                self._lose(connection, "session_revoked")
                self._spawn(connection.ws.close(code=1008, message=b"Sign in again"))

    async def _control(self, connection, body):
        if body.get("generation") != connection.generation:
            return
        kind = body.get("$receiver")
        fields = {"announcement_done": {"$receiver", "generation", "cue_id", "ok"},
                  "prepared": {"$receiver", "generation", "permit_id"},
                  "stream_check": {"$receiver", "generation", "permit_id", "stream_id"},
                  "telemetry": {"$receiver", "generation", "permit_id", "audio_state", "rendered_seconds", "stream_drained"},
                  "disconnect": {"$receiver", "generation"}}
        if not isinstance(kind, str) or kind not in fields or set(body)-fields[kind]:
            raise ValueError("Invalid receiver control frame.")
        if kind == "announcement_done":
            if (body.get("cue_id") == connection.cue_id and connection.cue_done
                    and not connection.cue_done.done()):
                connection.cue_done.set_result(body.get("ok") is True)
        elif kind == "prepared":
            permit = connection.permit
            if (permit and body.get("permit_id") == permit["permit_id"]
                    and connection.prepared and not connection.prepared.done()):
                connection.prepared.set_result(True)
        elif kind == "stream_check":
            self._schedule_stream_check(connection, body)
        elif kind == "telemetry":
            state = body.get("audio_state")
            if state not in {"running", "suspended", "interrupted", "closed"}:
                raise ValueError("Invalid receiver audio state.")
            stream_drained = body.get("stream_drained", False)
            if type(stream_drained) is not bool:
                raise ValueError("Invalid receiver stream completion evidence.")
            connection.last_seen = self._now()
            connection.audio_running = state == "running"
            if not connection.audio_running:
                self._lose(connection, "audio_suspended")
                await connection.ws.close(code=1000, message=b"Enable audio to reconnect")
                return
            permit = connection.permit
            if (permit and permit["acked"] and permit["stream_allowed"]
                    and body.get("permit_id") == permit["permit_id"]):
                rendered = body.get("rendered_seconds")
                if type(rendered) not in {int, float} or not math.isfinite(rendered) or rendered < 0:
                    raise ValueError("Invalid receiver rendering evidence.")
                # Honest client evidence is derived from scheduled source overlap
                # with its AudioContext clock, never chunks merely submitted. A
                # clock/rate bound also prevents implausible jumps or stale replay.
                cap = max(0.0, self._now()-permit["started"]+0.25)
                permit["rendered"] = max(permit["rendered"], min(float(rendered), cap))
                permit["stream_drained"] = stream_drained
            self.auth.session_identity(connection.session_key, touch=True)
            await self._send(connection, "alive")
        elif kind == "disconnect":
            self._lose(connection, "explicit_disconnect")
            await connection.ws.close()
        else:
            raise ValueError("Unknown receiver control frame.")

    async def _verify(self, connection):
        for _ in range(80):
            await asyncio.sleep(.125)
            if not connection.connected:
                return
            try:
                player = await self.ma.player(connection.receiver_id)
            except MAError:
                continue
            info = player.get("device_info") or {}
            if (player.get("player_id") != connection.receiver_id
                    or str(player.get("provider", "")).split("--", 1)[0] != "sendspin"
                    or not player.get("available") or not player.get("enabled", True)
                    or player.get("type") != "player" or info.get("software_version") != connection.marker):
                continue
            # MA 2.10.9 exposes this SDK identity as its own queue player. Prove
            # the current relation rather than treating a display name as an ID.
            queue = await self.ma.queue(connection.receiver_id)
            if (not isinstance(queue, dict) or queue.get("queue_id") != connection.receiver_id
                    or not queue.get("available", True)):
                continue
            mapping = self.mappings[connection.browser_ref]
            previous = mapping.get("player_id")
            if previous and previous != connection.receiver_id:
                raise ValueError("The receiver mapping changed. Select this device again.")
            mapping.update(player_id=connection.receiver_id, name=str(player.get("display_name")
                           or player.get("name") or "Local receiver")[:128], verified=True,
                           last_verified_marker=connection.marker)
            self.store.set(MAPPING_PREFIX+connection.browser_ref, mapping)
            connection.player_id = connection.receiver_id
            connection.verified = True
            await self._send(connection, "verified", player_id=connection.player_id,
                             name=mapping["name"], ready=self.ready(connection.player_id))
            log_event("receiver.verified", source="receiver", generation=connection.generation)
            return
        raise MAError("Music Assistant did not verify this local receiver.")

    async def transport(self, request):
        session_key = self._session(request)
        if not self.auth.accepts_origin(request):
            raise web.HTTPForbidden(text="The receiver connection could not be verified.")
        if self._closed:
            raise web.HTTPServiceUnavailable(text="The receiver service is stopping.")
        if len(self.connections) >= MAX_CONNECTIONS:
            raise web.HTTPTooManyRequests(text="Too many receiver connections.")
        browser = web.WebSocketResponse(heartbeat=2, max_msg_size=2**20)
        await browser.prepare(request)
        connection = None
        try:
            admission = await browser.receive_json(timeout=5)
            if not isinstance(admission, dict) or admission.get("$receiver") != "admit":
                raise ValueError("Expected a receiver admission ticket.")
            self._prune()
            token = admission.get("ticket")
            record = self.tickets.pop(token, None) if isinstance(token, str) else None
            if (not record or record["session_key"] != session_key
                    or record["browser_ref"] != admission.get("browser_ref")
                    or self.auth.session_identity(session_key) is None):
                raise ValueError("The receiver ticket is invalid or expired.")
            ref = record["browser_ref"]
            if self.connections.get(ref) and self.connections[ref].connected:
                raise ValueError("This receiver is already open in another page.")
            connection = _Connection(ref, record["receiver_id"], record["generation"],
                record["marker"], session_key, browser, self._now())
            # Reserve before any MA await: duplicate admissions cannot both win.
            self.connections[ref] = connection
            await self._send(connection, "admitted", receiver_id=connection.receiver_id,
                             connection_marker=connection.marker)
            first = await browser.receive(timeout=5)
            if first.type != aiohttp.WSMsgType.TEXT or len(first.data) > 16384:
                raise ValueError("Expected the receiver identity handshake.")
            init = json.loads(first.data)
            payload = init.get("payload", {})
            if (init.get("type") != "client/init" or not isinstance(payload, dict)
                    or payload.get("client_id") != connection.receiver_id
                    or type(payload.get("version")) is not int or payload.get("version") != 1):
                raise ValueError("The receiver protocol identity could not be verified.")
            try:
                previous = await self.ma.player(connection.receiver_id)
            except MAError:
                previous = None
            if previous and previous.get("available"):
                if not self._can_reconnect_owned_player(connection, previous):
                    raise ValueError("This receiver is already connected to Music Assistant.")
                log_event("receiver.reconnect_admitted", source="receiver",
                          generation=connection.generation)
            upstream = await self.ma.open_receiver_transport(client_id=connection.receiver_id)
            connection.upstream = upstream
            await upstream.send_str(first.data)

            async def browser_to_ma():
                async for message in browser:
                    if message.type == aiohttp.WSMsgType.TEXT:
                        if len(message.data) > 65536:
                            raise ValueError("Receiver text frame exceeds its limit.")
                        body = json.loads(message.data)
                        if not isinstance(body, dict):
                            raise ValueError("Expected a receiver protocol object.")
                        if "$receiver" in body:
                            await self._control(connection, body)
                        else:
                            if body.get("type") in {"client/init", "auth"}:
                                raise ValueError("The receiver handshake cannot be replaced.")
                            # Older transports expose hello as text; encrypted
                            # current SDK hellos are proved by the exact marker
                            # on MA's authenticated registration in _verify.
                            if (body.get("type") == "client/hello"
                                    and (body.get("payload", {}).get("device_info") or {}).get("software_version") != connection.marker):
                                raise ValueError("The receiver connection marker did not match.")
                            await upstream.send_str(message.data)
                    elif message.type == aiohttp.WSMsgType.BINARY:
                        await upstream.send_bytes(message.data)
                    elif message.type == aiohttp.WSMsgType.ERROR:
                        break

            async def ma_to_browser():
                async for message in upstream:
                    if message.type == aiohttp.WSMsgType.TEXT:
                        # The reserved application namespace can never arrive
                        # from protocol transport and masquerade as local control.
                        body = json.loads(message.data)
                        if isinstance(body, dict) and "$receiver" in body:
                            raise ValueError("Invalid upstream protocol namespace.")
                        await browser.send_str(message.data)
                    elif message.type == aiohttp.WSMsgType.BINARY:
                        await browser.send_bytes(message.data)
                    elif message.type == aiohttp.WSMsgType.ERROR:
                        break

            forwarding = [asyncio.create_task(browser_to_ma()), asyncio.create_task(ma_to_browser())]
            verification = asyncio.create_task(self._verify(connection))
            connection.tasks = [*forwarding, verification]
            while forwarding:
                done, _ = await asyncio.wait(connection.tasks, return_when=asyncio.FIRST_COMPLETED)
                if verification in done:
                    verification.result()
                    connection.tasks.remove(verification)
                if any(task in done for task in forwarding):
                    for task in done:
                        task.result()
                    break
        except asyncio.CancelledError:
            raise
        except Exception as error:
            reason_code = _rejection_reason(error)
            log_event("receiver.connection_rejected", source="receiver", level="WARNING",
                      error_type=type(error).__name__, reason_code=reason_code)
            if connection:
                # Revoke eligibility before sending an error or waiting for a
                # WebSocket close handshake; neither network operation is proof
                # that rendering/accounting has already stopped.
                self._lose(connection, "protocol_rejected")
                with suppress(Exception):
                    await self._send(connection, "error", reason_code=reason_code,
                                     message="The receiver could not connect. Reopen it and try again.")
            await browser.close(code=1008, message=b"Receiver connection rejected")
        finally:
            if connection:
                self._lose(connection, "transport_lost")
                for task in connection.tasks:
                    task.cancel()
                await asyncio.gather(*connection.tasks, return_exceptions=True)
                if connection.upstream:
                    await connection.upstream.close()
                if self.connections.get(connection.browser_ref) is connection:
                    self.connections.pop(connection.browser_ref, None)
            await browser.close()
        return browser

    async def monitor(self):
        while True:
            self._prune()
            for connection in list(self.connections.values()):
                if not connection.connected:
                    continue
                reason = None
                if self.auth.session_identity(connection.session_key) is None:
                    reason = "session_expired"
                elif (self._now()-connection.last_seen > LEASE_SECONDS
                      and (not connection.verified or connection.permit is not None)):
                    # Hidden browsers may delay idle JS timers while their
                    # authenticated WebSocket remains healthy. Keep that idle
                    # transport; native WS heartbeat detects actual transport
                    # loss. ready() still requires fresh audio telemetry, and a
                    # prepared/active render permit always keeps this strict
                    # lease so delayed evidence cannot authorize or earn time.
                    reason = "lease_expired"
                if reason:
                    self._lose(connection, reason)
                    self._spawn(connection.ws.close(code=1008, message=b"Receiver lease expired"))
            await asyncio.sleep(.5)

    def start(self):
        if self._monitor_task is None:
            self._monitor_task = asyncio.create_task(self.monitor(), name="receiver-leases")
            def completed(task):
                if task.cancelled() or task.exception() is None:
                    return
                log_event("receiver.monitor_failed", source="receiver", level="ERROR",
                          error_type=type(task.exception()).__name__)
                self._closed = True
                for connection in list(self.connections.values()):
                    self._lose(connection, "monitor_failed")
                    self._spawn(connection.ws.close(code=1011, message=b"Receiver unavailable"))
            self._monitor_task.add_done_callback(completed)

    async def close(self):
        self._closed = True
        if self._monitor_task:
            self._monitor_task.cancel()
            await asyncio.gather(self._monitor_task, return_exceptions=True)
        connections = list(self.connections.values())
        for connection in connections:
            self._lose(connection, "service_shutdown")
        await asyncio.gather(*(connection.ws.close() for connection in connections), return_exceptions=True)
        if self._tasks:
            done, pending = await asyncio.wait(list(self._tasks), timeout=8)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    def setup_routes(self, app):
        app.router.add_get("/api/receivers/current", self.current)
        app.router.add_post("/api/receivers/launch", self.launch)
        app.router.add_get("/api/receivers/launch/{flow}", self.launch_status)
        app.router.add_post("/api/receivers/ticket", self.ticket)
        app.router.add_get("/api/receivers/transport", self.transport)
