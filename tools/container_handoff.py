"""Cold handoff of detached standard container data into a new private directory.

Internal adapter only. The caller owns retirement of BOTH the old supervisor
and application, restart policy, and the lock on the deployment. There is no
web entry point. Never substitute the old volume for the destination.
"""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from cuckoocue.container_home import MARK
from cuckoocue.platform import CONTAINER
from listening.config import Config
from listening import household_snapshot as snapshot

RECEIPT = "migration.json"


@dataclass(frozen=True)
class SharedAudio:
    """External MA's enabled music provider and mount, checked by the operator."""
    provider_id: str
    container_path: Path
    host_path: Path


def check_audio(cfg, audio, shared):
    if cfg.provider_id == "builtin" and shared is None:
        return
    if (cfg.provider_id == "builtin" or not isinstance(shared, SharedAudio)
            or shared.provider_id != cfg.provider_id or shared.container_path != cfg.audio_root
            or not shared.host_path.is_absolute() or shared.host_path.is_symlink()
            or not shared.host_path.is_dir() or not audio.samefile(shared.host_path)):
        raise ValueError("Shared audio provider or mount mismatch")


def config(data):
    path = data / "config.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Expected a private configuration")
    cfg = Config.load(path, check_paths=False)
    if (cfg.provider_id != "builtin"
            and not re.fullmatch(r"filesystem_local--[A-Za-z0-9][A-Za-z0-9_-]*", cfg.provider_id)):
        raise ValueError("Unsupported audio provider")
    if (cfg.auth_mode != "local" or cfg.mqtt
            or cfg.data_dir != CONTAINER.data_dir or cfg.audio_root != CONTAINER.audio_root
            or cfg.ha_url or urlsplit(cfg.ma_url).hostname.rstrip(".").lower()
            in {"managed-ma", "music-assistant", "host.docker.internal"}):
        raise ValueError("Requires a standard container and external Music Assistant")
    return cfg, hashlib.sha256(path.read_bytes()).hexdigest()


def checked_source(source):
    data, audio = source / "data", source / "audio"
    if (source.is_symlink() or data.is_symlink() or audio.is_symlink()
            or not data.is_dir() or not audio.is_dir()
            or (data / MARK).exists() or (data / MARK).is_symlink()
            or (source / "managed-ma.json").exists() or (data / ".onboarding").exists()):
        raise ValueError("Expected a detached legacy installation")
    return data, audio


def current(zone):
    return datetime.now(ZoneInfo(zone))


def prepare(source, dest, *, parked, shared_audio=None):
    """Stage a non-startable copy. parked() must check the same retired instance."""
    identity = parked()
    if not identity or not isinstance(identity, str):
        raise ValueError("Missing parked installation")
    data, audio = checked_source(source)
    if dest.exists() or dest.is_symlink() or dest.resolve().is_relative_to(source.resolve()):
        raise ValueError("Use an independent unused destination")
    cfg, digest = config(data)
    check_audio(cfg, audio, shared_audio)
    needed = sum(p.stat().st_size for root in (data, audio) for p in root.rglob("*") if p.is_file())
    if shutil.disk_usage(dest.parent).free < needed + 16 * 1024**2:
        raise ValueError("Insufficient disk space")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp) / "staged"
        target = work / "data"
        target.mkdir(mode=0o700, parents=True)
        os.chmod(work, 0o700)
        before = snapshot.copy_household(data, audio, target, work / "audio", now=current(cfg.timezone))
        shutil.copyfile(data / "config.json", target / "config.json")
        (target / "config.json").chmod(0o600)
        if (config(target)[1] != digest or config(data)[1] != digest
                or parked() != identity or dest.exists() or dest.is_symlink()):
            raise ValueError("Source or destination changed")
        (work / RECEIPT).write_text(json.dumps(dict(source=identity, root=str(source.resolve()),
                                                    target=str(dest.resolve()),
                                                    config=digest, household=before)))
        work.rename(dest)


def switch(source, dest, *, parked, rollback=False, shared_audio=None):
    """Caller has stopped both services. Hold the same directory lock as the server."""
    import fcntl
    fd = os.open(dest / "data", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _switch(source, dest, parked, rollback, shared_audio)
        os.fsync(fd)
    finally:
        os.close(fd)


def _switch(source, dest, parked, rollback, shared_audio):
    data, audio = checked_source(source)
    target = dest / "data"
    receipt = dest / RECEIPT
    if any(p.is_symlink() for p in (dest, target, receipt)):
        raise ValueError("Unexpected migration link")
    state = snapshot.read(receipt)
    identity = parked()
    if (not identity or state["source"] != identity or state["root"] != str(source.resolve())
            or state["target"] != str(dest.resolve())):
        raise ValueError("Installation mismatch")
    cfg, digest = config(data)
    if config(target)[1] != digest or state["config"] != digest:
        raise ValueError("Configuration changed")
    # Confirm the MA mount for the generation about to serve. Equal files alone
    # cannot prove that future uploads will reach the same directory.
    check_audio(cfg, audio if rollback else dest / "audio", shared_audio)
    active, retired = target / MARK, target / ".retired"
    if any(p.is_symlink() or (p.exists() and not p.is_dir()) for p in (active, retired)):
        raise ValueError("Invalid admission state")
    if retired.exists() and (not rollback or active.exists()):
        raise ValueError("Retired or conflicting installation")
    snapshot.verify_pair(data, audio, target, dest / "audio", state["household"])
    if not rollback:
        with snapshot.readonly(data) as db:
            snapshot.preflight(db, current(cfg.timezone))
    if parked() != identity:
        raise ValueError("Service state changed")
    if rollback:
        if active.exists():
            active.rename(retired)
        elif not retired.exists():
            retired.mkdir(mode=0o700)
    elif not active.exists():
        active.mkdir(mode=0o700)
