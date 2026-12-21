"""Offline NAS handoff. The host checks service retirement; this process has no Docker socket."""
from contextlib import closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

from cuckoocue.container_home import MARK
from listening import household_snapshot as snap
from tools import container_handoff as move


class Blocked(Exception):
    """A localizable operator action, never a raw exception from a household file."""


def summary(home, *, preflight=False):
    data, media = move.checked_source(home)
    cfg, _ = move.config(data)
    with snap.readonly(data) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise Blocked("invalid")
        if preflight:
            snap.preflight(db, move.current(cfg.timezone))
        plans = [json.loads(row[0]) for row in db.execute("SELECT value FROM state WHERE key GLOB 'plan:*'")]
        account = db.execute("SELECT value FROM state WHERE key=?", (snap.ACCOUNT_KEY,)).fetchone()
        if not account or not all(json.loads(account[0]).get(k) for k in ("id", "username", "password")):
            raise Blocked("invalid")
        days, rows = db.execute("SELECT count(distinct day), count(*) FROM listening_history").fetchone()
    files = snap.inventory(media)
    return dict(accounts=1, plans=len(plans), archived=sum(bool(p.get("archived")) for p in plans),
                days=days, rows=rows, files=len(files), size=sum((media / name).stat().st_size for name in files))


def shared_audio(source, settings, peer):
    cfg, _ = move.config(source / "data")
    if cfg.provider_id == "builtin":
        return None
    provider = snap.read(settings)["providers"].get(cfg.provider_id, {})
    if (not provider.get("enabled") or provider.get("domain") != "filesystem_local"
            or provider.get("instance_id") != cfg.provider_id):
        raise Blocked("provider")
    # Preserve encrypted provider settings. Docker verifies the actual bind.
    return move.SharedAudio(cfg.provider_id, cfg.audio_root, peer)


def check_backup(source, backup, identity):
    if backup.is_symlink() or any((backup / name).is_symlink() for name in ("receipt.json", "data", "audio")):
        raise Blocked("changed")
    record = snap.read(backup / "receipt.json")
    if (record["source"] != identity or move.config(source / "data")[1] != record["config"]
            or move.config(backup / "data")[1] != record["config"]):
        raise Blocked("changed")
    check_copy(source, backup, record["digest"])


def backup_once(source, backup, identity):
    if backup.exists() or backup.is_symlink():
        check_backup(source, backup, identity)
        return
    data, audio = move.checked_source(source)
    # An additional cold backup keeps the original configuration and database,
    # including the old update state. Never restore over a changed installation.
    _, config = move.config(data)
    digest = snap.fingerprint(data, audio)
    with tempfile.TemporaryDirectory(dir=backup.parent) as tmp:
        root = Path(tmp) / "backup"
        target = root / "data"
        target.mkdir(mode=0o700, parents=True)
        root.chmod(0o700)
        with snap.readonly(data) as db, closing(sqlite3.connect(target / snap.DB)) as out:
            db.backup(out)
            if out.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise Blocked("invalid")
        for name in ("config.json", snap.BINDING):
            if (data / name).is_file():
                shutil.copyfile(data / name, target / name)
                (target / name).chmod(0o600)
        shutil.copytree(audio, root / "audio", symlinks=True)
        (root / "receipt.json").write_text(json.dumps(dict(source=identity, config=config, digest=digest)))
        check_backup(source, root, identity)
        if backup.exists() or backup.is_symlink():
            raise Blocked("changed")
        root.rename(backup)


def check_copy(source, dest, expected):
    data = dest / "data"
    # A cleanly stopped 5.x server removes -shm as well. Compare against
    # a disposable copy so even a read-only recheck after restart works.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        stamp = cold_data(data, scratch, legacy=False)
        if stamp != cold_data(scratch):
            raise Blocked("changed")
        snap.verify_pair(source / "data", source / "audio", scratch, dest / "audio", expected)
        if move.config(scratch)[1] != move.config(source / "data")[1] or cold_data(data, legacy=False) != stamp:
            raise Blocked("changed")


def run(action, source, root, peer, settings, guard, progress):
    """All paths come from the local administrator, never the browser."""
    if action not in ("check", "prepare", "activate", "rollback"):
        raise Blocked("invalid")
    dest, backup = root / "prod", root / "backup-3x"
    if root.is_symlink() or dest.is_symlink() or backup.is_symlink():
        raise Blocked("changed")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        identity = guard()
        if not identity:
            raise Blocked("running")
        progress("inspect")
        existing = dest.exists()
        stats = summary(source, preflight=not existing or action == "activate")
        shared = shared_audio(source, settings, peer)
        peer_old = not shared or peer.samefile(source / "audio")
        if existing:
            for folder in (dest / "data", dest / "audio"):
                if folder.is_symlink() or not folder.is_dir():
                    raise Blocked("changed")
            if not peer_old and not peer.samefile(dest / "audio"):
                raise Blocked("mount")
            marks = [dest / "data" / name for name in (MARK, ".retired")]
            if (any(m.is_symlink() or (m.exists() and not m.is_dir()) for m in marks)
                    or all(m.exists() for m in marks)):
                raise Blocked("changed")
            state = "retired" if marks[1].exists() else "active" if marks[0].exists() else "ready"
        else:
            state = "initial"
        allowed = {"prepare": {"initial"}, "activate": {"ready"}, "rollback": {"ready", "active"}}
        if action != "check" and state not in allowed[action]:
            raise Blocked("changed")
        if (not existing or action == "rollback") and not peer_old:
            raise Blocked("mount")
        if action == "activate" and shared and peer_old:
            raise Blocked("mount")
        if not existing:
            needed = stats["size"] + sum(p.stat().st_size for p in (source / "data").iterdir() if p.is_file())
            if shutil.disk_usage(root).free < needed * (1 if backup.exists() else 2) + 32 * 1024**2:
                raise Blocked("space")
        if action == "prepare":
            progress("backup")
            backup_once(source, backup, identity)
            if guard() != identity:
                raise Blocked("running")
            progress("copy")
            move.prepare(source, dest, parked=guard, shared_audio=shared)
            for folder in (backup / "audio", dest / "audio"):
                # copytree preserves source modes, including world-writable shares.
                # Normalize only the verified, private copies.
                folder.chmod(0o700)
                for child in folder.rglob("*"):
                    if child.is_symlink():
                        raise Blocked("invalid")
                    child.chmod(0o700 if child.is_dir() else 0o600)
            state = "ready"
        if existing or action == "prepare":
            progress("verify")
            receipt = dest / move.RECEIPT
            if not receipt.is_file() or receipt.is_symlink():
                raise Blocked("changed")
            record = snap.read(receipt)
            if (backup / "receipt.json").is_symlink():
                raise Blocked("changed")
            if (record["source"] != identity or record["target"] != str(dest.resolve())
                    or record["root"] != str(source.resolve())
                    or record["household"] != snap.read(backup / "receipt.json")["digest"]):
                raise Blocked("changed")
            check_backup(source, backup, identity)
            check_copy(source, dest, snap.read(backup / "receipt.json")["digest"])
        if action in ("activate", "rollback"):
            progress(action)
            move.switch(source, dest, parked=guard, shared_audio=shared, rollback=action == "rollback")
            state = "active" if action == "activate" else "retired"
        if guard() != identity:
            raise Blocked("running")
        os.fsync(fd)
        return dict(stage=state, stats=stats, shared=bool(shared), oldMount=peer_old)
    finally:
        os.close(fd)


def emit(**data):
    print(json.dumps(data), flush=True)


def cold_data(data, target=None, *, legacy=True):
    # A closed WAL database can lack -shm. SQLite needs a writable directory
    # to rebuild it. Work on a throwaway byte copy including the WAL, never
    # use immutable=1 (which could silently skip uncheckpointed transactions).
    blocked = [".onboarding", snap.DB + "-journal", "managed-ma.json"]
    if legacy:
        blocked.extend([MARK, ".retired"])
    for name in blocked:
        if (data / name).exists() or (data / name).is_symlink():
            raise Blocked("invalid")
    uploads = data / "uploads"
    if uploads.is_symlink() or (uploads.exists() and any(uploads.iterdir())):
        raise Blocked("busy")
    digest = hashlib.sha256()
    for name in (snap.DB, snap.DB + "-wal", "config.json", snap.BINDING):
        path = data / name
        if path.is_symlink():
            raise Blocked("invalid")
        if not path.exists() and name in (snap.DB + "-wal", snap.BINDING):
            continue
        if not path.is_file() or path.stat().st_nlink != 1:
            raise Blocked("invalid")
        with path.open("rb") as f:
            digest.update(name.encode() + hashlib.file_digest(f, "sha256").digest())
        if target:
            shutil.copyfile(path, target / name)
    return digest.hexdigest()


def main():
    os.umask(0o077)
    try:
        source, root = Path("/legacy"), Path("/migration")
        if sys.argv[1] == "survey":
            for path in (source / "data", source / "audio", Path("/peer"), Path("/settings.json")):
                if not os.statvfs(path).f_flag & os.ST_RDONLY:
                    raise Blocked("invalid")
            if not (source / "audio").samefile("/peer"):
                raise Blocked("mount")
            if not shared_audio(source, Path("/settings.json"), Path("/peer")):
                raise Blocked("provider")
            uploads = source / "data/uploads"
            if uploads.is_symlink() or (uploads.exists() and any(uploads.iterdir())):
                raise Blocked("busy")
            emit(result=dict(stats=summary(source, preflight=True)))
            return
        original = Path("/original")
        for folder in (original, source / "audio", Path("/peer"), Path("/settings.json")):
            if not os.statvfs(folder).f_flag & os.ST_RDONLY:
                raise Blocked("invalid")
        before = cold_data(original, source / "data")
        if cold_data(source / "data") != before:
            raise Blocked("changed")

        def guard():
            if cold_data(original) != before:
                raise Blocked("changed")
            emit(guard=True)
            reply = sys.stdin.readline().strip()
            if not reply:
                raise Blocked("running")
            return reply
        result = run(sys.argv[1], source, root, Path("/peer"), Path("/settings.json"), guard,
                     lambda phase: emit(phase=phase))
        emit(result=result)
    except Blocked as exc:
        emit(error=str(exc))
    except BlockingIOError:
        emit(error="running")
    except ValueError as exc:
        msg = str(exc)
        code = "invalid"
        if "pending" in msg.lower() or "imports" in msg:
            code = "busy"
        elif "reconciliation" in msg or "changed" in msg:
            code = "changed"
        elif "mount mismatch" in msg:
            code = "mount"
        emit(error=code)
    except Exception:
        emit(error="invalid")
