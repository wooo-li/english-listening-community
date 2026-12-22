"""Copy an offline household to private staging. Never run a scheduler or replace a source."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
import shutil
import sqlite3

from .cutover import ACK, HEARTBEAT, JOB
from .host_speaker import read_binding
from .password_reset import ACCOUNT_KEY, RESET_KEY, SESSION_PREFIX
from .upgrade import FINISHED
from .upgrade_policy import upgrade_block_reason

DB = "listening.sqlite3"
BINDING = "host-speaker.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@contextmanager
def readonly(data):
    for name in (DB, DB + "-wal", DB + "-shm", DB + "-journal"):
        file = data / name
        if file.is_symlink() or (file.exists() and (not file.is_file() or file.stat().st_nlink != 1)):
            raise ValueError("Unsupported SQLite path")
    with closing(sqlite3.connect((data / DB).as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("Database failed verification")
        yield db


def preflight(db, now):
    values = {k: json.loads(v) for k, v in db.execute("SELECT key,value FROM state")}
    job = values.get(JOB)
    if job and job["phase"] not in FINISHED - {"needs_help"}:
        raise ValueError("Pending update")
    if not values.get(ACCOUNT_KEY) or values.get("native:build") or "native:instance" in values:
        raise ValueError("Expected an existing household")
    if values.get("engine:active"):
        raise ValueError("Playback or recovery pending")
    for key, plan in values.items():
        if key.startswith("plan:") and upgrade_block_reason(plan, now, values.get("engine:automatic_hold")):
            raise ValueError("Playback or scheduled start pending")


def inventory(folder):
    result = {}
    if not folder.is_dir() or folder.is_symlink() or folder.is_junction():
        raise ValueError("Expected a local directory")
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or path.is_junction() or not (path.is_dir() or path.is_file()):
            raise ValueError("Unsupported media entry")
        if path.is_file():
            if path.stat().st_nlink != 1:
                raise ValueError("Unexpected hard link")
            with path.open("rb") as stream:
                result[str(path.relative_to(folder))] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def fingerprint(data, audio):
    # Temporary credentials, service leases and the MA cache are not household progress.
    h = hashlib.sha256()
    def add(row):
        h.update(json.dumps(row, sort_keys=True).encode() + b"\n")
    with readonly(data) as db:
        for key, value in db.execute("SELECT key,value FROM state ORDER BY key"):
            if key not in ("catalog", "native:instance") and not transient(key):
                add([key, json.loads(value)])
        for row in db.execute("SELECT * FROM listening_history ORDER BY day,plan_id"):
            add(row)
    add(inventory(audio))
    binding = data / BINDING
    if binding.is_symlink() or (binding.exists() and not read_binding(binding)):
        raise ValueError("Invalid speaker binding")
    add(read(binding) if binding.exists() else None)
    return h.hexdigest()


def transient(key):
    return key in (HEARTBEAT, ACK, RESET_KEY) or key.startswith((SESSION_PREFIX, "auth/session:"))


def copy_household(data, audio, dest, media, *, now):
    """Caller holds the lifecycle lock and discards its temporary staging area on error."""
    if (any(p.is_symlink() or p.is_junction() for p in (data, audio, dest, media))
            or not dest.is_dir() or any(dest.iterdir()) or media.exists()
            or dest.resolve() == media.resolve()):
        raise ValueError("Expected private empty staging")
    for source in (data.resolve(), audio.resolve()):
        if any(target.resolve().is_relative_to(source) for target in (dest, media)):
            raise ValueError("Staging overlaps the source")
    uploads = data / "uploads"
    if uploads.is_symlink() or (uploads.exists() and any(uploads.iterdir())):
        raise ValueError("Finish outstanding imports first")
    with readonly(data) as source:
        preflight(source, now)
        before = fingerprint(data, audio)
        os.close(os.open(dest / DB, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with closing(sqlite3.connect(dest / DB)) as target:
            source.backup(target)
            target.execute("PRAGMA secure_delete=ON")
            discard = [(key,) for key, in target.execute("SELECT key FROM state") if transient(key)]
            with target:
                target.executemany("DELETE FROM state WHERE key=?", discard)
    if (data / BINDING).exists():
        shutil.copy2(data / BINDING, dest / BINDING)
    shutil.copytree(audio, media, symlinks=True)
    verify_pair(data, audio, dest, media, before)
    return before


def verify_pair(data, audio, dest, media, expected):
    """Run again before activation or cold rollback. Never discard newer progress."""
    if fingerprint(data, audio) != expected or fingerprint(dest, media) != expected:
        raise ValueError("Keep both copies for reconciliation")
