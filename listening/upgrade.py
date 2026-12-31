"""Household update requests. Only the separately installed host worker controls Docker."""
import json
import re
import sys
import time
from uuid import uuid4

from cuckoocue.update_protocol import DATA_FORMAT

from . import __version__, download_progress
from .cutover import ACK, HEARTBEAT, JOB, transition, worker_live
from .releases import STABLE_VERSION, compare_release

# Bump before changing stored data in a way earlier releases cannot read.
COMPATIBILITY = DATA_FORMAT

FINISHED = {"done", "failed", "busy", "rolled_back", "needs_help"}


class NoNativeChannel:
    """A source-only native server must never fall through to the Docker worker."""

    @staticmethod
    def available():
        return False

    @staticmethod
    async def latest(request):
        from aiohttp import web

        return web.json_response({"latest": None, "preview": True, "status": "unavailable"})

    @staticmethod
    async def close():
        pass

    handoff = False


def snapshot(store, native=None):
    from cuckoocue import update_network

    job = store.get(JOB)
    if job and job["phase"] in ("checking", "downloading", "backup", "failed"):
        info = store.get("upgrade:network") or {}
        if (info.get("id") == job["id"] and info.get("attempt") == job.get("attempt")
                and update_network.valid(info.get("detail"))):
            job = dict(job, network=info["detail"])
    available = native.available() if native else worker_live(store)
    result = {"available": available, "job": job}
    updater = (__version__ if getattr(native, "paired", False) else None) if native else store.get("upgrade:updater")
    if available and updater:
        result.update(server=__version__, updater=updater)
    elif available and re.fullmatch(r"5\.[1-9]\d*\.\d+", __version__):
        if native and getattr(native, "legacy_launcher", False):
            platform = {"darwin": "mac", "win32": "windows", "linux": "linux"}.get(sys.platform)
            if platform:
                result["launcher_setup"] = platform
        elif not native and job and job["phase"] == "done" and job["version"] == __version__:
            # Only the old Compose worker completes a web upgrade without
            # reporting its version. A missing heartbeat alone proves nothing.
            result["launcher_setup"] = "container"
    if job and job["phase"] == "downloading":
        data, timing = download_progress.describe(store, job, worker_live(store))
        if native and timing is None:
            # A download started by a pre-telemetry native helper.
            progress = store.get("native:download") or {}
            if progress.get("id") == job["id"] and progress.get("attempt") == job.get("attempt"):
                data = dict(received=progress["received"], total=progress["total"])
        result["job"] = dict(job, **data)
        # A retry observer clears its error only once the entire transfer ends.
        # A fresh byte report already proves that the transfer has resumed.
        if data.get("received") and job.get("network", {}).get("stage") in ("image", "program"):
            result["job"].pop("network")
        if timing is not None:
            result["download"] = timing
    return result


async def protect_cutover(request, handler):
    from aiohttp import web

    if request.method in ("GET", "HEAD", "OPTIONS"):
        return await handler(request)
    with request.app["engine"].cutover.admission() as admitted:
        if not admitted:
            message = "CuckooCue is restarting for an update. Try again in a moment."
            return web.json_response({"error": message, "error_message": {
                "fallback": message, "translations": {"en": message, "zh-Hans": "布谷铃正在升级重启，请稍后重试。"}}},
                status=503)
        return await handler(request)


async def status(request):
    from aiohttp import web

    return web.json_response(snapshot(request.app["store"], request.app.get("native_updates")))


async def start(request):
    from aiohttp import web

    store = request.app["store"]
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise web.HTTPBadRequest() from None
    target = body.get("version") if isinstance(body, dict) else None
    candidate = "rc" in __version__ and request.app.get("native_updates")
    pattern = STABLE_VERSION + (r"rc[1-9][0-9]{0,3}" if candidate else "")
    if not isinstance(target, str) or not re.fullmatch(pattern, target):
        raise web.HTTPBadRequest()
    # No await between the reads and the write. The standalone web process is
    # the only enqueuer; the host worker only advances this job.
    native = request.app.get("native_updates")
    state = snapshot(store, native)
    job = state["job"]
    if job and (job["phase"] not in FINISHED or job["phase"] == "needs_help"):
        return web.json_response(state, status=202)
    if not state["available"] or compare_release(__version__, target) != "new":
        raise web.HTTPConflict()
    if not native and target.split(".")[0] != __version__.split(".")[0]:
        raise web.HTTPConflict()
    if native and (set(body) != {"version"} or not native.accepts(target)):
        raise web.HTTPConflict()
    job = {"id": uuid4().hex, "version": target, "phase": "queued"}
    store.set(JOB, job)
    if native:
        native.begin(store, job)
    return web.json_response(snapshot(store, native), status=202)


def exchange(store, update):
    with store.write_transaction() as db:
        live = worker_live(store)
        ack = store.get(ACK) if live else None
        previous = store.get(JOB)
        job = transition(previous, update, live, ack)
        if job and job["phase"] == "downloading" and job != previous:
            download_progress.record(store, db, job)
        if "network" in update:
            from cuckoocue import update_network

            detail = update["network"]
            if (not previous or not live or previous["phase"] not in ("checking", "downloading", "backup")
                    or any(update.get(k) != previous.get(k) for k in ("id", "version"))
                    or update.get("network_attempt") != previous.get("attempt")
                    or (detail is not None and not update_network.valid(detail))):
                raise ValueError("Invalid or stale update network report")
            if previous["phase"] == "downloading" and detail and detail["stage"] in ("image", "program"):
                download_progress.record(store, db, previous, retry=True)
            # Keep display data separate from the transaction and its cutover token.
            db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", ("upgrade:network",
                       json.dumps(dict(id=previous["id"], attempt=previous.get("attempt"), detail=detail))))
        if "updater" in update:
            version = update["updater"]
            if not isinstance(version, str) or not re.fullmatch(STABLE_VERSION, version):
                raise ValueError("Invalid updater identity")
            if store.get("upgrade:updater") != version:
                db.execute("INSERT OR REPLACE INTO state(key,value) VALUES(?,?)",
                           ("upgrade:updater", json.dumps(version)))
        if "progress" in update:
            data = update["progress"]
            if (not previous or previous["phase"] != "downloading" or not live
                    or any(update.get(k) != previous[k] for k in ("id", "version"))
                    or not isinstance(data, dict) or set(data) != {"component", "received", "total"}
                    or data["component"] not in ("updater", "server")
                    or type(data["received"]) is not int or data["received"] < 0
                    or (data["total"] is not None and (type(data["total"]) is not int
                        or data["total"] < max(1, data["received"])))):
                raise ValueError("Invalid or stale download report")
            download_progress.record(store, db, previous, data)
        db.execute("INSERT OR REPLACE INTO state(key,value) VALUES(?,?)",
                   (HEARTBEAT, json.dumps(time.time())))
        if job != previous:
            db.execute("UPDATE state SET value=? WHERE key=?", (json.dumps(job), JOB))
    if job:
        job = dict(job, _cutover=1, _commit=1, _ack=ack, _expired=not live)
    return job


def poll(store, update):
    """Only an explicit idle probe may block. Never renew a disconnected worker's lease."""
    if update.keys() - {"updater"}:
        raise ValueError("Invalid idle probe")

    # Complete the heartbeat transaction before waiting. Each get sees a fresh
    # SQLite snapshot, so a newly queued request is visible without a write lock.
    job = exchange(store, update)
    deadline = time.monotonic() + 15
    while not job or job["phase"] in FINISHED:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return {"_idle": True}
        time.sleep(min(1, remaining))
        job = store.get(JOB)
    return job


def worker_exchange(*, idle_wait=False):
    from cuckoocue.platform import CONTAINER
    from .config import Config
    from .store import Store

    config = Config.load(CONTAINER.config_file)
    # Only the server may initialize a household. Creating SQLite before
    # its ownership check makes a fresh manual installation look foreign.
    database = config.data_dir / "listening.sqlite3"
    if not database.is_file():
        print("null")
        return
    store = Store(database)
    try:
        update = json.load(sys.stdin)
        job = poll(store, update) if idle_wait else exchange(store, update)
        print(json.dumps(job))
    finally:
        store.close()


if __name__ == "__main__":
    worker_exchange(idle_wait=sys.argv[1:] == ["--idle-wait"])
