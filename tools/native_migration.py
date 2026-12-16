"""Rehearse a cold handoff on a private copy of an external-MA desktop install.

No web endpoint. Keep the old installer closed. Only the two standard per-project
Mac login jobs can be parked. Never launches a second scheduler automatically.
"""
from contextlib import closing, contextmanager
from datetime import datetime
import hashlib
import json
import os
import plistlib
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from cuckoocue.native import file_lock, ownership
from listening.cutover import ACK, HEARTBEAT, JOB
from listening.eventlog import log_event
from listening.host_speaker import read_binding
from listening.password_reset import ACCOUNT_KEY, RESET_KEY, SESSION_PREFIX
from listening.upgrade import FINISHED
from listening.upgrade_policy import upgrade_block_reason
from receiver_http import manual_base

DB = "listening.sqlite3"
BINDING = "host-speaker.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    with path.open("x") as stream:
        if os.name != "nt":
            os.fchmod(stream.fileno(), 0o600)
        json.dump(value, stream)
        stream.flush()
        os.fsync(stream.fileno())


@contextmanager
def readonly(data):
    with closing(sqlite3.connect((data / DB).as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("Database failed verification")
        yield db


def preflight(db, zone):
    values = {k: json.loads(v) for k, v in db.execute("SELECT key,value FROM state")}
    job = values.get(JOB)
    if job and job["phase"] not in FINISHED - {"needs_help"}:
        raise ValueError("Pending update")
    if not values.get(ACCOUNT_KEY) or values.get("native:build") or "native:instance" in values:
        raise ValueError("Expected an existing household")
    if values.get("engine:active"):
        raise ValueError("Playback or recovery pending")
    now = datetime.now(ZoneInfo(zone))
    for key, plan in values.items():
        if key.startswith("plan:") and upgrade_block_reason(plan, now, values.get("engine:automatic_hold")):
            raise ValueError("Playback or scheduled start pending")


def inventory(folder):
    result = {}
    if not folder.is_dir() or folder.is_symlink():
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
    # Only browsing sessions, the transient worker lease and MA cache may change.
    h = hashlib.sha256()
    def add(row):
        h.update(json.dumps(row, sort_keys=True).encode() + b"\n")
    with readonly(data) as db:
        for key, value in db.execute("SELECT key,value FROM state ORDER BY key"):
            if key not in (HEARTBEAT, ACK, RESET_KEY, "catalog", "native:instance") and not key.startswith(SESSION_PREFIX):
                add([key, json.loads(value)])
        for row in db.execute("SELECT * FROM listening_history ORDER BY day,plan_id"):
            add(row)
    add(inventory(audio))
    add(read(data / BINDING) if (data / BINDING).exists() else None)
    return h.hexdigest()


def service_base(base):
    from ipaddress import ip_address
    parsed = urlsplit(base)
    try:
        local = ip_address(parsed.hostname).is_loopback
    except ValueError:
        local = parsed.hostname.rstrip(".").lower() == "localhost"
    if local:
        return f"{parsed.scheme}://host.docker.internal" + (f":{parsed.port}" if parsed.port else "")
    return base


def inspect_copy(old, *, docker_ma=False):
    """Read a private desktop snapshot. Do not query Docker or acquire scheduling."""
    if old.is_symlink() or old.is_junction():
        raise ValueError("Expected an independent snapshot")
    old = old.resolve()
    data, audio = old / "data", old / "audio"
    if any(path.is_symlink() or path.is_junction() for path in
           (old / "settings.json", data, data / DB, data / BINDING, data / "config.json")):
        raise ValueError("Unexpected link")
    cfg, _ = profile(old, docker_ma)
    if not cfg.get("ma_token") or cfg.get("provider_id") != "builtin":
        raise ValueError("Verify Music Assistant")
    if (data / "uploads").exists() and any((data / "uploads").iterdir()):
        raise ValueError("Pending imports")
    if (data / BINDING).exists() and not read_binding(data / BINDING):
        raise ValueError("Invalid speaker binding")
    with readonly(data) as db:
        preflight(db, cfg["timezone"])
        plans = db.execute("SELECT count(*) FROM state WHERE key LIKE 'plan:%'").fetchone()[0]
        days = db.execute("SELECT count(*) FROM listening_history").fetchone()[0]
        with closing(sqlite3.connect(":memory:")) as backup:
            db.backup(backup)
            if backup.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Unreadable backup")
    return dict(ready=True, plans=plans, history_rows=days, media_files=len(inventory(audio)),
                timezone=ZoneInfo(cfg["timezone"]).key, binding=(data / BINDING).exists())


def inspect_volumes(source):
    initial = source.inspect()
    with tempfile.TemporaryDirectory() as tmp:
        old = Path(tmp)
        source.export(old, initial)
        result = inspect_copy(old)
        source.check(initial)
        return result


def profile(old, docker_ma):
    if (old / "managed-ma.json").exists() or not (old / "data/config.json").is_file():
        raise ValueError("Managed MA and speaker-only installs stay in place")
    pref = read(old / "settings.json")
    config = read(old / "data/config.json")
    base = manual_base(pref["ma_host_url"])
    if (config["auth_mode"] != "local" or config["ma_url"] != service_base(base)
            or urlsplit(base).hostname in {"managed-ma", "host.docker.internal"}
            or config.get("mqtt") or config.get("data_dir", "/data") != "/data"
            or config.get("audio_root", "/media/english") != "/media/english"):
        raise ValueError("Unverified MA or nonstandard deployment")
    origin = urlsplit(config["public_url"])
    if origin.hostname != "127.0.0.1" or origin.scheme != "http" or not origin.port:
        raise ValueError("Unexpected control address")
    config.pop("data_dir", None)
    config.pop("audio_root", None)
    family = bool(pref.get("family_wifi"))
    config.update(ma_url=base, host="0.0.0.0" if family else "127.0.0.1", port=origin.port)
    if docker_ma and base != service_base(base):
        config["announcement_base_url"] = f"http://host.docker.internal:{origin.port}"
    return config, family


class LoginJobs:
    """Park only this installation's Docker-start and update jobs."""
    def __init__(self, project):
        self.prefix = "org.english-listening." + project
        self.folder = Path.home() / "Library/LaunchAgents"
        self.domain = "gui/" + str(os.getuid())

    def loaded(self):
        output = subprocess.check_output(["/bin/launchctl", "list"], text=True)
        return {row.split()[-1] for row in output.splitlines()
                if row.strip() and row.split()[-1].startswith(self.prefix)}

    def path(self, label):
        if label not in {self.prefix, self.prefix + ".update"}:
            raise ValueError("Unexpected login job")
        return self.folder / (label + ".plist")

    def checksum(self, path, label):
        if path.is_symlink() or path.stat().st_uid != os.getuid():
            raise ValueError("Unexpected login job owner")
        data = path.read_bytes()
        if plistlib.loads(data)["Label"] != label:
            raise ValueError("Unexpected login job label")
        return hashlib.sha256(data).hexdigest()

    def snapshot(self):
        jobs = {}
        for path in self.folder.glob(self.prefix + "*.plist"):
            label = path.stem
            jobs[label] = self.checksum(self.path(label), label)
        if self.loaded() != set(jobs):
            raise ValueError("Unrecognized login job state")
        return jobs

    def park(self, jobs):
        for label, checksum in jobs.items():
            path = self.path(label)
            parked = path.with_suffix(".parked")
            if self.checksum(path, label) != checksum or parked.exists() or parked.is_symlink():
                raise ValueError("Login job changed")
        try:
            for label in jobs:
                path = self.path(label)
                path.rename(path.with_suffix(".parked"))
                subprocess.run(["/bin/launchctl", "bootout", self.domain + "/" + label], check=True)
            if jobs:
                for _ in range(50):
                    if not self.loaded():
                        break
                    time.sleep(.1)
                else:
                    raise RuntimeError("Old job still running")
        except Exception:
            self.restore(jobs)
            raise

    def restore(self, jobs):
        for label, checksum in jobs.items():
            path = self.path(label)
            parked = path.with_suffix(".parked")
            if not path.exists() and not path.is_symlink() and self.checksum(parked, label) == checksum:
                parked.rename(path)
            if self.checksum(path, label) != checksum or parked.exists():
                raise ValueError("Keep changed login job for review")
            if label not in self.loaded():
                subprocess.run(["/bin/launchctl", "bootstrap", self.domain, path], check=True)


class MacContainer:
    """Restrict lifecycle operations to the identified local Compose service."""
    def __init__(self, old):
        self.old = old
        self.project = "el-mac-" + hashlib.sha256(os.fsencode(old)).hexdigest()[:12]
        self.jobs = LoginJobs(self.project)

    def docker(self, *args):
        return subprocess.check_output(["docker", "--context", "desktop-linux", *args],
                                       text=True, timeout=60).strip()

    def inspect(self):
        endpoint = self.docker("context", "inspect", "desktop-linux", "--format", "{{.Endpoints.docker.Host}}")
        if not endpoint.startswith("unix:///"):
            raise ValueError("Local Docker Desktop only")
        jobs = self.jobs.snapshot()
        ids = self.docker("ps", "-aq", "--no-trunc", "--filter", "label=com.docker.compose.project=" + self.project)
        if len(ids.splitlines()) != 1:
            raise ValueError("Expected just the old server")
        item, = json.loads(self.docker("inspect", ids))
        mounts = {m["Destination"]: Path(m["Source"].removeprefix("/host_mnt")).resolve()
                  for m in item["Mounts"] if m["Type"] == "bind"}
        if (item["Config"]["Labels"].get("com.docker.compose.service") != "listening-service"
                or mounts.get("/data") != self.old / "data" or mounts.get("/media/english") != self.old / "audio"
                or item["State"]["Status"] not in {"running", "exited"}
                or item["HostConfig"]["RestartPolicy"]["Name"] not in {"no", "unless-stopped"}):
            raise ValueError("Unexpected deployment")
        return dict(id=item["Id"], running=item["State"]["Running"], jobs=jobs,
                    restart=item["HostConfig"]["RestartPolicy"]["Name"])

    def suspend(self, initial):
        if self.inspect() != initial:
            raise ValueError("Old deployment changed")
        self.jobs.park(initial["jobs"])
        self.docker("update", "--restart=no", initial["id"])
        if initial["running"]:
            self.docker("stop", "--time", "30", initial["id"])
        self.check(initial)

    def check(self, initial):
        if self.inspect() != dict(initial, running=False, restart="no", jobs={}):
            raise ValueError("Old server not parked")

    def restore(self, initial):
        current = self.inspect()
        if current == initial:
            return
        if (current["id"] != initial["id"] or current["jobs"]
                or current["restart"] not in {"no", initial["restart"]}
                or (current["running"] and not initial["running"])):
            raise ValueError("Review the changed deployment before resuming")
        self.docker("update", "--restart=" + initial["restart"], initial["id"])
        if initial["running"] and not current["running"]:
            self.docker("start", initial["id"])
        self.jobs.restore(initial["jobs"])


@contextmanager
def exclusive(old):
    with file_lock(old / "installer.lock"):
        yield


@contextmanager
def reservation(old, backend):
    # Named-volume exports live in temporary directories, so their lock must not.
    base = backend.registry() if hasattr(type(backend), "registry") else old
    with file_lock(base / "handoff.lock"):
        yield base / "handoff.json"


def checkpoint(path, value):
    from native_host import private_json
    private_json(path, value)
    if os.name != "nt":
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def check_record(path, dest):
    record = read(path)
    if record["target"] != str(dest):
        raise ValueError("Another target owns this source")
    return record


def verify_copy(old, dest, backend, record):
    from cuckoocue.installation import Installation
    Installation.load(dest).verify()
    receipt = read(dest / "source.json")
    initial = record["initial"]
    backend.check(initial)
    cfg, family = profile(old, receipt["docker_ma"])
    settings = read(dest / "settings.json")
    if (initial != receipt["initial"] or receipt["transfer"] != record["transfer"]
            or settings.get("handoff") != record["transfer"]
            or read(dest / "config.json") != cfg or settings["family"] != family
            or fingerprint(old / "data", old / "audio") != receipt["fingerprint"]
            or fingerprint(dest, dest / "audio") != receipt["fingerprint"]):
        log_event("migration.rollback_blocked", reason="data_changed")
        raise ValueError("Keep both copies for reconciliation")
    return cfg


def trial(old, dest, *, backend=None, authorize=False):
    """Offline trial. No scheduler, MA client or speaker can run here."""
    old, dest = old.resolve(), dest.resolve()
    backend = backend or MacContainer(old)
    if not dest.is_dir():
        raise ValueError("Missing staged deployment")
    with exclusive(old), reservation(old, backend) as ledger, ownership(dest):
        record = check_record(ledger, dest)
        if record["phase"] not in {"prepared", "active"}:
            raise ValueError("Incomplete migration")
        cfg = verify_copy(old, dest, backend, record)
        with readonly(old / "data") as db:
            preflight(db, cfg["timezone"])
        backend.check(record["initial"])
        if authorize:
            # Write the permit last. A crash before this point is retryable.
            checkpoint(ledger, dict(record, phase="active"))
            checkpoint(dest / "activation.json", dict(transfer=record["transfer"], target=str(dest)))
        return dict(phase="active" if (dest / "activation.json").exists() else "trial",
                    timezone=cfg["timezone"], port=cfg["port"])


def migrate(old, dest, *, docker_ma=False, backend=None):
    if dest.is_symlink() or dest.is_junction():
        raise ValueError("Unexpected destination link")
    old, dest = old.resolve(), dest.resolve()
    if old in dest.parents or dest.exists():
        raise ValueError("Use a separate empty destination")
    backend = backend or MacContainer(old)
    data, audio = old / "data", old / "audio"
    with exclusive(old), reservation(old, backend) as ledger:
        if ledger.exists():
            raise ValueError("Recover the existing transfer first")
        cfg, family = profile(old, docker_ma)
        if any(p.is_symlink() for p in (data, audio, data / DB, data / BINDING, data / "config.json")):
            raise ValueError("Unsupported link")
        if (data / "uploads").exists() and any((data / "uploads").iterdir()):
            raise ValueError("Finish outstanding imports first")
        initial = backend.inspect()
        with readonly(data) as db:
            preflight(db, cfg["timezone"])
        required = sum(p.stat().st_size for p in old.rglob("*") if p.is_file())
        if shutil.disk_usage(dest.parent).free < required + 16 * 1024**2:
            raise ValueError("Insufficient disk space")
        journal = dest.with_name(dest.name + ".handoff.json")
        if journal.exists():
            raise ValueError("Existing transfer journal")
        transfer = secrets.token_hex(32)
        record = dict(phase="copying", target=str(dest), transfer=transfer, initial=initial)
        checkpoint(ledger, record)
        write(journal, initial)
        log_event("migration.parking", restart=initial["restart"])
        try:
            backend.suspend(initial)
            with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
                work = Path(temp) / "preview"
                work.mkdir(mode=0o700)
                before = fingerprint(data, audio)
                with readonly(data) as source, closing(sqlite3.connect(work / DB)) as target:
                    preflight(source, cfg["timezone"])
                    source.backup(target)
                    # Browser grants and updater liveness do not cross deployments.
                    target.executemany("DELETE FROM state WHERE key=?", [(k,) for k in (ACK, HEARTBEAT, RESET_KEY)])
                    target.execute("DELETE FROM state WHERE substr(key,1,?)=?", (len(SESSION_PREFIX), SESSION_PREFIX))
                    target.commit()
                (work / DB).chmod(0o600)
                if (data / BINDING).exists():
                    if not read_binding(data / BINDING):
                        raise ValueError("Invalid speaker binding")
                    shutil.copy2(data / BINDING, work / BINDING)
                shutil.copytree(audio, work / "audio", symlinks=True)
                write(work / "config.json", cfg)
                settings = dict(identity=secrets.token_hex(32), family=family, handoff=transfer)
                write(work / "settings.json", settings)
                from cuckoocue.installation import Installation
                Installation.load(work).verify(initialize=True)
                if (fingerprint(work, work / "audio") != before or fingerprint(data, audio) != before
                        or profile(old, docker_ma) != (cfg, family)):
                    raise ValueError("Source changed during backup")
                write(work / "source.json", dict(fingerprint=before, docker_ma=docker_ma, initial=initial, transfer=transfer))
                backend.check(initial)
                if dest.exists():
                    raise FileExistsError(dest)
                work.rename(dest)
                checkpoint(ledger, dict(record, phase="prepared"))
            log_event("migration.verified", port=cfg["port"])
        except Exception as exc:
            log_event("migration.interrupted", reason=type(exc).__name__)
            if not dest.exists():
                backend.restore(initial)
                journal.unlink(missing_ok=True)
                ledger.unlink()
            raise


def rollback(old, dest, *, backend=None):
    """Idempotent retirement. Never resume the source before fencing the copy."""
    if dest.is_symlink() or dest.is_junction():
        raise ValueError("Unexpected destination link")
    old, dest = old.resolve(), dest.resolve()
    backend = backend or MacContainer(old)
    journal = dest.with_name(dest.name + ".handoff.json")
    with exclusive(old), reservation(old, backend) as ledger:
        if not ledger.exists() and (dest / "retired-config.json").is_file() and not (dest / "config.json").exists():
            return
        record = check_record(ledger, dest)
        initial = record["initial"]
        if not dest.exists():
            if record["phase"] != "copying":
                raise ValueError("Missing target")
        else:
            with ownership(dest):
                retired = dest / "retired-config.json"
                if not retired.exists():
                    verify_copy(old, dest, backend, record)
                    checkpoint(ledger, dict(record, phase="retiring"))
                    (dest / "activation.json").unlink(missing_ok=True)
                    (dest / "config.json").rename(retired)
                elif (record["phase"] != "retiring" or (dest / "config.json").exists()
                      or (dest / "activation.json").exists()
                      or read(dest / "source.json")["transfer"] != record["transfer"]):
                    raise ValueError("Conflicting retirement record")
        backend.restore(initial)
        journal.unlink(missing_ok=True)
        ledger.unlink()
        log_event("migration.rolled_back")
