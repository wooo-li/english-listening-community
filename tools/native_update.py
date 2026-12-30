"""Verified native offers, staged updates and offline launch recovery."""
import asyncio
from contextlib import closing
import hashlib
import http.client
import native_feed
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from uuid import uuid4

from aiohttp import web

from cuckoocue.installation import Installation
from cuckoocue import update_network as network
from cuckoocue.update_protocol import verify_signature, select
from cuckoocue import paired_feed
from cuckoocue.native import deployment_for, ownership, file_lock
from listening import __version__, download_progress
from listening.cutover import JOB, committed, transition, worker_live
from listening.eventlog import log_event
from listening.releases import compare_release
from listening.store import Store
from listening.upgrade import COMPATIBILITY, FINISHED, exchange
from native_host import request
from pre_upgrade import pre_upgrade

KEY = Path(__file__).with_name("preview.pem")
ACTIVE = "native:build"
BINARY = "CuckooCue Server" if sys.platform == "darwin" else ("server.exe" if os.name == "nt" else "server")
ENV = {"PYINSTALLER_RESET_ENVIRONMENT": "1"}
# A payload launched by the old 5.0 supervisor must keep using its original
# staging layout until the owner runs the new installer once.
if native_feed.PAIRED:
    if sys.argv[1:2] in (["--run"], ["--stage"]):
        native_feed.PAIRED = os.environ.get("CUCKOOCUE_PAIR_LAUNCHER") == "1"
    else:
        ENV["CUCKOOCUE_PAIR_LAUNCHER"] = "1"
# The signed one-file program may need to unpack on a slow disk. During
# this probe the old service is still live and renews the lease every 5s.
IDENTITY_TIMEOUT = 60


class IdentityProbeTimeout(TimeoutError):
    # Report this specific failure across the isolated --stage boundary.
    exit_code = 124


def version_order(version):
    match = re.fullmatch(r"5\.(\d{1,4})\.(\d{1,4})(?:\.dev(\d{1,6})|rc([1-9]\d{0,3}))?", version)
    if not match:
        raise ValueError("Invalid native version")
    minor, patch, development, candidate = match.groups()
    return int(minor), int(patch), int(development) if development else 1000000 + int(candidate or 10000)


def trust():
    return digest(KEY) if KEY.is_file() else "unsigned"


def reinstall(root, version, key, protocol):
    """Called by the installed launcher before replacing protected program files."""
    if key != trust() or str(COMPATIBILITY) != protocol or version_order(version) < version_order(__version__):
        raise ValueError("Incompatible launcher or trust change")
    if not any((root / item).exists() for item in ("config.json", "settings.json", "listening.sqlite3")):
        return
    from native_host import status
    info = status(root)
    if info.get("trust") and info["trust"] != key:
        raise ValueError("Unexpected installed trust anchor")
    if info.get("error") or info["phase"] == "needs_help" or (info["phase"] and info["phase"] not in FINISHED):
        raise ValueError("Repair existing installation first")
    if (root / "paired.sqlite3").exists():
        import native_paired
        current = native_paired.journal(root).status()
        if current["phase"] not in {"idle", "done", "rolled_back"} or version_order(version) < version_order(current["active"].version):
            raise ValueError("Active paired version requires repair or newer installer")
    if info["active"]:
        attempt, chosen = info["active"]
        verified_binary(slot(root, attempt), chosen)
        if version_order(version) < version_order(chosen):
            raise ValueError("Installer predates active version")


def remember_stable(root, data):
    """Persist signed offers including withdrawals, independently of the active slot."""
    from native_host import private_json
    native_feed.check(data)
    path = root / "accepted-offer.json"
    version = version_order(data["version"])
    with file_lock(root / "offer.lock"):
        if path.exists():
            previous = json.loads(path.read_bytes())
            if previous == data:
                return
            last = version_order(previous["version"])
            if version < last or data["serial"] <= previous["serial"]:
                raise ValueError("Older or conflicting update notice")
            # Only a withdrawal can supersede the same version.
            if version == last and (previous["sha256"] != data["sha256"]
                                    or previous["bytes"] != data["bytes"]
                                    or previous["withdrawn"] or not data["withdrawn"]):
                raise ValueError("Replacement or reinstated update")
        if (getattr(sys, "frozen", False) and data["version"] == __version__
                and not data["withdrawn"] and digest(Path(sys.executable)) != data["sha256"]):
            raise ValueError("Installed version differs from update source")
        private_json(path, data)
        log_event("upgrade.stable_notice", version=data["version"], serial=data["serial"],
                  withdrawn=data["withdrawn"], issued=data["issued"])


def confirm_stable(root, version, pinned):
    data = native_feed.latest(manifest)
    remember_stable(root, data)
    if data["withdrawn"] or data["version"] != version or data["sha256"] != pinned:
        raise ValueError("Update offer changed before switching")
    return data


def accept_offer(root, data):
    # Never accept a different payload for a version we have already observed.
    native_feed.check(data)
    name = data["version"]
    if version_order(name) <= version_order(__version__):
        raise ValueError("Not a forward update")
    if native_feed.CHANNEL == "stable":
        remember_stable(root, data)
        if data["withdrawn"]:
            raise ValueError("Withdrawn update")
        return
    path = root / "accepted-offer.json"
    with file_lock(root / "offer.lock"):
        if path.exists():
            before = json.loads(path.read_text())
            if (version_order(name) < version_order(before["version"]) or
                    (name == before["version"] and data["sha256"] != before["sha256"])):
                raise ValueError("Preview rollback or replacement")
        from native_host import private_json
        private_json(path, dict(version=name, sha256=data["sha256"]))


def bootstrap(root):
    if sys.platform != "darwin" and getattr(sys, "frozen", False):
        return Path(sys.executable)
    return root / BINARY


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def runtime_machine():
    # Windows on Arm can run the x64 package under emulation.
    if sys.platform == "win32":
        import sysconfig
        if sysconfig.get_platform() == "win-amd64":
            return "AMD64"
    return platform.machine()


def identity(version=__version__):
    return f"cuckoocue-{native_feed.CHANNEL}/{sys.platform}/{runtime_machine()}/{COMPATIBILITY}/{version}/{digest(KEY)}"


def manifest(folder):
    path = folder / "manifest.json"
    if path.stat().st_size > 4096 or (folder / "manifest.sig").stat().st_size > 8192:
        raise ValueError("Manifest too large")
    raw = path.read_bytes()
    verify_signature(raw, folder / "manifest.sig", KEY)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Invalid build")
    version = data.get("version")
    pattern = r"5\.[0-9]{1,4}\.[0-9]{1,4}"
    if native_feed.CHANNEL == "candidate":
        pattern += r"rc[1-9][0-9]{0,3}"
    if (not isinstance(version, str) or not re.fullmatch(pattern, version)
            or data.get("identity") != identity(version)
            or not re.fullmatch("[a-f0-9]{64}", str(data.get("sha256")))):
        raise ValueError("Unsupported preview")
    return data


def slot(root, attempt):
    if not isinstance(attempt, str) or not re.fullmatch("[a-f0-9]{32}", attempt):
        raise ValueError("Invalid slot")
    return root / "builds" / attempt


def verified_binary(folder, version):
    data = manifest(folder)
    binary = folder / BINARY
    native_feed.check(data, installed=True)
    if binary.is_symlink() or binary.stat().st_size != data["bytes"]:
        raise ValueError("Invalid program file")
    if version != data["version"] or digest(binary) != data["sha256"]:
        raise ValueError("Unexpected preview contents")
    return binary


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _sync_build_file(path):
    # Windows may still hold the one-file EXE briefly after --identity exits.
    # Retry only the open, never a failed fsync or an already attempted rename.
    for attempt in range(7):
        try:
            stream = path.open("r+b")
            break
        except PermissionError:
            if os.name != "nt" or path.name != BINARY or attempt == 6:
                raise
            time.sleep(0.05 * 2**attempt)
    with stream:
        os.fsync(stream.fileno())


def _publish_build(pending, target):
    """Persist the signed build before the worker can acknowledge staging."""
    # Both sources need all three files on the next boot. The download's
    # partial-file flush alone covers neither metadata nor final permissions.
    for name in ("manifest.json", "manifest.sig", BINARY):
        _sync_build_file(pending / name)

    if os.name == "nt":
        # Windows has no POSIX directory fsync. Request a write-through
        # rename on the same volume, without replacing an existing slot.
        import ctypes
        from ctypes import wintypes
        move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        move.restype = wintypes.BOOL
        MOVEFILE_WRITE_THROUGH = 0x8
        if not move(str(pending), str(target), MOVEFILE_WRITE_THROUGH):
            raise ctypes.WinError(ctypes.get_last_error())
        return

    _sync_directory(pending)
    pending.rename(target)
    _sync_directory(target.parent)
    _sync_directory(target.parent.parent)  # builds/ may itself be new.
    if sys.platform == "darwin":
        # Flush the device cache after the file and directory syncs.
        import fcntl
        with (target / BINARY).open("r+b") as stream:
            fcntl.fcntl(stream.fileno(), fcntl.F_FULLFSYNC)


def stage(root, version, attempt, pinned=None, progress=None):
    if native_feed.PAIRED:
        import native_paired
        return native_paired.stage(root, version, pinned, progress)
    target = slot(root, attempt)
    folder = target.with_suffix(".pending")
    folder.mkdir(mode=0o700, parents=True)
    if native_feed.CHANNEL == "stable":
        if not pinned or not re.fullmatch("[a-f0-9]{64}", pinned):
            raise ValueError("Stable updates require a pinned online offer")
        native_feed.download(folder, manifest, BINARY, version, pinned, progress,
                             observe=lambda notice: remember_stable(root, notice))
    elif pinned and not pinned.startswith("local-"):
        native_feed.download(folder, manifest, BINARY, version, pinned, progress)
    else:
        for name in ("manifest.json", "manifest.sig", BINARY):
            shutil.copyfile(root / "updates" / name, folder / name)
    data = manifest(folder)
    if not pinned or data["sha256"] != pinned.removeprefix("local-"):
        raise ValueError("Staged payload changed")
    accept_offer(root, data)
    binary = verified_binary(folder, version)
    binary.chmod(0o700)
    try:
        reported = subprocess.check_output([binary, "--identity"], text=True,
                                           timeout=IDENTITY_TIMEOUT, env={**os.environ, **ENV})
    except subprocess.TimeoutExpired:
        raise IdentityProbeTimeout from None
    if reported.strip() != identity(version):
        raise ValueError("Unexpected build identity")
    # Time-limited preview and candidate offers can expire during unpacking.
    native_feed.check(data)
    try:
        _publish_build(folder, target)
    except OSError as exc:
        log_event("upgrade.build_sync_failed", level="ERROR", version=version,
                  error_type=type(exc).__name__, errno=exc.errno)
        raise


def worker(root, job_id, version, attempt, pinned=None):
    # A late helper must never acknowledge a replacement job or renew an expired lease.
    layout = Installation.load(root).verify()
    with closing(Store(layout.database)) as store:
        expected = dict(id=job_id, version=version, attempt=attempt)
        def acknowledge(before, after):
            with store.write_transaction() as db:
                job = store.get(JOB)
                if job != dict(expected, phase=before) or not worker_live(store):
                    raise RuntimeError("Stale helper")
                if after == "downloading":
                    download_progress.record(store, db, job)
                db.execute("UPDATE state SET value=? WHERE key=?",
                           (json.dumps(dict(expected, phase=after)), JOB))
            exchange(store, {})
        acknowledge("checking", "downloading")
        last = 0.0
        def progress(count, total):
            nonlocal last
            now = time.monotonic()
            if count != total and last and now - last < 1:
                return
            with store.write_transaction() as db:
                if store.get(JOB) != dict(expected, phase="downloading") or not worker_live(store):
                    raise RuntimeError("Stale download")
                download_progress.record(store, db, expected, dict(received=count, total=total))
            exchange(store, {})
            last = now

        def notify(detail):
            exchange(store, dict(id=job_id, version=version, network_attempt=attempt, network=detail))
        token = network.observer.set(notify)
        try:
            stage(root, version, attempt, pinned, progress)
        finally:
            network.observer.reset(token)
        acknowledge("downloading", "backup")


class NativeUpdates:
    paired = native_feed.PAIRED
    # --run inherits the pairing marker only from a 5.1+ supervisor.
    legacy_launcher = native_feed.CHANNEL == "stable" and not paired

    def __init__(self, root, enabled=False):
        self.root = root
        self.enabled = enabled
        self.task = None
        self.handoff = False
        self.stopping = False
        self.offer = self.pinned = None
        self.generation = 0

    def available(self):
        return self.enabled and KEY.is_file() and bootstrap(self.root).is_file()

    def accepts(self, version):
        return self.available() and version == self.offer

    async def latest(self, request):
        self.generation += 1
        generation = self.generation
        self.offer = self.pinned = None
        online = native_feed.CHANNEL == "stable" or (
            native_feed.CHANNEL == "preview" and (self.root / "online.enabled").is_file())
        status, latest = "unavailable", None
        problem = None
        if self.available():
            try:
                folder = self.root / "updates"
                if native_feed.PAIRED:
                    import native_paired
                    data = await asyncio.to_thread(native_paired.latest, self.root)
                else:
                    data = (await asyncio.to_thread(native_feed.latest, manifest) if online
                            else await asyncio.to_thread(manifest, folder))
                    native_feed.check(data)
                version = data["version"]
                comparison = compare_release(__version__, version)
                if native_feed.CHANNEL == "stable" and not native_feed.PAIRED:
                    await asyncio.to_thread(remember_stable, self.root, data)
                if native_feed.CHANNEL == "stable":
                    if data["withdrawn"]:
                        comparison, version = "withdrawn", None
                if comparison == "new":
                    if native_feed.CHANNEL != "stable":
                        await asyncio.to_thread(accept_offer, self.root, data)
                    if generation == self.generation:
                        if native_feed.PAIRED:
                            self.pinned = select(data, native_paired.journal(self.root).target).manifest
                        else:
                            self.pinned = data["sha256"] if online else "local-" + data["sha256"]
                        self.offer = version
                elif native_feed.CHANNEL != "stable":
                    receipt = self.root / "accepted-offer.json"
                    if receipt.exists():
                        before = json.loads(receipt.read_text())
                        if before["version"] == version and before["sha256"] != data["sha256"]:
                            raise ValueError("Changed payload")
                status, latest = comparison, version
            except network.UpdateError as exc:
                problem, status = exc.detail, "offline"
            except FileNotFoundError:
                status = "unavailable"
            except (OSError, http.client.HTTPException):
                status = "offline" if online else "unavailable"
            except (ValueError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError):
                status = "invalid"
            if latest is None:
                log_event("upgrade.preview_unavailable", reason=status)
        if generation != self.generation:
            status, latest = "unavailable", None
        return web.json_response({**({"network": problem} if problem and generation == self.generation else {}),
                                  "latest": latest, "preview": native_feed.CHANNEL != "stable", "native": True, "online": online, "status": status})

    def begin(self, store, job):
        self.stopping = False
        self.task = asyncio.create_task(self.prepare(store, job, self.pinned))

    async def close(self):
        self.stopping = True
        if self.task:
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    async def prepare(self, store, job, pinned=None):
        attempt = uuid4().hex
        def report(**fields):
            result = exchange(store, dict(id=job["id"], version=job["version"], **fields))
            if not result or result["id"] != job["id"] or result.get("attempt") != attempt:
                raise RuntimeError("Stale update")
            return result

        async def confirm(function, *args, **kwargs):
            # Refresh the lease while the last pinned notice is being rechecked.
            async with asyncio.timeout(60):
                task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
                try:
                    while not task.done():
                        if not await asyncio.wait({task}, timeout=8):
                            if self.stopping or not worker_live(store):
                                raise RuntimeError("Confirmation lease expired")
                            report()
                    return task.result()
                finally:
                    task.cancel()

        try:
            report(phase="checking", attempt=attempt)
            process = await asyncio.create_subprocess_exec(
                sys.executable, "--stage", self.root, job["id"], job["version"], attempt, *([pinned] if pinned else []), env={**os.environ, **ENV})
            try:
                async with asyncio.timeout(1800 if pinned else 35):
                    while process.returncode is None:
                        try:
                            await asyncio.wait_for(process.wait(), timeout=5)
                        except TimeoutError:
                            if self.stopping or not worker_live(store):
                                raise RuntimeError("Download lease expired")
                            report()
                    if process.returncode == IdentityProbeTimeout.exit_code:
                        raise IdentityProbeTimeout
                    if process.returncode:
                        raise ValueError("Staging failed")
                if store.get(JOB) != dict(job, attempt=attempt, phase="backup") or not worker_live(store):
                    raise RuntimeError("No matching acknowledgement")
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            log_event("upgrade.preview_staged", version=job["version"])
            # Network work must finish before the scheduler is asked to pause.
            notice = None
            if native_feed.PAIRED:
                import native_paired
                ledger = native_paired.journal(self.root)
                notice = await confirm(paired_feed.refresh, ledger, version=job["version"], pinned=pinned)
            elif native_feed.CHANNEL == "stable":
                notice = await confirm(confirm_stable, self.root, job["version"], pinned)
            report(phase="switching")
            async with asyncio.timeout(32):
                while True:
                    reply = report()
                    ack = reply["_ack"] or {}
                    if ack.get("id") == job["id"] and ack.get("attempt") == attempt:
                        if ack["result"] != "ready":
                            report(phase="busy")
                            return
                        break
                    await asyncio.sleep(.25)
            layout = Installation.load(self.root).verify()
            if layout.database != store.path.resolve():
                raise RuntimeError("Backup target changed")
            config = layout.config
            def backup():
                try:
                    return pre_upgrade(config, deployment=deployment_for(config))
                except SystemExit as exc:
                    if exc.code == 75:
                        return False
                    raise RuntimeError("Preflight failed") from None
            snapshot = await asyncio.to_thread(backup)
            if not snapshot:
                report(phase="busy")
                return
            store.set("native:backup", dict(id=job["id"], version=job["version"], attempt=attempt,
                                            path=str(snapshot)))
            if native_feed.PAIRED:
                ledger.prepare(store.get(JOB), select(notice, ledger.target), snapshot)
                accepted = not self.stopping and committed(report(commit=attempt))
                if not accepted:
                    ledger.cancel_uncommitted(report(phase="busy"))
                    return
            elif notice is not None:
                native_feed.check(notice)
                with file_lock(self.root / "offer.lock"):
                    current = json.loads((self.root / "accepted-offer.json").read_bytes())
                    if current != notice:
                        raise ValueError("Updated notice during backup")
                    accepted = not self.stopping and committed(report(commit=attempt))
            else:
                accepted = not self.stopping and committed(report(commit=attempt))
            if not accepted:
                report(phase="busy")
                return
            self.handoff = True
            log_event("upgrade.preview_committed", version=job["version"])
            asyncio.get_running_loop().call_soon(self.shutdown)
        except Exception as exc:
            if native_feed.CHANNEL == "stable":
                self.offer = self.pinned = None
            if isinstance(exc, network.UpdateError) and worker_live(store):
                report(network=exc.detail, network_attempt=attempt)
            if isinstance(exc, IdentityProbeTimeout):
                log_event("upgrade.identity_timeout", level="ERROR", version=job["version"],
                          timeout_seconds=IDENTITY_TIMEOUT)
            else:
                log_event("upgrade.preview_failed", reason=type(exc).__name__)
            if native_feed.PAIRED:
                current = store.get(JOB) or {}
                if current.get("attempt") == attempt and committed(current):
                    self.handoff = True
                    asyncio.get_running_loop().call_soon(self.shutdown)
                    return
                import native_paired
                ledger = native_paired.journal(self.root)
                result = report(phase="failed")
                if ledger.path.exists():
                    ledger.cancel_uncommitted(result)
            else:
                report(phase="failed")

    @staticmethod
    def shutdown():
        raise web.GracefulExit()


def launch(binary, root):
    return subprocess.Popen([binary, "--run", root], env={**os.environ, **ENV})


def ready(child, root, version, *, paired=False):
    settings = json.loads((root / "settings.json").read_text())
    expected = hashlib.sha256(settings["identity"].encode()).hexdigest()
    port = json.loads((root / "config.json").read_text())["port"]
    until = time.monotonic() + 35
    while child.poll() is None and time.monotonic() < until:
        try:
            health = request(f"http://127.0.0.1:{port}/health")
            if isinstance(health, dict) and health.get("status") == "ok" and health.get("instance") == expected:
                return health.get("version") == version and (not paired or health.get("updater") == version)
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
        time.sleep(.25)
    return False


def finish(store, job, phase):
    # Select the next boot image and release the scheduler fence atomically.
    with store.write_transaction() as db:
        if store.get(JOB) != job or not committed(job):
            raise RuntimeError("Lost handoff")
        if phase == "done":
            db.execute("INSERT OR REPLACE INTO state(key,value) VALUES(?,?)",
                       (ACTIVE, json.dumps([job["attempt"], job["version"]])))
        updated = transition(job, dict(id=job["id"], version=job["version"],
                                       finish=job["attempt"], phase=phase), True, None)
        db.execute("UPDATE state SET value=? WHERE key=?", (json.dumps(updated), JOB))


def confirmed_selection(store, job, phase, prior):
    # An exception can occur after COMMIT. Read an independent snapshot before
    # deciding whether to keep the child. Never create a missing database.
    uri = store.path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        rows = dict(db.execute("SELECT key,value FROM state WHERE key IN (?,?)", (JOB, ACTIVE)))
    current = json.loads(rows[JOB])
    active = json.loads(rows.get(ACTIVE, "null"))
    expected = [job["attempt"], job["version"]] if phase == "done" else prior
    if current == dict(job, phase=phase) and active == expected:
        return True
    if current == job and active == prior:
        return False
    raise RuntimeError("Uncertain update selection")


def reap(child, root):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    with ownership(Installation.load(root).data):
        pass


def trial(root, store, job, previous, old_version, activate):
    # On a cold restart the previous slot is still authoritative until finish().
    choices = [(previous, old_version, "rolled_back")]
    if activate:
        try:
            candidate = verified_binary(slot(root, job["attempt"]), job["version"])
            choices.insert(0, (candidate, job["version"], "done"))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    prior = store.get(ACTIVE)
    for binary, version, outcome in choices:
        try:
            child = launch(binary, root)
        except OSError:
            continue
        selected = False
        try:
            try:
                healthy = ready(child, root, version)
            except (KeyError, OSError, ValueError, TypeError):
                healthy = False
            if not healthy or child.poll() is not None:
                continue
            try:
                finish(store, job, outcome)
            except (sqlite3.Error, OSError) as exc:
                log_event("native.update.finish_failed", version=version, phase=outcome,
                          error_type=type(exc).__name__)
                if not confirmed_selection(store, job, outcome, prior):
                    if outcome == "done":
                        continue
                    raise
            selected = True
            print("native.update." + outcome, file=sys.stderr)
            return child
        finally:
            if not selected:
                reap(child, root)
    exchange(store, {"id": job["id"], "phase": "needs_help"})
    print("native.update.needs_help", file=sys.stderr)
    return None


def supervise(root, serve):
    # A crash before accepting a candidate cannot change the selected slot.
    # Only builds provisioned with a trust anchor use a supervisor.
    layout = Installation.load(root)
    with ownership(layout.data):
        from cuckoocue.native import require_active
        require_active(layout.data)
        layout.verify(initialize=True)
        with closing(Store(layout.database)) as db:
            job = db.get(JOB) or {}
            anchor = db.get("native:trust")
            if (job.get("phase") == "needs_help" or (anchor and anchor != trust())
                    or (not KEY.is_file() and (db.get(ACTIVE) is not None or committed(job)))):
                raise ValueError("Repair required before startup")
            if KEY.is_file() and not anchor:
                db.set("native:trust", trust())
    if not KEY.is_file() and native_feed.CHANNEL != "preview":
        raise ValueError("Stable launcher requires the distribution key")
    if not KEY.is_file():
        return serve(root, NativeUpdates(root))
    with file_lock(root / "manager.lock"):
        if native_feed.PAIRED:
            import native_paired
            return native_paired.supervise(root)
        activate = False
        while True:
            with ownership(layout.data), closing(Store(layout.verify().database)) as db:
                job = db.get(JOB) or {}
                if job.get("phase") == "needs_help":
                    return
                active = db.get(ACTIVE)
                previous, version = bootstrap(root), __version__
                if active is not None:
                    if not isinstance(active, list) or len(active) != 2:
                        raise ValueError("Invalid active build")
                    version = active[1]
                    try:
                        previous = verified_binary(slot(root, active[0]), version)
                    except (ValueError, OSError, subprocess.SubprocessError):
                        if job:
                            exchange(db, {"id": job["id"], "phase": "needs_help"})
                        print("native.update.selected_build_invalid", file=sys.stderr)
                        return
                if job and not committed(job) and job["phase"] not in FINISHED:
                    exchange(db, {"id": job["id"], "phase": "failed"})
            if committed(job):
                with closing(Store(layout.verify().database)) as db:
                    child = trial(root, db, job, previous, version, activate)
                    if child is None:
                        return
            else:
                child = launch(previous, root)
            code = child.wait()
            if code != 75:
                raise SystemExit(code)
            activate = True
