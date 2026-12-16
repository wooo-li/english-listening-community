"""Finder and launchd adapters for the shared native host."""
import fcntl
from http.server import HTTPServer
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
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


def verified(root):
    return host.verified(root, request=request)


def start(root):
    binary = root / "CuckooCue Server"
    if binary.exists() and getattr(sys, "frozen", False):
        from native_update import reinstall, trust, COMPATIBILITY, __version__
        reinstall(root, __version__, trust(), str(COMPATIBILITY))
        if subprocess.check_output([binary, "--version"], timeout=30, text=True).strip() != __version__:
            raise ValueError("Existing bootstrap requires explicit replacement")
    if not binary.exists():
        temp = binary.with_suffix(".new")
        shutil.copyfile(sys.executable, temp)
        temp.chmod(0o700)
        temp.replace(binary)
    url = verified(root)
    if not url:
        apply_agent(LABEL, agent(root))
        for _ in range(80):
            url = verified(root)
            if url:
                return url
            time.sleep(.25)
        raise RuntimeError("Server not ready")
    return url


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
