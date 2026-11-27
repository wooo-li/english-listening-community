"""Isolated receiver experiment. Never loads the deployed listening database.

Run with a private JSON config and a fresh private state directory. All writes
to MA are restricted to this process's verified PoC receiver IDs. No MQTT or
production listening-service APIs are used.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import time
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from listening.auth import HAAuth, AUTH_REQUEST, COOKIE_NAME
from listening.app import errors
from listening.engine import Engine
from listening.ma import MusicAssistant, MAError
from listening.store import Store
from lifecycle import ReceiverLifecycleGuard, ReceiverRecoveryPending


class RestrictedMA(MusicAssistant):
    def __init__(self, *args):
        super().__init__(*args)
        self.allowed = set()
        self.mutations = []

    async def call(self, command, args=None):
        args = args or {}
        reads = {"players/all", "players/get", "player_queues/get", "player_queues/items",
                 "music/playlists/library_items", "music/playlists/playlist_tracks"}
        if command not in reads:
            target = args.get("queue_id", args.get("player_id"))
            if target not in self.allowed or not command.startswith(("player_queues/", "players/cmd/")):
                raise MAError("PoC refused a write outside its verified receiver.")
            self.mutations.append({"command": command, "player_id": target, "at": time.time()})
        return await super().call(command, args)


async def make_app(config, state_dir):
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    store = Store(state_dir / "poc.sqlite3")
    http = aiohttp.ClientSession(trust_env=False)
    ma = RestrictedMA(config["ma_url"], config["ma_token"], http)
    engine = Engine(store, ma, "unbound-poc-receiver", config.get("timezone", "UTC"))
    guard = ReceiverLifecycleGuard(engine)
    auth = HAAuth(store, http, config["ha_url"], config["public_url"])
    app = web.Application(middlewares=[errors, auth.middleware], client_max_size=16384)
    app["engine"], app["ma"], app["guard"] = engine, ma, guard
    tickets, receivers, transports = {}, {}, {}
    receiver_ops = asyncio.Lock()
    origin = config["public_url"].rstrip("/")
    sdk_dir = Path(__file__).parent
    shutting_down = False

    def log(event, **fields):
        with (state_dir / "events.jsonl").open("a") as output:
            output.write(json.dumps({"event": event, "at": time.time(), **fields}) + "\n")

    # Seed a test browser cookie from a pre-existing HA grant. The grant remains
    # server-side; the cookie is injected by the local test runner, never a URL.
    if config.get("qa_tokens"):
        token = config["qa_tokens"]
        sid = secrets.token_urlsafe(32)
        now = time.time()
        store.set("auth/session:" + hashlib.sha256(sid.encode()).hexdigest(), {
            "access_token": token["access_token"], "refresh_token": token["refresh_token"],
            "expires_at": token.get("expires", 0) / 1000,
            "created": now, "last_seen": now, "last_validated": 0,
        })
        (state_dir / "browser-auth.json").write_text(json.dumps({
            "name": COOKIE_NAME, "value": sid, "url": origin,
            "httpOnly": True, "sameSite": "Lax", "secure": origin.startswith("https:"),
        }))

    def receiver_for(body):
        rid = body.get("receiver_id")
        value = receivers.get(rid)
        if not value or not value.get("connected") or rid not in transports:
            raise ValueError("Connect the receiver first.")
        if body.get("generation") != value.get("generation"):
            raise ValueError("Stale receiver connection.")
        if body.get("connection_marker") != value.get("marker"):
            raise ValueError("This page does not own the receiver connection.")
        return rid, value

    async def index(request):
        return web.FileResponse(sdk_dir / "receiver.html")

    async def bundle(request):
        return web.FileResponse(sdk_dir / "dist/receiver.js")

    async def ticket(request):
        if request[AUTH_REQUEST].get("method") != "cookie":
            raise web.HTTPForbidden(text="A browser session is required.")
        value = secrets.token_urlsafe(32)
        tickets[value] = (request[AUTH_REQUEST]["session_key"], time.monotonic() + 20)
        return web.json_response({"ticket": value})

    async def state(request):
        rid = request.query.get("receiver_id")
        receiver = receivers.get(rid, {})
        if request.query.get("connection_marker") != receiver.get("marker"):
            receiver = {"error": "This page has no current receiver connection."}
        result = {k: receiver.get(k) for k in ("verified", "generation", "player_id", "name", "connected", "error")}
        result["render_allowed"] = bool(receiver.get("verified") and receiver.get("audio_running")
            and guard.rendering_allowed(rid, receiver.get("generation")))
        result["plan"] = engine.get_plan("plan_1")
        result["mutation_count"] = len(ma.mutations)
        return web.json_response(result)

    async def configure(request):
        body = await request.json()
        rid, receiver = receiver_for(body)
        if not receiver.get("verified"):
            raise ValueError("Receiver identity is not verified.")
        plan = engine.get_plan("plan_1")
        desired = plan["config"]
        desired.update(name="Receiver PoC", player_id=receiver["player_id"],
                       playlist_uri=config["playlist_uri"], track_repeats=2, group_rounds=2, enabled=False)
        for day in desired["days"].values():
            day["minutes"] = 5
        result = await engine.save_plan("plan_1", config=desired, expected_revision=plan["revision"])
        log("bound", receiver_id=rid, player_id=receiver["player_id"], generation=receiver["generation"])
        return web.json_response(result)

    async def command(request):
        body = await request.json()
        async with receiver_ops:
            return await command_locked(body)

    async def command_locked(body):
        rid, receiver = receiver_for(body)
        action = body.get("action")
        if action not in {"play", "pause"}:
            raise ValueError("PoC supports play/resume and pause only.")
        if not receiver.get("verified") or not receiver.get("audio_running") or not guard.is_admitted(rid, receiver["generation"]):
            raise ValueError("Enable audio and verify this receiver first.")
        if engine.get_plan("plan_1")["config"]["player_id"] != receiver["player_id"]:
            raise ValueError("Bind this verified receiver before playing.")
        result = await engine.command("plan_1", action)
        log("command", action=action, session_id=(result.get("session") or {}).get("id"))
        return web.json_response({"plan": result,
            "render_allowed": guard.rendering_allowed(rid, receiver["generation"])})

    async def telemetry(request):
        body = await request.json()
        rid, receiver = receiver_for(body)
        was_allowed = guard.rendering_allowed(rid, receiver["generation"])
        receiver.update(audio_running=body.get("audio_state") == "running", last_seen=time.monotonic(),
                        telemetry={k: body.get(k) for k in ("audio_state", "decoded_frames", "rendered_frames", "dropped_frames")})
        if not receiver["audio_running"] and was_allowed:
            await guard.lost_audio(rid, receiver["generation"])
            receiver["verified"] = False
            log("audio_suspended", receiver_id=rid, generation=receiver["generation"])
        return web.json_response({"ok": True})

    async def disconnect(request):
        body = await request.json()
        rid, receiver = receiver_for(body)
        async with receiver_ops:
            result = await guard.disconnect(rid, receiver["generation"])
        receiver["verified"] = False
        connection = transports.get(rid)
        if connection:
            await connection["browser"].close()
        log("explicit_disconnect", receiver_id=rid, generation=receiver["generation"])
        return web.json_response({"ok": True, "result": result})

    async def transport(request):
        identity = request[AUTH_REQUEST]
        if request.headers.get("Origin") != origin or identity.get("method") != "cookie":
            raise web.HTTPForbidden(text="Receiver WebSocket origin/session rejected.")
        browser = web.WebSocketResponse(heartbeat=1, receive_timeout=6, max_msg_size=2**20)
        await browser.prepare(request)
        upstream = None
        rid, receiver, generation, connection = None, None, None, None
        tasks = []
        try:
            admission = await browser.receive_json(timeout=5)
            record = tickets.pop(admission.get("ticket"), None)
            if not record or record[0] != identity["session_key"] or record[1] < time.monotonic():
                await browser.close(code=1008, message=b"Invalid ticket")
                return browser
            rid = admission.get("receiver_id")
            marker = admission.get("connection_marker")
            if not isinstance(rid, str) or not 32 <= len(rid) <= 80:
                raise ValueError("Invalid receiver identity.")
            if not isinstance(marker, str) or not marker.startswith("receiver-poc/1.") or len(marker) > 100:
                raise ValueError("Invalid connection marker.")
            if rid in transports:
                raise ValueError("This receiver is already connected.")
            # Reserve before awaiting MA; concurrent admissions cannot both win.
            connection = {"browser": browser, "upstream": None, "session_key": identity["session_key"]}
            transports[rid] = connection
            before = await ma.call("players/all", {"return_unavailable": True, "return_disabled": True,
                                                 "return_protocol_players": True})
            if any(p.get("player_id") == rid and p.get("available") for p in before):
                raise ValueError("The receiver identity is already online elsewhere.")
            receiver = {"verified": False, "connected": True, "player_id": None,
                        "audio_running": True, "last_seen": time.monotonic(), "marker": marker}
            receivers[rid] = receiver
            await browser.send_json({"admitted": True})
            first = await browser.receive(timeout=5)
            if first.type != aiohttp.WSMsgType.TEXT or len(first.data) > 4096:
                raise ValueError("Expected the Sendspin identity handshake.")
            init = json.loads(first.data)
            if (init.get("type") != "client/init" or init.get("payload", {}).get("client_id") != rid
                    or init.get("payload", {}).get("version") != 1):
                raise ValueError("Sendspin handshake identity mismatch.")
            upstream = await http.ws_connect(config["sendspin_url"], heartbeat=1, max_msg_size=2**20)
            transports[rid]["upstream"] = upstream
            await upstream.send_str(first.data)
            log("protocol_identity", receiver_id=rid, sdk_version="6.0.0")

            async def relay(source, destination, direction):
                binary_count=0
                async for msg in source:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        with suppress(Exception):
                            log("handshake_frame", direction=direction, message_type=json.loads(msg.data).get("type"))
                        await destination.send_str(msg.data)
                    elif msg.type == aiohttp.WSMsgType.BINARY:
                        binary_count+=1
                        if binary_count<=4:
                            log("encrypted_frame",direction=direction,length=len(msg.data))
                        await destination.send_bytes(msg.data)
                    elif msg.type == aiohttp.WSMsgType.ERROR:
                        break
                log("relay_closed",direction=direction,close_code=source.close_code)

            async def verify():
                nonlocal generation
                for _ in range(100):
                    await asyncio.sleep(.1)
                    try:
                        match = await ma.player(rid)
                    except MAError:
                        continue
                    if not (match.get("player_id") == rid and match.get("available")
                            and match.get("provider") == "sendspin" and match.get("enabled", True)
                            and match.get("type") == "player"
                            and match.get("device_info", {}).get("software_version") == marker):
                        continue
                    ma.allowed.add(rid)
                    async with receiver_ops:
                        generation = await guard.admit(rid, rid)
                    receiver.update(verified=True, generation=generation, player_id=rid,
                                    name=match.get("display_name") or match.get("name"))
                    log("verified", receiver_id=rid, player_id=rid, generation=generation)
                    return
                raise ValueError("MA did not register the authenticated receiver.")

            tasks = [asyncio.create_task(relay(browser, upstream,"client_to_ma")), asyncio.create_task(relay(upstream, browser,"ma_to_client"))]
            verification = asyncio.create_task(verify())
            tasks.append(verification)
            while True:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                if verification in done:
                    verification.result()
                    tasks.remove(verification)
                    if not tasks:
                        break
                if any(task in done for task in tasks):
                    break
        except Exception as exc:
            if receiver is not None:
                receiver["error"] = type(exc).__name__
            log("transport_error", kind=type(exc).__name__, detail=str(exc)[:160])
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError, Exception):
                    await task
            if rid and generation is not None:
                with suppress(Exception):
                    async with receiver_ops:
                        await guard.disconnect(rid, generation)
                    log("transport_lost", receiver_id=rid, generation=generation,
                        plan=engine.get_plan("plan_1"))
            if receiver is not None:
                receiver.update(verified=False, connected=False)
            if upstream:
                await upstream.close()
            await browser.close()
            if rid and transports.get(rid) is connection:
                transports.pop(rid, None)
        return browser

    async def loop():
        while True:
            for rid, receiver in list(receivers.items()):
                if receiver.get("verified") and time.monotonic() - receiver["last_seen"] > 3:
                    async with receiver_ops:
                        await guard.disconnect(rid, receiver["generation"])
                    receiver["verified"] = False
                    if rid in transports:
                        await transports[rid]["browser"].close()
                    log("lease_expired", receiver_id=rid)
            for connection in list(transports.values()):
                if store.get(connection["session_key"]) is None:
                    await connection["browser"].close(code=1008, message=b"Session revoked")
            # A transport-loss handler reconciles ownership under the same lock.
            await engine.tick()
            await asyncio.sleep(.25)

    async def lifetime(app):
        task = asyncio.create_task(loop())
        yield
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        for rid, value in list(receivers.items()):
            if value.get("generation"):
                with suppress(Exception):
                    await guard.disconnect(rid, value["generation"])
        for value in list(transports.values()):
            await value["browser"].close()
        (state_dir / "mutations.json").write_text(json.dumps(ma.mutations))
        await http.close()
        store.close()

    auth.setup_routes(app)
    app.add_routes([web.get("/", index), web.get("/receiver.js", bundle),
        web.get("/api/state", state), web.post("/api/ticket", ticket), web.get("/api/transport", transport),
        web.post("/api/bind", configure), web.post("/api/command", command),
        web.post("/api/telemetry", telemetry), web.post("/api/disconnect", disconnect)])
    app.cleanup_ctx.append(lifetime)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-config", required=True, type=Path)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    config = json.loads(args.private_config.read_text())
    parsed = urlsplit(config["public_url"])
    web.run_app(make_app(config, args.state_dir), host=args.host, port=parsed.port or 80, access_log=None)
