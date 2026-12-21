"""Household update requests. Only the separately installed host worker controls Docker."""
import json
import re
import sys
import time
from uuid import uuid4

from aiohttp import web

from . import __version__
from .releases import STABLE_VERSION, compare_release

# Bump before changing stored data in a way earlier releases cannot read.
COMPATIBILITY = 1

JOB = "upgrade:job"
HEARTBEAT = "upgrade:worker"
FINISHED = {"done", "failed", "busy", "rolled_back", "needs_help"}


def snapshot(store):
    heartbeat = store.get(HEARTBEAT, 0)
    return {"available": 0 <= time.time() - heartbeat < 45, "job": store.get(JOB)}


@web.middleware
async def protect_cutover(request, handler):
    if request.method == "POST" and request.path.startswith("/api/plans"):
        state = snapshot(request.app["store"])
        if state["available"] and (state["job"] or {}).get("phase") == "switching":
            message = "CuckooCue is restarting for an update. Try again in a moment."
            return web.json_response({"error": message, "error_message": {
                "fallback": message, "translations": {"en": message, "zh-Hans": "布谷铃正在升级重启，请稍后重试。"}}},
                status=503)
    return await handler(request)


async def status(request):
    return web.json_response(snapshot(request.app["store"]))


async def start(request):
    store = request.app["store"]
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise web.HTTPBadRequest() from None
    target = body.get("version") if isinstance(body, dict) else None
    if not isinstance(target, str) or not re.fullmatch(STABLE_VERSION, target):
        raise web.HTTPBadRequest()
    if target.split(".")[0] != __version__.split(".")[0]:
        raise web.HTTPConflict()
    # No await between the reads and the write. The standalone web process is
    # the only enqueuer; the host worker only advances this job.
    state = snapshot(store)
    job = state["job"]
    if job and (job["phase"] not in FINISHED or job["phase"] == "needs_help"):
        return web.json_response(state, status=202)
    if not state["available"] or compare_release(__version__, target) != "new":
        raise web.HTTPConflict()
    store.set(JOB, {"id": uuid4().hex, "version": target, "phase": "queued"})
    return web.json_response(snapshot(store), status=202)


def worker_exchange():
    from pathlib import Path
    from .config import Config
    from .store import Store

    config = Config.load(Path("/data/config.json"))
    store = Store(config.data_dir / "listening.sqlite3")
    try:
        update = json.load(sys.stdin)
        store.set(HEARTBEAT, time.time())
        with store.write_transaction() as db:
            row = db.execute("SELECT value FROM state WHERE key=?", (JOB,)).fetchone()
            job = json.loads(row[0]) if row else None
            if update and job and update["id"] == job["id"]:
                job.update(update)
                db.execute("UPDATE state SET value=? WHERE key=?", (json.dumps(job), JOB))
        print(json.dumps(job))
    finally:
        store.close()


if __name__ == "__main__":
    worker_exchange()
