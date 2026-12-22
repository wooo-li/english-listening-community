"""One event-loop admission gate, coordinated with the external update worker."""
from contextlib import contextmanager
import time

from .eventlog import log_event
from .upgrade_policy import upgrade_block_reason

JOB = "upgrade:job"
HEARTBEAT = "upgrade:worker"
ACK = "upgrade:ack"
LEASE = 45


def worker_live(store):
    return 0 <= time.time() - store.get(HEARTBEAT, 0) < LEASE


def committed(job):
    return bool(job.get("attempt") and job.get("committed") == job["attempt"]
                and job.get("phase") in {"switching", "needs_help"})


def transition(job, update, live, ack):
    """Pure decision for one SQLite transaction. An expired attempt cannot revive."""
    if not job:
        return job
    job = dict(job)
    if not live and job["phase"] == "switching" and job.get("attempt") and not committed(job):
        job["revoked"] = job["attempt"]
    if not update or update.get("id") != job["id"]:
        return job
    if "commit" in update:
        token = update["commit"]
        if (token and live and job["phase"] == "switching" and job.get("attempt") == token
                and token != job.get("revoked") and job["version"] == update.get("version")
                and ack == {"id": job["id"], "attempt": token, "result": "ready"}):
            job["committed"] = token
    elif "finish" in update:
        if (update["finish"] == job.get("attempt") and update.get("version") == job["version"]
                and job["phase"] in {"switching", "needs_help"}
                and update["phase"] in {"done", "rolled_back", "busy"}):
            job["phase"] = update["phase"]
    elif not committed(job) or update.get("phase") == "needs_help":
        job.update({key: update[key] for key in ("phase", "attempt") if key in update})
    return job


class Cutover:
    def __init__(self, store):
        self.store = store
        self.writers = 0
        self.last = None
        # A restarted server cannot vouch for another process's acknowledgement.
        store.delete(ACK)

    def switching(self):
        job = self.store.get(JOB)
        if not job or committed(job):
            return job
        if job.get("phase") == "switching":
            if not job.get("attempt") or job["attempt"] != job.get("revoked"):
                if worker_live(self.store):
                    return job
                # A commit could have raced the first read before lease expiry.
                latest = self.store.get(JOB)
                if latest and committed(latest):
                    return latest
        return None

    @contextmanager
    def admission(self):
        if self.switching():
            log_event("upgrade.write_deferred", reason="switching")
            yield False
            return
        self.writers += 1
        try:
            yield True
        finally:
            self.writers -= 1

    def pause_scheduler(self, plans, now, hold, *, active, recovering, editing):
        """Called inside the plan lock. Never wait for another writer here."""
        job = self.switching()
        if not job or not job.get("attempt"):
            if self.last:
                self.store.delete(ACK)
                self.last = None
            return False
        if committed(job):
            return True
        if self.writers or editing:
            return False
        reason = "playing" if active else "recovery" if recovering else None
        if not reason:
            for plan in plans:
                reason = upgrade_block_reason(plan, now, hold)
                if reason:
                    break
        result = {"id": job["id"], "attempt": job["attempt"], "result": reason or "ready"}
        if result != self.last:
            self.store.set(ACK, result)
            self.last = result
            log_event("upgrade.cutover_checked", outcome="busy" if reason else "ready", reason=reason)
        # The worker might have committed against the prior ready ACK just
        # before this tick recorded a newly imminent start.
        return not reason or committed(self.store.get(JOB) or {})
