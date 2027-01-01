"""Host worker for user-requested upgrades of one CuckooCue Compose installation."""
import argparse
import hashlib
import http.client
from contextlib import contextmanager
import io
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import threading
from uuid import uuid4
from urllib.request import Request
from zipfile import ZipFile

# Source scripts, standalone kits and the signed worker have different entry points.
if __name__ == "__main__" and not getattr(sys, "frozen", False):
    here = Path(__file__).resolve().parent
    if (here / "update_network.py").is_file():
        sys.path.insert(0, str(here))
    elif (here.parent / "cuckoocue" / "update_network.py").is_file():
        sys.path.insert(0, str(here.parent))
if Path(__file__).with_name("update_network.py").is_file():
    import update_network as network
else:
    from cuckoocue import update_network as network

urlopen = network.urlopen

SERVICE = "listening-service"
IMAGE = "ghcr.io/wooo-li/cuckoocue"
REPO = "wooo-li/english-listening-community"
VERSION = r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}"
PREFLIGHT = Path(__file__).with_name("pre_upgrade.py")
LOG = logging.getLogger("cuckoocue.update")


def published_target(version, major="3"):
    if not isinstance(version, str) or major not in {"3", "5"} or not version.startswith(major + ".") or not re.fullmatch(VERSION, version):
        raise ValueError("Invalid release")

    def listing():
        with urlopen(Request(f"https://api.github.com/repos/{REPO}/releases?per_page=100",
                             headers={"Accept": "application/vnd.github+json"}), timeout=20) as response:
            return json.load(response)
    releases = network.retry("release", listing)
    # This worker also ships as a standalone script without application imports.
    if major == "5" and not isinstance(releases, list):
        releases = [releases]
    if isinstance(releases, list):
        valid = {}
        for item in releases:
            if not isinstance(item, dict) or not isinstance(item.get("tag_name"), str):
                continue
            tag = item["tag_name"]
            if (not re.fullmatch("v" + VERSION, tag) or not tag.startswith("v" + major + ".")
                    or item.get("draft") is not False or item.get("prerelease") is not False):
                continue
            name = network.compose_kit(tag[1:]) + ".zip"
            url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
            assets = item.get("assets", [])
            if not isinstance(assets, list):
                continue
            matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
            if len(matches) != 1:
                continue
            asset = matches[0]
            if (asset.get("state") != "uploaded" or asset.get("browser_download_url") != url
                    or type(asset.get("size")) is not int or asset["size"] <= 0):
                continue
            if major == "5" and (
                    asset["size"] > 2_000_000 or not re.fullmatch("sha256:[a-f0-9]{64}", str(asset.get("digest")))
                    or any(isinstance(a, dict) and str(a.get("name")).startswith("CuckooCue-Compose-") for a in assets)):
                continue
            valid[tuple(map(int, tag[1:].split(".")))] = item
        if not valid:
            raise ValueError("No published kit for this channel")
        release = valid[max(valid)]
    else:
        release = releases
    if release["tag_name"] != "v" + version or release["draft"] or release["prerelease"]:
        raise ValueError("Release is no longer the latest stable version")
    kit = network.compose_kit(version)
    asset = next(a for a in release["assets"] if isinstance(a, dict) and a.get("name") == kit + ".zip")
    url = f"https://github.com/{REPO}/releases/download/v{version}/{kit}.zip"

    def kit_bytes():
        with urlopen(url, timeout=30) as response:
            data = response.read(2_000_001)
            if major == "5" and len(data) < asset["size"]:
                raise http.client.IncompleteRead(b"")
            return data
    archive = network.retry("kit", kit_bytes)
    if (len(archive) > 2_000_000 or (major == "5" and len(archive) != asset["size"])
            or "sha256:" + hashlib.sha256(archive).hexdigest() != asset["digest"]):
        raise ValueError("Unexpected installation kit")
    with ZipFile(io.BytesIO(archive)) as files:
        lock = files.getinfo(kit + "/release-image.txt")
        if lock.file_size > 256:
            raise ValueError("Invalid image lock")
        target = files.read(lock).decode("ascii").strip()
    if not re.fullmatch(re.escape(f"{IMAGE}:{version}@sha256:") + "[0-9a-f]{64}", target):
        raise ValueError("Unexpected official image")
    return target


def atomic_write(path, value):
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with f:
            f.write(value)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            os.chmod(f.name, path.stat().st_mode & 0o777)
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def command(*args, data=None, timeout=180, cwd=None):
    return subprocess.run(args, input=data, capture_output=True, text=True,
                          timeout=timeout, cwd=cwd, check=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()


def supports_startup_probes():
    # Existing launchers wait only 90s. Before Engine 25 a 2m interval
    # can delay even the first probe until after that deadline.
    try:
        api = command("docker", "version", "--format", "{{.Server.APIVersion}}", timeout=5)
        return bool(re.fullmatch(r"[0-9]+\.[0-9]+", api)) and tuple(map(int, api.split("."))) >= (1, 44)
    except (ValueError, OSError, subprocess.SubprocessError):
        return False


class Worker:
    def __init__(self, root, settings=".env"):
        self.root = root.resolve()
        self.env = self.root / settings
        self.state = self.root / ".cuckoocue-updater"
        self.state.mkdir(mode=0o700, exist_ok=True)
        self.journal = self.state / "active.json"
        if not (self.root / "compose.yaml").is_file():
            raise ValueError("Select the existing Compose project directory")
        if not self.env.is_file() or self.env.is_symlink() or os.environ.get("EL_IMAGE"):
            raise ValueError("Use the original .env with EL_IMAGE unset in the host environment")

    def compose(self, *args, **kwargs):
        options = [] if "--env-file" in args else ["--env-file", str(self.env)]
        return command("docker", "compose", "--project-directory", str(self.root), *options, *args,
                       cwd=self.root, **kwargs)

    def check_installation(self):
        ref = self.compose("config", "--images", SERVICE)
        if not re.fullmatch(re.escape(IMAGE + ":") + VERSION + r"(@sha256:[0-9a-f]{64})?", ref):
            raise ValueError("Select a standard Compose installation using the official image")

    def exchange(self, fields=None, *, idle_wait=False):
        # The bounded 15s idle wait needs startup margin. Reports and the
        # cutover handshake retain their original timeout and never wait.
        # Keep stdin unchanged: legacy servers require an id for any nonempty
        # update. They ignore the extra CLI argument and reply immediately.
        args = ("--idle-wait",) if idle_wait else ()
        result = self.compose("exec", "-T", SERVICE, "python", "-m", "listening.upgrade", *args,
                              data=json.dumps(fields or {}), timeout=25 if idle_wait else 15)
        return json.loads(result)

    def report(self, job, phase):
        return self.exchange({"id": job["id"], "phase": phase})

    @contextmanager
    def network_lease(self):
        stop = threading.Event()

        def heartbeat():
            while not stop.wait(12):
                try:
                    self.exchange()
                except Exception as error:
                    LOG.warning("Download heartbeat failed (%s)", type(error).__name__)

        thread = threading.Thread(target=heartbeat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()

    def pull(self, target):
        with self.network_lease():
            def fetch():
                try:
                    command("docker", "pull", target, timeout=3600)
                except subprocess.CalledProcessError as exc:
                    network.image_failure(exc.stderr)
                    raise
            network.retry("image", fetch)

    @staticmethod
    def decision(reply, job, attempt):
        if (not reply or reply.get("id") != job["id"] or reply.get("version") != job["version"]
                or reply.get("phase") != "switching" or reply.get("attempt") != attempt
                or reply.get("_expired") or reply.get("_cutover") != 1):
            raise RuntimeError("Update lease changed")
        ack = reply.get("_ack") or {}
        if ack.get("id") == job["id"] and ack.get("attempt") == attempt:
            return ack.get("result")
        return None

    def drain(self, job, attempt):
        deadline = time.monotonic() + 35
        reply = self.exchange({"id": job["id"], "phase": "switching", "attempt": attempt})
        while time.monotonic() < deadline:
            decision = self.decision(reply, job, attempt)
            if decision:
                return decision == "ready"
            time.sleep(1)
            reply = self.exchange()
        return False

    def healthy(self, version):
        ident = self.compose("ps", "-q", SERVICE)
        health = command("docker", "inspect", "-f", "{{.State.Health.Status}}", ident)
        actual = self.compose("exec", "-T", SERVICE, "python", "-m", "listening", "--version")
        return health == "healthy" and actual == version

    def replace_service(self):
        # Engines without fast startup probes may need 120s for the first
        # health check. Give Compose time to observe it before rollback.
        wait = 90 if supports_startup_probes() else 150
        self.compose("up", "-d", "--no-build", "--no-deps", "--pull", "never",
                     "--wait", "--wait-timeout", str(wait), SERVICE, timeout=wait + 70)

    def finish(self, tx, phase):
        job = tx["job"]
        if "attempt" not in tx:
            return self.report(job, phase)
        reply = self.exchange({"id": job["id"], "version": job["version"],
                               "finish": tx["attempt"], "phase": phase})
        if not reply or (reply["id"] == job["id"] and reply["phase"] != phase):
            raise RuntimeError("Could not confirm the update outcome")

    def switch(self, tx, after):
        # Prepared: persist the intent before asking for a durable write fence.
        # No Compose mutation until the reply and the second journal write.
        if "attempt" in tx:
            job, token = tx["job"], tx["attempt"]
            tx["prepared"] = True
            atomic_write(self.journal, json.dumps(tx).encode())
            reply = self.exchange({"id": job["id"], "version": job["version"], "commit": token})
            if (not reply or reply.get("_commit") != 1 or reply.get("id") != job["id"]
                    or reply.get("version") != job["version"] or reply.get("phase") != "switching"
                    or reply.get("committed") != token or reply.get("attempt") != token):
                self.recover()
                return False
            tx.pop("prepared")
        atomic_write(self.journal, json.dumps(tx).encode())
        if "attempt" in tx:
            self.compose("stop", SERVICE)
            if self.compose("ps", "-q", "--status", "running", SERVICE):
                raise RuntimeError("Previous service still running")
        atomic_write(self.env, after)
        self.replace_service()
        return True

    def recover(self):
        tx = json.loads(self.journal.read_text())
        job = tx["job"]
        before = (self.state / "before.env").read_bytes()
        after = (self.state / "after.env").read_bytes()
        if self.env.read_bytes() not in (before, after):
            raise RuntimeError("The installation settings were edited during the update")
        # The journal is kept until the result is delivered. Never undo an
        # already accepted healthy release just because its final reply was lost.
        if tx.get("prepared"):
            # The commit reply may have been lost. Never replace a live service
            # after a denial. A host shutdown may however have removed it.
            if not self.compose("ps", "-q", "--status", "running", SERVICE):
                self.replace_service()
            self.finish(tx, "busy")
        elif tx.get("accepted"):
            if "attempt" in tx and not self.compose("ps", "-q", "--status", "running", SERVICE):
                self.replace_service()
            if not self.healthy(job["version"]):
                raise RuntimeError("Accepted service needs inspection")
            self.finish(tx, "done")
        else:
            atomic_write(self.env, before)
            self.replace_service()
            if not self.healthy(tx["old_version"]):
                raise RuntimeError("Previous service needs inspection")
            self.finish(tx, "rolled_back")
        self.journal.unlink()

    def resolve(self, job, old_ref, old_version):
        return published_target(job["version"], old_version.split(".")[0])

    def preflight_script(self):
        return PREFLIGHT.read_text()

    def install(self, job):
        version = job["version"]
        self.report(job, "checking")
        current = self.compose("ps", "-q", SERVICE)
        old_ref = self.compose("config", "--images", SERVICE)
        old_version = self.compose("exec", "-T", SERVICE, "python", "-m", "listening", "--version")
        if not re.fullmatch(VERSION, old_version) or old_version.split(".")[0] != version.split(".")[0] or tuple(map(int, old_version.split("."))) >= tuple(map(int, version.split("."))):
            raise ValueError("Expected a newer stable version")
        with self.network_lease():
            target = self.resolve(job, old_ref, old_version)
        if not re.fullmatch(re.escape(f"{IMAGE}:{old_version}") + r"(@sha256:[0-9a-f]{64})?", old_ref):
            raise ValueError("Custom installation")
        if command("docker", "inspect", "-f", "{{.Image}}", current) != command("docker", "image", "inspect", "-f", "{{.Id}}", old_ref):
            raise ValueError("Running service does not match the Compose installation")
        before = self.env.read_bytes()
        self.report(job, "downloading")
        self.pull(target)
        # Only releases supporting the same reversible data and worker protocol
        # may be installed here. Breaking migrations use the manual upgrade path.
        probe = "from listening import __version__;from listening.upgrade import COMPATIBILITY;print(__version__, COMPATIBILITY)"
        if command("docker", "run", "--rm", "--network", "none", target, "python", "-c", probe) != version + " 1":
            raise ValueError("Incompatible target")
        if tuple(map(int, version.split("."))) >= (5, 2, 0):
            # No volumes, network or household data. Keep the current server live on failure.
            command("docker", "run", "--rm", "--network", "none", target,
                    "python", "-m", "listening", "--check-audio")
        after = re.sub(rb"(?m)^[ \t]*(?:export[ \t]+)?EL_IMAGE[ \t]*=.*(?:\n|$)", b"", before)
        after = after.rstrip(b"\n") + b"\nEL_IMAGE=" + target.encode() + b"\n"
        atomic_write(self.state / "before.env", before)
        atomic_write(self.state / "after.env", after)
        if self.compose("--env-file", str(self.state / "after.env"), "config", "--images", SERVICE) != target:
            raise ValueError("Compose ignores the image override")
        service_before = json.loads(self.compose("config", "--format", "json"))["services"][SERVICE]
        service_after = json.loads(self.compose("--env-file", str(self.state / "after.env"),
                                                "config", "--format", "json"))["services"][SERVICE]
        if {**service_before, "image": target} != service_after:
            raise ValueError("Changing the image also changes other service settings")
        backup = self.report(job, "backup")
        if not backup or backup["id"] != job["id"] or backup["version"] != version:
            raise RuntimeError("Update request changed")
        # Old servers support offline preflight only. Never downgrade a
        # negotiated handshake to this path on a missing or stale reply.
        if "_cutover" in backup and backup["_cutover"] != 1:
            raise RuntimeError("Unsupported update handshake")
        coordinated = backup.get("_cutover") == 1
        if "_commit" in backup and (not coordinated or backup["_commit"] != 1):
            raise RuntimeError("Unsupported commit handshake")
        attempt = uuid4().hex
        script = self.preflight_script()
        try:
            if coordinated:
                command("docker", "exec", "-i", current, "python", "-", "--check-only", data=script)
                if not self.drain(job, attempt):
                    self.report(job, "busy")
                    return
            self.snapshot = command("docker", "exec", "-i", current, "python", "-", data=script)
            if self.env.read_bytes() != before or self.compose("ps", "-q", SERVICE) != current:
                raise ValueError("Installation changed during the download")
            if not coordinated:
                self.report(job, "switching")
            command("docker", "exec", "-i", current, "python", "-", "--check-only", data=script)
            if coordinated and self.decision(self.exchange(), job, attempt) != "ready":
                self.report(job, "busy")
                return
        except subprocess.CalledProcessError as exc:
            if exc.returncode != 75:
                raise
            self.report(job, "busy")
            return
        tx = {"job": job, "old_version": old_version}
        if backup.get("_commit") == 1:
            # A downgraded target cannot honor a durable fence on startup.
            probe = "from listening.cutover import committed;print(int(callable(committed)))"
            if command("docker", "run", "--rm", "--network", "none", target, "python", "-c", probe) != "1":
                raise RuntimeError("Target cannot honor a committed update")
            tx["attempt"] = attempt
        if not self.switch(tx, after):
            return
        if not self.healthy(version):
            raise RuntimeError("New service did not pass its health check")
        carried = self.exchange()
        if (not carried or carried["id"] != job["id"]
                or ("attempt" in tx and (carried.get("version") != version
                    or carried.get("committed") != attempt or carried.get("phase") != "switching"
                    or carried.get("_commit") != 1))):
            raise RuntimeError("The updated service did not retain the household database")
        tx["accepted"] = True
        atomic_write(self.journal, json.dumps(tx).encode())
        self.recover()

    def tick(self):
        """True means the server already waited, so no extra idle sleep is needed."""
        if self.journal.exists():
            self.recover()
            return
        job = self.exchange(idle_wait=True)
        # Older servers ignore --idle-wait and return null or the last job.
        # Only the new reply may skip the caller's normal retry delay.
        if job == {"_idle": True}:
            return True
        if not job:
            return
        if job["phase"] in {"queued", "checking", "downloading", "backup", "switching"}:
            def notify(detail):
                self.exchange(dict(id=job["id"], version=job["version"], network=detail))
            token = network.observer.set(notify)
            try:
                self.install(job)
            except Exception as exc:
                # Never expose Docker output, environment settings or credentials
                # through the household page or the host log.
                LOG.warning("Update stopped (%s)", type(exc).__name__)
                if self.journal.exists():
                    self.recover()
                else:
                    self.report(job, "failed")
            finally:
                network.observer.reset(token)


def main():

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installation", type=Path)
    parser.add_argument("--windows-engine", choices=("dockerDesktopLinuxEngine", "docker_engine"))
    parser.add_argument("--docker-bin", type=Path)
    args = parser.parse_args()
    if args.docker_bin:
        os.environ["PATH"] = str(args.docker_bin) + os.pathsep + os.environ.get("PATH", "")
    if args.windows_engine:
        os.environ["COMPOSE_PROJECT_NAME"] = "cuckoocue-windows"
        os.environ.pop("DOCKER_CONTEXT", None)
        os.environ["DOCKER_HOST"] = "npipe:////./pipe/" + args.windows_engine
    os.umask(0o077)
    worker = Worker(args.installation, "ports.env" if args.windows_engine else ".env")
    with (worker.state / "worker.lock").open("a") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        validated = False
        while True:
            try:
                if not validated:
                    # At login Docker may still be starting. Do not lose a
                    # pending recovery or exit the host startup task.
                    try:
                        command("docker", "info", "--format", "{{.ServerVersion}}", timeout=10)
                        if not worker.journal.exists():
                            worker.check_installation()
                    except (OSError, subprocess.SubprocessError):
                        time.sleep(8)
                        continue
                    validated = True
                if worker.tick():
                    continue
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                LOG.warning("Update worker waiting (%s)", type(exc).__name__)
                if worker.journal.exists():
                    try:
                        command("docker", "info", "--format", "{{.ServerVersion}}", timeout=10)
                    except (OSError, subprocess.SubprocessError):
                        validated = False
                        time.sleep(8)
                        continue
                    # Stop automatic retries after a rollback itself fails.
                    try:
                        worker.report(json.loads(worker.journal.read_text())["job"], "needs_help")
                    except Exception:
                        pass
                    sys.exit("Recovery requires the installation owner. The previous settings and backup were kept.")
            time.sleep(8)


if __name__ == "__main__":
    main()
