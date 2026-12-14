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


class Cutover:
    def __init__(self, store):
        self.store = store
        self.writers = 0
        self.last = None
        # A restarted server cannot vouch for another process's acknowledgement.
        store.delete(ACK)

    def switching(self):
        job = self.store.get(JOB)
        if job and job.get("phase") == "switching" and worker_live(self.store):
            return job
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
        return not reason
