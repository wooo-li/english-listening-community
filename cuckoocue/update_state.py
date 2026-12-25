"""Durable choice of a Server/Updater pair. Only the launcher writes this journal."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
import sqlite3

from .update_protocol import (DATA_FORMAT, PROTOCOL, Pair, check_files, check_successor,
                              check_upgrade, encoded, select, verified)


@dataclass(frozen=True)
class Health:
    """Local adapter evidence, never a value supplied by the browser."""
    attempt: str
    instance: str
    pair: Pair
    server_ready: bool
    updater_ready: bool
    scheduler_fenced: bool

    def matches(self, attempt, instance, expected):
        return (self.attempt == attempt and self.instance == instance and self.pair == expected
                and self.server_ready is True and self.updater_ready is True and self.scheduler_fenced is True)


class Journal:
    """One row in launcher storage, independent of migrations and household restores.

    Only prepare() authorizes a new attempt. The caller owns the installation
    lock while stopping/starting processes. Never run a candidate on cold boot.
    """

    def __init__(self, path, key, target, instance):
        self.path, self.key = path, key
        self.target, self.instance = target, instance

    @contextmanager
    def _transaction(self, *, initialize=False):
        uri = self.path.resolve().as_uri() + ("?mode=rwc" if initialize else "?mode=rw")
        with closing(sqlite3.connect(uri, uri=True)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            if initialize:
                db.execute("CREATE TABLE journal (id INTEGER PRIMARY KEY CHECK(id=1), body BLOB NOT NULL)")
                state = dict(schema=1, instance=self.instance, target=self.target, phase="idle",
                             previous=None, candidate=None, attempt=None, job=None, backup=None)
            else:
                row = db.execute("SELECT body FROM journal WHERE id=1").fetchone()
                if not row:
                    raise ValueError("Missing upgrade journal")
                state = json.loads(row[0])
                if (type(state["schema"]) is not int or state["schema"] != 1 or state["instance"] != self.instance or state["target"] != self.target
                        or state["phase"] not in {"idle", "prepared", "trial", "rollback", "accepted",
                                                  "restored", "needs_help", "done", "rolled_back"}):
                    raise ValueError("Unexpected upgrade journal")
            before = encoded(state)
            yield state
            after = encoded(state)
            if after != before:
                db.execute("INSERT OR REPLACE INTO journal VALUES(1, ?)", (after,))

    def _pair(self, packet):
        record = verified(packet, self.key, online=False)
        if record["min_launcher"] > PROTOCOL or record["data_format"] != DATA_FORMAT:
            raise ValueError("Incompatible installed release")
        return select(record, self.target)

    def initialize(self, packet):
        """Installer only. Never reconstruct a missing journal from the newest download."""
        if not self.instance:
            raise ValueError("Missing installation identity")
        self._pair(packet)
        with self._transaction(initialize=True) as state:
            state.update(active=packet.decode(), latest=packet.decode())

    def observe(self, packet):
        """Persist withdrawals and the anti-replay watermark even when no upgrade runs."""
        offer = verified(packet, self.key)
        with self._transaction() as state:
            check_successor(verified(state["latest"], self.key, online=False), offer)
            state["latest"] = packet.decode()

    def check_offer(self, record):
        with self._transaction() as state:
            check_upgrade(verified(state["active"], self.key, online=False), record)

    def prepare(self, job, staged, backup):
        """After staging, draining and backup, before requesting a durable write fence."""
        with self._transaction() as state:
            if (state["phase"] not in {"idle", "done", "rolled_back"} or not backup
                    or not job.get("id") or not job.get("attempt") or job["attempt"] == state["attempt"]
                    or job["phase"] != "switching" or job.get("committed") or job.get("revoked") == job["attempt"]):
                raise ValueError("Not ready to switch")
            active = verified(state["active"], self.key, online=False)
            candidate = verified(state["latest"], self.key)
            check_upgrade(active, candidate)
            if job["version"] != candidate["version"] or staged != select(candidate, self.target):
                raise ValueError("Staged components do not match requested release")
            state.update(candidate=state["latest"], previous=None, phase="prepared", job=job["id"],
                         attempt=job["attempt"], backup=str(backup))

    def trial(self, job, program, *, image=None):
        """The only way to request a candidate launch. Both processes stay fenced."""
        with self._transaction() as state:
            if (state["phase"] != "prepared" or state["candidate"] != state["latest"]
                    or job.get("id") != state["job"] or job.get("attempt") != state["attempt"]
                    or job.get("committed") != state["attempt"] or job.get("phase") != "switching"):
                raise ValueError("Missing or stale cutover confirmation")
            record = verified(state["candidate"], self.key, online=False)
            pair = check_files(record, self.target, program, image=image)
            if pair.version != job.get("version"):
                raise ValueError("Unexpected cutover version")
            state["phase"] = "trial"
            return pair

    def result(self, health):
        """Accept both or neither. A failed recovery requires operator intervention."""
        with self._transaction() as state:
            phase = state["phase"]
            if phase not in {"trial", "rollback"} or health.attempt != state["attempt"]:
                raise ValueError("Unexpected health report")
            if phase == "rollback" and health.pair != self._pair(state["active"]):
                raise ValueError("Unexpected rollback health report")
            packet = state["candidate"] if phase == "trial" else state["active"]
            ok = health.matches(state["attempt"], self.instance, self._pair(packet))
            if phase == "rollback":
                state["phase"] = "restored" if ok else "needs_help"
            elif ok and state["candidate"] == state["latest"]:
                state.update(phase="accepted", previous=state["active"], active=packet)
            else:
                state["phase"] = "rollback"
            return state["phase"]

    def cancel_uncommitted(self, job):
        """Only after rereading the authoritative job under installation ownership."""
        with self._transaction() as state:
            if (state["phase"] not in {"prepared", "rollback"} or not job
                    or job.get("id") != state["job"] or job.get("attempt") != state["attempt"]
                    or job.get("version") != self._pair(state["candidate"]).version
                    or job.get("committed") or job.get("phase") not in {"busy", "failed"}):
                return False
            state.update(phase="idle", candidate=None)
            return True

    def failed(self, attempt, pair):
        """Timeout or launch error without a health reply. Never retry both bad slots."""
        with self._transaction() as state:
            slot = {"trial": "candidate", "rollback": "active"}.get(state["phase"])
            if not slot or state["attempt"] != attempt or self._pair(state[slot]) != pair:
                raise ValueError("Unexpected launch failure")
            state["phase"] = "rollback" if slot == "candidate" else "needs_help"
            return state["phase"]

    def recover(self):
        """Called under exclusive launcher ownership after a restart or exception."""
        with self._transaction() as state:
            if state["phase"] in {"prepared", "trial"}:
                state["phase"] = "rollback"
            if state["phase"] == "needs_help":
                return None
            return self._pair(state["active"])

    def verify_active(self, program, *, image=None):
        """Recheck the selected slot offline on every boot, including rollback."""
        with self._transaction() as state:
            if state["phase"] in {"prepared", "trial", "needs_help"}:
                raise ValueError("Recovery required")
            record = verified(state["active"], self.key, online=False)
            return check_files(record, self.target, program, image=image)

    def finish(self):
        """Repeat until the matching Server acknowledges. Never revert an accepted pair."""
        with self._transaction() as state:
            if state["phase"] not in {"accepted", "restored"}:
                return None
            return dict(id=state["job"], version=self._pair(state["candidate"]).version,
                        finish=state["attempt"], phase="done" if state["phase"] == "accepted" else "rolled_back")

    def acknowledge(self, job):
        with self._transaction() as state:
            outcome = {"accepted": "done", "restored": "rolled_back"}.get(state["phase"])
            if (not outcome or job.get("id") != state["job"] or job.get("attempt") != state["attempt"]
                    or job.get("phase") != outcome or job.get("version") != self._pair(state["candidate"]).version):
                raise ValueError("Unexpected completion acknowledgement")
            state.update(phase=outcome, candidate=None)

    def status(self):
        with self._transaction() as state:
            return dict(phase=state["phase"], attempt=state["attempt"], job=state["job"],
                        backup=state["backup"], **{k: self._pair(state[k]) if state[k] else None
                                                   for k in ("active", "previous", "candidate")})
