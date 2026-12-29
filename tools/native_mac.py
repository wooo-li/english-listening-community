"""Finder and launchd adapters for the shared native host."""
import fcntl
from http.server import HTTPServer
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

import native_host as host
from mac_installer import discover_bonjour, household_address, request
from mac_login import apply_agent

LABEL = "org.cuckoocue.preview.server"
ROOT = Path.home() / "Library/Application Support/CuckooCue Preview"


def agent(root):
    return dict(ProgramArguments=[str(root / "CuckooCue Server"), "--serve", str(root)],
                WorkingDirectory=str(root), RunAtLoad=True, KeepAlive={"SuccessfulExit": False},
                ThrottleInterval=30, Umask=0o077)


def install(root, base, session, family, docker_ma=False):
    zone = os.path.realpath("/etc/localtime").partition("/zoneinfo/")[2] or "UTC"
    host.install(root, base, session, family, docker_ma, request=request, timezone=zone)


def verified(root, expected=None):
    def probe(url):
        status = request(url)
        if expected and status.get("updater") != expected:
            raise ValueError("Updater not ready")
        return status
    return host.verified(root, request=probe, expected=expected)


def _launch(root, expected=None):
    apply_agent(LABEL, agent(root))
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        # RunAtLoad covers registration, kickstart covers a stopped loaded job.
        # Without -k launchd leaves any running bootstrap alone.
        subprocess.run(["launchctl", "kickstart", f"gui/{os.getuid()}/{LABEL}"],
                       capture_output=True, timeout=30)
    for _ in range(180):
        url = verified(root, expected)
        if url:
            return url
        time.sleep(.25)
    raise RuntimeError("Server not ready")


def _handoff(root, binary):
    """Only replace a pre-pairing launcher, never a selected 5.1+ release."""
    import native_update as update
    from cuckoocue.native import deployment_for, file_lock, ownership
    from pre_upgrade import pre_upgrade

    if not update.native_feed.PAIRED or update.native_feed.CHANNEL != "stable":
        return None
    if (root / "paired.sqlite3").exists() or (root / "paired.enabled").exists():
        return None
    digest = update.digest(Path(sys.executable))
    if update.digest(binary) == digest:
        return None
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    previous = subprocess.check_output([binary, "--identity"], text=True, timeout=60, env=env).strip()
    parts = previous.split("/")
    if len(parts) != 6 or not parts[4].startswith("5.0."):
        return None
    if previous != update.identity(parts[4]):
        raise ValueError("Incompatible installed launcher")
    version = update.__version__
    layout = update.Installation.load(root).verify()
    config = layout.config

    def check(backup):
        update.reinstall(root, version, update.trust(), str(update.COMPATIBILITY))
        try:
            pre_upgrade(config, deployment=deployment_for(config), check_only=not backup)
        except SystemExit as exc:
            raise host.InstallationBusy("Playback blocks installation") from exc

    check(False)
    with tempfile.TemporaryDirectory(dir=root) as folder:
        candidate = Path(folder) / "new"
        shutil.copyfile(sys.executable, candidate)
        candidate.chmod(0o700)
        if update.digest(candidate) != digest:
            raise ValueError("Incomplete launcher copy")
        old = Path(folder) / "previous"
        os.link(binary, old)
        try:
            apply_agent(LABEL, None, unload_only=True)
            with file_lock(root / "manager.lock"), ownership(layout.data):
                check(True)
                candidate.replace(binary)
            return _launch(root, expected=version)
        except Exception:
            if not candidate.exists():
                # Restore the known launcher even if launchd itself is unavailable.
                try:
                    apply_agent(LABEL, None, unload_only=True)
                finally:
                    old.replace(binary)
            _launch(root)
            raise


def start(root):
    binary = root / "CuckooCue Server"
    if binary.is_symlink():
        raise ValueError("Invalid bootstrap")
    if host.native_feed.PAIRED and getattr(sys, "frozen", False) and not (root / "paired.sqlite3").exists():
        from native_paired import activate
        activate(root, installer=True)
    if binary.is_file():
        url = _handoff(root, binary) or verified(root)
        if url:
            return url
        # Relaunch the installed supervisor. It verifies the selected build
        # before serving. Reopening an old DMG must never downgrade it.
    else:
        if (root / "listening.sqlite3").exists():
            raise ValueError("Repair missing bootstrap")
        temp = binary.with_suffix(".new")
        shutil.copyfile(sys.executable, temp)
        temp.chmod(0o700)
        temp.replace(binary)
    return _launch(root)


class Setup(host.Setup):
    def intro(self):
        return self.tr("连接已有 Music Assistant。布谷铃会在你登录 Mac 后自动启动。",
                       "Connect an existing Music Assistant. CuckooCue starts when you log in to this Mac.")

    rpc = staticmethod(lambda *a: request(*a))
    provision = staticmethod(lambda *a: install(*a))
    discover = staticmethod(lambda: discover_bonjour())
    start = staticmethod(lambda root: start(root))


def wizard(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / "installer.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with HTTPServer(("127.0.0.1", 0), Setup) as server:
            server.root = root
            server.origin = f"http://127.0.0.1:{server.server_port}"
            server.prefix = "/" + secrets.token_urlsafe(32)
            server.pending = None
            server.finished = False
            server.timeout = 2
            subprocess.run(["/usr/bin/open", server.origin + server.prefix + "/"], check=True)
            end = time.monotonic() + 1200
            while not server.finished and time.monotonic() < end:
                server.handle_request()


def serve(root, updates):
    return host.serve(root, updates, household_address)
