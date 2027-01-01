"""HTTP composition and lifetime management for the listening service."""

from __future__ import annotations

import asyncio
import copy
import os
from pathlib import Path
from contextlib import AsyncExitStack
import json
import logging
import re
import shutil
import time
import uuid

import aiohttp
from aiohttp import web

from cuckoocue.audio_engine import bundled

from . import __version__
from .auth import AUTH_REQUEST, HAAuth
from .local_auth import LocalAuth
from .config import Config
from .engine import ANNOUNCEMENT_DIR, Engine
from .cutover import Cutover
from .plans import default_plan, validate_config
from .estimate import listening_estimate
from .eventlog import log_context, log_event
from .diagnostics import diagnostics_archive
from .imports import Importer, setup_import_routes
from .library import setup_library_routes
from .ma import MAError, MusicAssistant
from .ma_playback import MusicAssistantPlayback
from .messages import describe_message
from .commands import PLAYBACK_ACTIONS, current_track_token, expected_revision, save_options, seek_options, volume_options
from .mqtt_bridge import MQTTBridge
from .receivers import ReceiverRegistry
from . import upgrade
from .releases import release_handler
from .store import Store


LOGGER = logging.getLogger(__name__)
REQUEST_ID_KEY = web.RequestKey("listening_request_id", str) if hasattr(web, "RequestKey") else "listening_request_id"
LOG_ACTION_KEY = web.RequestKey("listening_log_action", str) if hasattr(web, "RequestKey") else "listening_log_action"
LOG_DOMAIN_RESULT_KEY = web.RequestKey("listening_domain_result", bool) if hasattr(web, "RequestKey") else "listening_domain_result"
LOG_DOMAIN_ERROR_KEY = web.RequestKey("listening_domain_error", bool) if hasattr(web, "RequestKey") else "listening_domain_error"


async def _domain_call(request, operation):
    """Known engine entry points emit their own final failure diagnostics."""
    try:
        return await operation
    except Exception:
        request[LOG_DOMAIN_ERROR_KEY] = True
        raise


@web.middleware
async def request_logging(request, handler):
    """Correlate actions without logging request bodies, query strings or polling."""
    supplied = request.headers.get("X-Request-ID", "")
    request_id = supplied if re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", supplied) else uuid.uuid4().hex
    request[REQUEST_ID_KEY] = request_id
    route = getattr(getattr(request.match_info.route, "resource", None), "canonical", "unmatched")
    route_label = route.strip("/").replace("/", ".") or "controls"
    plan_id = request.match_info.get("plan_id", "")
    context = {"request_id": request_id, "source": "http"}
    # These reads are the control page's automatic status polling. Their IDs
    # still correlate diagnostics, but must not disable background error limits.
    if request.method in {"GET", "HEAD"} and route in {"/api/plans", "/api/player", "/api/history"}:
        context["background_poll"] = True
    if re.fullmatch(r"plan_(?:[123]|[0-9a-f]{32})", plan_id):
        context["plan_id"] = plan_id
    mutation = request.method not in {"GET", "HEAD", "OPTIONS"} and route != "/api/plans/{plan_id}/estimate"
    explicit_refresh = route == "/api/players" and bool(supplied)
    started = time.perf_counter()
    response = None
    with log_context(**context):
        if mutation and not route.startswith("/auth/"):
            log_event("http.action_requested", level="DEBUG", method=request.method, route=route_label)
        try:
            response = await handler(request)
            return response
        except web.HTTPException as error:
            response = error
            raise
        finally:
            if response is not None:
                response.headers["X-Request-ID"] = request_id
            status = response.status if response is not None else 500
            if context.get("background_poll") and status < 400:
                elapsed = time.perf_counter() - started
                if elapsed >= 3:
                    log_event("http.slow_poll", level="WARNING", route=route_label,
                              elapsed_ms=round(elapsed * 1000, 2), http_status=status,
                              throttle_key=route_label, throttle_seconds=30)
            if mutation or explicit_refresh or status >= 500:
                failed = status >= 400
                interactive = bool(request.get(AUTH_REQUEST)) and (mutation or explicit_refresh)
                # A domain event already records a successful plan action. Keep
                # the transport details available at DEBUG without a second
                # ordinary history entry. Never suppress a user's final failure
                # merely because another request failed in the same way.
                level = "WARNING" if failed else "DEBUG" if request.get(LOG_DOMAIN_RESULT_KEY) else "INFO"
                throttle = failed and not interactive
                log_event("http.action_result" if mutation or explicit_refresh else "http.read_failed",
                          level=level, method=request.method, route=route_label,
                          action=request.get(LOG_ACTION_KEY), http_status=status,
                          outcome="failed" if failed else "accepted", elapsed_ms=round((time.perf_counter()-started)*1000, 2),
                          throttle_key=f"http:{request.method}:{route}:{plan_id}:{status}" if throttle else None,
                          throttle_seconds=60 if throttle else 0)


@web.middleware
async def errors(request, handler):
    try:
        response = await handler(request)
    except web.HTTPException as error:
        if error.status >= 400 and request.path.startswith("/api/") and error.content_type != "application/json":
            error.text = json.dumps({"error": error.reason,
                                     "error_message": describe_message(error.text or error.reason)})
            error.content_type = "application/json"
        _add_error_message(error)
        error.headers["Cache-Control"] = "no-store"
        error.headers["Referrer-Policy"] = "no-referrer"
        error.headers["X-Content-Type-Options"] = "nosniff"
        raise
    except (ValueError, MAError) as error:
        response = web.json_response({"error": str(error)}, status=400)
    except Exception as error:
        route = getattr(getattr(request.match_info.route, "resource", None), "canonical", "unmatched")
        interactive = bool(request.get(AUTH_REQUEST)) and request.method not in {"GET", "HEAD", "OPTIONS"}
        if not request.get(LOG_DOMAIN_ERROR_KEY):
            log_event("http.unexpected_error", level="ERROR", error=error, error_type=type(error).__name__,
                      route=route.strip("/").replace("/", ".") or "controls",
                      throttle_key=None if interactive else f"http.unexpected:{route}:{type(error).__name__}",
                      throttle_seconds=0 if interactive else 60)
        response = web.json_response(
            {"error": "The request could not be completed. Please try again."}, status=500
        )
    _add_error_message(response)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _add_error_message(response):
    """Enrich JSON failures at the HTTP boundary, including auth/import routes."""
    if response.status < 400 or response.content_type != "application/json":
        return
    try:
        body = json.loads(response.text)
    except (TypeError, ValueError, UnicodeError):
        return
    if isinstance(body, dict) and isinstance(body.get("error"), str):
        body.setdefault("error_message", describe_message(body["error"]))
        response.text = json.dumps(body, ensure_ascii=False)



def present(state):
    """Keep presentation descriptors independent of MQTT transport."""
    if not isinstance(state, dict) or "config" not in state:
        return state
    payload = copy.deepcopy(state)
    payload["status_message"] = describe_message(state.get("status") or "Ready")
    payload["error_message"] = describe_message(state.get("error"))
    payload["message_label"] = state.get("status") or "Ready"
    payload["message"] = describe_message(payload["message_label"])
    return payload


def check_system_audio():
    """Validate the container's actual playback tools without opening a household."""
    from cuckoocue.audio_engine.mp3 import DecodeError, MP3, RATE

    for tool in bundled.TOOLS:
        if not shutil.which(tool):
            raise ValueError(f"Missing {tool}. Reinstall the official CuckooCue Server image.")
    try:
        sample = MP3(ANNOUNCEMENT_DIR / "en-start.mp3", probe_timeout=3, decode_timeout=3)
        if not any(sample.decode(RATE, 4096)):
            raise DecodeError("Silent sample")
    except (DecodeError, OSError, ValueError):
        raise ValueError("FFmpeg/FFprobe audio check failed. Reinstall the official CuckooCue Server image.") from None


async def create_app(config: Config, *, background=True, on_scheduler_failure=None):
    config.validate()
    config.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    store = Store(config.data_dir / "listening.sqlite3")
    try:
        local_auth = (LocalAuth(store, config.public_url, family_address=os.getenv("EL_FAMILY_ADDRESS"))
                      if config.auth_mode == "local" else None)
    except Exception:
        store.close()
        raise
    session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=35), trust_env=False)
    ma = MusicAssistant(config.ma_url, config.ma_token, session,
                        announcement_base_url=config.announcement_origin(os.getenv("EL_FAMILY_ADDRESS")))
    ma.host_speaker_file = config.data_dir / "host-speaker.json"
    engine = Engine(store, player_id=config.player_id, timezone=config.timezone,
                    plan_management=local_auth is not None, playback=MusicAssistantPlayback(ma))
    importer = Importer(config.audio_root, config.data_dir / "uploads", ma, config.provider_id, store, native=config.native)
    auth = local_auth or HAAuth(store, session, config.ha_url, config.public_url)
    receivers = ReceiverRegistry(store, ma, engine, local_auth) if local_auth else None
    if receivers:
        engine.managed_outputs = receivers
    bridge = MQTTBridge(engine, config.mqtt, config.public_url + "/") if config.mqtt else None
    middleware = [request_logging, errors, auth.middleware]
    if local_auth:
        engine.cutover = Cutover(store)
        middleware.insert(2, web.middleware(upgrade.protect_cutover))
    app = web.Application(middlewares=middleware, client_max_size=1024**3)
    app["ha_url"] = config.ha_url
    app["public_url"] = config.public_url
    app["store"], app["engine"], app["ma"] = store, engine, ma
    app["importer"], app["auth"], app["bridge"] = importer, auth, bridge
    app["session"] = session
    app["receivers"] = receivers
    app["catalog"] = store.get("catalog", [])

    duration_cache = {}

    async def refresh_catalog():
        catalog = await ma.catalog()
        duration_cache.clear()
        app["catalog"] = catalog
        store.set("catalog", catalog)
        if bridge:
            bridge.set_catalog(catalog)
        return catalog

    importer.on_catalog_change = refresh_catalog
    app["refresh_catalog"] = refresh_catalog

    scheduler = None

    async def health(request):
        if background and (scheduler is None or scheduler.done() or not engine.scheduler_ready()):
            return web.json_response({"status": "scheduler_unavailable", "version": __version__}, status=503)
        result = {"status": "ok", "version": __version__}
        if engine.audio is not None:
            result["audio_engine"] = True
        if config.native and bundled.available():
            result["audio_runtime"] = bundled.VERSION
        if config.native and os.environ.get("CC_NATIVE_INSTANCE"):
            result["instance"] = os.environ["CC_NATIVE_INSTANCE"]
            updates = request.app.get("native_updates")
            if getattr(updates, "paired", False) and updates.available():
                result["updater"] = __version__
        return web.json_response(result)

    async def plans(request):
        states = engine.states()
        if request.query.get("scope") == "managed":
            states = [state for state in states if state.get("archived") or state["config"].get("playlist_uri")
                      or state["dirty"] or state["config"] != default_plan(state["id"], config.player_id)
                      or state.get("session") or state["progress"]["track_count"]]
        return web.json_response([present(state) for state in states])

    async def create_plan(request):
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid plan settings.")
        return web.json_response(present(await engine.create_plan(body.get("id"), body.get("config"), body.get("source_id"))), status=201)

    async def lifecycle(request):
        body = await request.json()
        revision = expected_revision(body)
        plan_id = request.match_info["plan_id"]
        if request.path.endswith("/schedule"):
            state = await engine.set_schedule(plan_id, body.get("enabled"), revision, resume_on=body.get("resume_on"))
        else:
            state = await engine.cancel_plan(plan_id, revision)
        return web.json_response(present(state))

    async def history(request):
        return web.json_response(engine.listening_history(request.query.get("end")),
                                 headers={"Cache-Control": "no-store"})

    async def draft(request):
        request[LOG_ACTION_KEY] = "edit_draft"
        body = await request.json()
        if not isinstance(body, dict) or not isinstance(body.get("path"), str) or "value" not in body:
            raise ValueError("Provide a plan setting and value.")
        return web.json_response(present(await engine.update_draft(request.match_info["plan_id"], body["path"], body["value"])))

    async def save(request):
        request[LOG_ACTION_KEY] = "save_plan"
        body = await request.json()
        options = save_options(body)
        result = await _domain_call(request, engine.save_plan(request.match_info["plan_id"], **options))
        request[LOG_DOMAIN_RESULT_KEY] = True
        return web.json_response(present(result))

    async def plan_tracks(request):
        return web.json_response(await engine.plan_tracks(request.match_info["plan_id"]))

    async def command(request):
        body = await request.json()
        if not isinstance(body, dict) or not isinstance(body.get("action"), str):
            raise ValueError("Choose a valid playback action.")
        engine.get_plan(request.match_info["plan_id"])
        action = body["action"]
        request[LOG_ACTION_KEY] = action if action in PLAYBACK_ACTIONS | {"reset", "seek", "skip_track", "select_track", "volume", "discard_draft"} else "invalid"
        if action == "select_track":
            index = body.get("track_index")
            if type(index) is not int or index < 0:
                raise ValueError("Choose a track from this plan.")
            result = await engine.select_track(request.match_info["plan_id"], current_track_token(body), index)
            request[LOG_DOMAIN_RESULT_KEY] = True
            return web.json_response(present(result))
        if action == "skip_track":
            result = await _domain_call(request, engine.skip_track(request.match_info["plan_id"], current_track_token(body)))
            request[LOG_DOMAIN_RESULT_KEY] = True
            return web.json_response(present(result))
        if action == "seek":
            result = await _domain_call(request, engine.seek(request.match_info["plan_id"], **seek_options(body)))
            request[LOG_DOMAIN_RESULT_KEY] = True
            return web.json_response(present(result))
        if action == "volume":
            # A live player operation never enters the plan draft or saved config.
            value, expected = volume_options(body)
            result = await _domain_call(request, engine.set_volume(
                value, plan_id=request.match_info["plan_id"], expected_player_id=expected))
            request[LOG_DOMAIN_RESULT_KEY] = True
            return web.json_response(present(result))
        if action == "discard_draft":
            revision = expected_revision(body)
            result = await engine.discard_draft(request.match_info["plan_id"], expected_revision=revision)
            request[LOG_DOMAIN_RESULT_KEY] = True
            return web.json_response(present(result))
        if action not in PLAYBACK_ACTIONS | {"reset"}:
            raise ValueError("Choose a valid playback action.")
        result = await _domain_call(request, engine.control(request.match_info["plan_id"], action))
        request[LOG_DOMAIN_RESULT_KEY] = True
        return web.json_response(present(result))

    async def player(request):
        return web.json_response(present(await engine.player_state(plan_id=request.query.get("plan_id"))))

    async def players(request):
        request[LOG_ACTION_KEY] = "refresh_players"
        return web.json_response({"players": await engine.player_catalog()})

    duration_lock = asyncio.Lock()

    async def estimate(request):
        plan_id = request.match_info["plan_id"]
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid plan estimate.")
        state, now = engine.estimate_snapshot(plan_id)
        # Only the settings that affect an estimate need to be valid in a draft.
        preview = {**state["config"], "name": "Estimate", "player_id": "estimate"}
        for key in ("playlist_uri", "days", "enabled", "track_repeats", "group_rounds"):
            if key in body:
                preview[key] = body[key]
        if not preview["playlist_uri"]:
            return web.json_response({"reason": "no_playlist"})
        try:
            preview = validate_config(preview)
        except ValueError:
            return web.json_response({"reason": "invalid"})
        uri = preview["playlist_uri"]
        async with duration_lock:
            cached = duration_cache.get(uri)
            if cached is None or time.monotonic() - cached[0] >= 60:
                tracks = await importer.media.tracks(uri)
                if len(duration_cache) >= 32 and uri not in duration_cache:
                    del duration_cache[next(iter(duration_cache))]
                duration_cache[uri] = time.monotonic(), tracks
            else:
                tracks = cached[1]
        reset = uri != state["config"]["playlist_uri"] or body.get("reset") is True
        return web.json_response(listening_estimate(preview, state, tracks, now, reset=reset))

    async def context(request):
        return web.json_response({"ha_url": config.ha_url if config.auth_mode == "ha" else "",
            "public_url": config.public_url, "auth_mode": config.auth_mode,
            "control_url": "/" if config.auth_mode == "local" else config.ha_url,
            "library_url": "/library" if config.auth_mode == "local" else "/",
            "web_receiver_enabled": receivers is not None,
            "plan_defaults": default_plan("plan_new", config.player_id) if local_auth else None,
            "timezone": config.timezone})

    export_lock = asyncio.Lock()
    last_export = 0.0

    async def diagnostics(request):
        nonlocal last_export
        request[LOG_ACTION_KEY] = "export_diagnostics"
        if export_lock.locked() or time.monotonic()-last_export < 5:
            raise web.HTTPTooManyRequests(text="Please wait a few seconds before exporting again.", headers={"Retry-After": "5"})
        async with export_lock:
            last_export = time.monotonic()
            engine.export_playback_trace()
            snapshot = engine.states()
            archive, metadata = await asyncio.to_thread(diagnostics_archive, config, snapshot)
        log_event("diagnostics.exported", **metadata)
        request[LOG_DOMAIN_RESULT_KEY] = True
        return web.Response(body=archive, content_type="application/zip", headers={
            "Content-Disposition": 'attachment; filename="english-listening-diagnostics.zip"',
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    if local_auth:
        app.add_routes([web.post("/api/plans", create_plan), web.post("/api/plans/{plan_id}/cancel", lifecycle),
                        web.post("/api/plans/{plan_id}/schedule", lifecycle)])
    app.add_routes([
        web.get("/health", health), web.get("/api/context", context),
        web.get("/api/plans", plans), web.get("/api/player", player), web.get("/api/players", players),
        web.get("/api/history", history),
        web.get("/api/plans/{plan_id}/tracks", plan_tracks),
        web.post("/api/plans/{plan_id}/estimate", estimate),
        web.post("/api/plans/{plan_id}/draft", draft),
        web.post("/api/plans/{plan_id}/save", save), web.post("/api/plans/{plan_id}/command", command),
        web.post("/api/diagnostics/export", diagnostics),
    ])
    auth.setup_routes(app)
    if receivers:
        receivers.setup_routes(app)
    setup_import_routes(app, importer, page_path="/library" if config.auth_mode == "local" else "/")
    if config.auth_mode == "local":
        if config.native:
            @web.middleware
            async def local_setup(request, handler):
                if request.path == "/auth/setup" and request.remote not in {"127.0.0.1", "::1"}:
                    raise web.HTTPForbidden()
                return await handler(request)

            app.middlewares.insert(0, local_setup)

            async def connectivity(request):
                return web.json_response(await ma.connectivity())

            app.router.add_get("/api/native/connectivity", connectivity)
        setup_library_routes(app)
        from .audio_stream import PREFIX
        from .virtual_audio import VirtualAudio
        engine.audio = VirtualAudio(app["library"].uploaded_path, lambda: ma.announcement_base_url,
                                    ANNOUNCEMENT_DIR, ma.playlist_tracks)
        ma.audio_engine = True
        app.router.add_get(PREFIX + "{token}.wav", engine.audio.streams.serve)
        local_auth.public_paths += (PREFIX,)
        updates = getattr(config, "native_updates", None) if config.native else None
        if config.native:
            updates = updates or upgrade.NoNativeChannel()
            app["native_updates"] = updates
        check_release = updates.latest if updates else release_handler()
        app.router.add_get("/api/releases/latest", check_release)
        app.router.add_post("/api/releases/latest", check_release)
        app.router.add_get("/api/upgrade", upgrade.status)
        app.router.add_post("/api/upgrade", upgrade.start)
    if config.auth_mode == "local":
        async def controls(request):
            return web.FileResponse(Path(__file__).parent / "static" / "control.html")
        app.router.add_get("/", controls)
        async def receiver_page(request):
            return web.FileResponse(Path(__file__).parent / "static" / "receiver.html")
        app.router.add_get("/receiver", receiver_page)
        # A fixed asset directory contains no configuration, secrets or uploads.
        app.router.add_static("/static/", Path(__file__).parent / "static", show_index=False)
    elif ANNOUNCEMENT_DIR.is_dir():
        app.router.add_static("/static/announcements/", ANNOUNCEMENT_DIR)

    async def catalog_loop():
        while True:
            try:
                await refresh_catalog()
            except Exception as error:
                log_event("catalog.refresh_failed", level="WARNING", throttle_key="catalog.refresh_failed",
                          throttle_seconds=60, error_type=type(error).__name__, error=str(error))
            await asyncio.sleep(60)

    async def watch_family(probe):
        # The launcher supplies address discovery. Keep the same scheduler and
        # re-evaluate both the browser origin and remote MA callback on wake.
        while True:
            try:
                address = await asyncio.to_thread(probe)
                auth.family_origin = LocalAuth.household_origin(config.public_url, address)
                ma.announcement_base_url = config.announcement_origin(address)
            except (ValueError, OSError, RuntimeError):
                auth.family_origin = None
                ma.announcement_base_url = config.announcement_origin()
            await asyncio.sleep(30)

    shutting_down = False

    async def mark_shutdown(application):
        nonlocal shutting_down
        shutting_down = True

    app.on_shutdown.append(mark_shutdown)

    async def lifetime(application):
        nonlocal scheduler
        stopping = False
        scheduler_fault = False
        tasks = []

        def task_finished(task):
            nonlocal scheduler_fault
            error = None if task.cancelled() else task.exception()
            if stopping or (shutting_down and task.cancelled()):
                return
            reason = type(error).__name__ if error else ("cancelled" if task.cancelled() else "unexpected_exit")
            log_event("service.background_task_failed", level="ERROR", task=task.get_name(),
                      error_type=reason)
            if task is scheduler:
                scheduler_fault = True
                if on_scheduler_failure:
                    on_scheduler_failure()

        if bridge:
            bridge.set_catalog(app["catalog"])
        try:
            if receivers:
                receivers.start()
            log_event("service.started", version=__version__, timezone=config.timezone,
                      auth_mode=config.auth_mode, mqtt_enabled=bool(bridge), background_enabled=background,
                      log_files=config.log_files, log_max_bytes=config.log_max_bytes, log_level=config.log_level)
            if background:
                if bridge:
                    await bridge.start()
                scheduler = asyncio.create_task(engine.run(), name="listening-engine")
                tasks = [scheduler, asyncio.create_task(catalog_loop(), name="playlist-catalog")]
                if local_auth and config.native and getattr(config, "family_probe", None):
                    tasks.append(asyncio.create_task(watch_family(config.family_probe), name="family-address"))
                for task in tasks:
                    task.add_done_callback(task_finished)
            yield
        finally:
            stopping = True
            failed = scheduler is not None and scheduler.done()
            # Group shutdown can cancel the scheduler before aiohttp enters
            # cleanup. Keep the recovery guard, but do not log a spurious fault.
            fault = scheduler_fault or (failed and not scheduler.cancelled())
            stop_reason = "scheduler_failure" if fault else "application_shutdown"
            if application.get("native_updates") and application["native_updates"].handoff:
                stop_reason = "update_handoff"
            log_event("service.stopping", reason=stop_reason)
            if application.get("native_updates"):
                await application["native_updates"].close()
            for task in tasks:
                task.cancel()
            async with AsyncExitStack() as cleanup:
                cleanup.callback(store.close)
                cleanup.push_async_callback(session.close)
                if bridge:
                    cleanup.push_async_callback(bridge.close)
                # A failed tick may have partially mutated memory. Leave its
                # durable queue ownership intact for startup recovery.
                if not failed:
                    cleanup.push_async_callback(engine.close)
                if receivers:
                    cleanup.push_async_callback(receivers.close)
                await asyncio.gather(*tasks, return_exceptions=True)
            log_event("service.stopped", reason=stop_reason)

    app.cleanup_ctx.append(lifetime)
    return app
