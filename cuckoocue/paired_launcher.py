"""Offline switch/recovery shared by the native service and the fixed NAS launcher."""
import logging
import sqlite3
import subprocess
from . import paired_feed as feed
from .update_state import Health

LOG = logging.getLogger("cuckoocue.launcher")
FAILURES = (OSError, RuntimeError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError)


def matches(job, state):
    return (job and job.get("id") == state["job"] and job.get("attempt") == state["attempt"]
            and job.get("phase") == "switching" and job.get("committed") == state["attempt"]
            and job.get("version") == state["candidate"].version)


def deliver(journal, host):
    finish = journal.finish()
    if finish:
        # A lost response must not trigger rollback after a durable acceptance.
        reply = host.exchange(finish)
        journal.acknowledge(reply)
        try:
            feed.prune(journal.path.parent, journal)
        except OSError:
            LOG.warning("update.cleanup_deferred")


def switch(journal, host, *, activate=False):
    """Called with exclusive installation ownership. Return a healthy running process."""
    state = journal.status()
    if activate and state["phase"] == "prepared":
        pair = state["candidate"]
        try:
            job = host.job()
            if not matches(job, state):
                raise ValueError("Cutover not authorized")
            journal.trial(job, **host.files(pair))
        except FAILURES:
            LOG.warning("update.staging_rejected")
            pair = journal.recover()
    else:
        pair = journal.recover()
    while pair:
        phase = journal.status()["phase"]
        probing = phase in {"trial", "rollback"}
        process = None
        try:
            files = host.files(pair)
            if phase != "trial":
                journal.verify_active(**files)
            process = host.start(pair, files["program"])
            if probing:
                job = host.job()
                fenced = matches(job, state)
                if phase == "rollback" and not fenced:
                    # A crash between prepare and commit left the original
                    # service authoritative. No candidate was ever admitted.
                    if journal.cancel_uncommitted(job):
                        return process
                if not fenced or process.poll() is not None:
                    raise RuntimeError("Service not ready or wrong household")
                outcome = journal.result(Health(state["attempt"], journal.instance, pair, True, True, fenced))
                if outcome == "rollback":
                    host.stop(process)
                    pair = journal.recover()
                    continue
        except FAILURES as exc:
            if process is not None:
                host.stop(process)
            LOG.error("update.launch_failed phase=%s error=%s", phase, type(exc).__name__)
            if not probing:
                raise
            # Re-read after any uncertain SQLite write. Never uncommit a healthy pair.
            if journal.status()["phase"] == phase:
                journal.failed(state["attempt"], pair)
            pair = journal.recover()
            continue
        try:
            deliver(journal, host)
        except BaseException:
            host.stop(process)
            raise
        return process
    host.help(state["job"])
    raise RuntimeError("Both builds failed. Repair required")
