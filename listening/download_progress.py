"""Download measurements shared by native and container updates.

Only the writer records samples. Multiple browsers can read the same timeline
without changing the job, its lease or the measured speed.
"""
import json
import time

KEY = "upgrade:download"
WINDOW = 10
QUIET = 60


def _identity(job):
    return job["id"], job.get("version"), job.get("attempt")


def record(store, db, job, data=None, *, retry=False):
    """Called in the existing job transaction. No samples means no known rate."""
    now = time.time()
    previous = store.get(KEY)
    if not previous or _identity(previous) != _identity(job) or "started" not in previous:
        previous = {}
    started = min(previous.get("started", now), now)
    changed = min(previous.get("changed", now), now)
    old = previous.get("bytes", {})
    samples = []
    if retry:
        # The next transfer starts over, even if its first count exceeds the old one.
        data = {k: old[k] for k in ("component", "total") if k in old}
    elif data is None:
        # Entering the download phase (also after a worker restart).
        data = {}
        changed = now
    else:
        count = data["received"]
        reset = (data.get("component") != old.get("component")
                 or count < old.get("received", 0))
        if reset or count != old.get("received"):
            changed = now
        if not reset:
            samples = [[t, n] for t, n in previous.get("samples", []) if 0 <= now - t <= WINDOW]
        if not samples or count != samples[-1][1]:
            samples.append([now, count])
    row = dict(id=job["id"], version=job.get("version"), attempt=job.get("attempt"),
               started=started, changed=changed, bytes=data, samples=samples[-(WINDOW+1):])
    db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (KEY, json.dumps(row)))


def describe(store, job, live):
    progress = store.get(KEY)
    if not progress or _identity(progress) != _identity(job):
        return {}, None
    data = progress["bytes"]
    if "started" not in progress:  # Older workers persisted only the byte counts.
        return data, None
    now = time.time()
    elapsed = max(0, int(now - progress["started"]))
    idle = max(0, int(now - progress["changed"]))
    complete = data.get("total") is not None and data.get("received") == data["total"]
    samples = [(t, n) for t, n in progress["samples"] if 0 <= now - t <= WINDOW]
    rate = None
    if live and not complete and len(samples) >= 2:
        first, last = samples[0], samples[-1]
        if last[0] - first[0] >= 1:
            rate = (last[1] - first[1]) / (now - first[0])
    return data, dict(elapsed=elapsed, bytes_per_second=rate, live=live,
                      quiet=live and not complete and idle >= QUIET)
