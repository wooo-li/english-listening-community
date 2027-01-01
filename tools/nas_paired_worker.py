"""Replaceable signed worker. It cannot accept a release or select a boot slot."""
from contextlib import closing
import http.client
import json
import logging
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import urlencode

from cuckoocue import update_network as network
from cuckoocue import paired_feed as feed, update_protocol as protocol
from cuckoocue.update_state import Journal
from compose_update_worker import IMAGE, Worker, atomic_write, command, supports_startup_probes

KEY = Path("/opt/cuckoocue/distribution.pem")
LEGACY_CHECK = "import urllib.request; urllib.request.urlopen('http://127.0.0.1:19098/health',timeout=3)"
PROBE = "/opt/english-listening/listening/healthcheck.py"
WIZARD_CHECK = [
    "CMD-SHELL",
    f'if [ -f {PROBE} ]; then exec python -IS {PROBE} --wizard; '
    f'else exec python -c "{LEGACY_CHECK}"; fi',
]


def refresh_healthcheck(root, project):
    """Update only the generated NAS model, for the next normal server rebuild."""
    path = root / "compose.yaml"
    try:
        if not project or path.is_symlink() or not path.is_file():
            return
        model = json.loads(path.read_bytes())
        service = model["services"]["listening-service"]
        check = service.get("healthcheck")
        if (model["name"] != project + "-v5-runtime"
                or model["volumes"]["data"]["name"] != project + "_v5_data"
                or service["image"] != "${EL_IMAGE:?}"
                or not isinstance(check, dict) or check.get("disable")
                or check.get("test") not in (["CMD", "python", "-c", LEGACY_CHECK], WIZARD_CHECK)):
            return
        # A rollback image can predate the probe. Never mask a failed new check.
        updated = dict(check, test=WIZARD_CHECK)
        if (check.get("interval") in (None, "15s", "30s")
                and check.get("start_period") in (None, "20s", "30s", "90s", "1m30s")
                and "start_interval" not in check and supports_startup_probes()):
            updated.update(interval="2m", start_period="90s")
        if updated == check:
            return
        service["healthcheck"] = updated
        atomic_write(path, json.dumps(model).encode())
    except (KeyError, TypeError, AttributeError, ValueError, OSError) as exc:
        # Retain the existing check if the private model cannot be updated.
        logging.warning("update.healthcheck_unchanged error=%s", type(exc).__name__)


def ledger(root):
    arch = {"aarch64": "arm64", "arm64": "arm64", "x86_64": "amd64"}[platform.machine()]
    return Journal(root / "paired.sqlite3", KEY, "docker-"+arch, os.environ["CC_PROJECT"])


class Engine(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect("/var/run/docker.sock")


def pull_image(pair, progress):
    # Only the local socket, public official repository and signed digest.
    params = urlencode(dict(fromImage=IMAGE, tag="sha256:"+pair.server))
    with closing(Engine("localhost", timeout=120)) as conn:
        conn.request("GET", "/version")
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("Docker unavailable")
        version = json.loads(response.read(65536))["ApiVersion"]
        if not isinstance(version, str) or not all(v.isdecimal() for v in version.split(".")):
            raise ValueError("Unexpected engine version")
        conn.request("POST", f"/v{version}/images/create?{params}", body=b"")
        response = conn.getresponse()
        if response.status != 200:
            network.image_failure(response.read(65536))
            raise RuntimeError("Docker pull failed")
        layers = {}
        deadline = time.monotonic()+3600
        for line in response:
            event = json.loads(line)
            if "error" in event or "errorDetail" in event or time.monotonic() > deadline:
                network.image_failure(event.get("error") or event.get("errorDetail"))
                raise RuntimeError("Download failed")
            # Only count bytes actually reported for a download, never extraction,
            # cached layers, VPN traffic or a guessed sum of incomplete totals.
            count = (event.get("progressDetail") or {}).get("current")
            layer = event.get("id")
            if (event.get("status") == "Downloading" and layer and type(count) is int
                    and count > layers.get(layer, 0)):
                layers[layer] = count
                progress(sum(layers.values()), None)


class PairedWorker(Worker):
    def exchange(self, fields=None, *, idle_wait=False):
        from nas_build import VERSION
        return super().exchange(dict(fields or {}, updater=VERSION), idle_wait=idle_wait)

    def preflight_script(self):
        from nas_build import PREFLIGHT
        return PREFLIGHT

    def resolve(self, job, old_ref, old_version):
        self.ledger = ledger(self.root)
        self.job = job
        feed.enroll(self.ledger, old_version, Path(sys.argv[0]), ref=old_ref)
        self.notice = feed.refresh(self.ledger)
        self.ledger.check_offer(self.notice)
        self.pair = protocol.select(self.notice, self.ledger.target)
        if self.pair.version != job["version"]:
            raise ValueError("Wrong release")
        return feed.image(self.pair)

    def pull(self, target):
        stop = threading.Event()
        def heartbeat():
            while not stop.wait(10):
                try:
                    self.exchange()
                except (OSError, ValueError, subprocess.SubprocessError):
                    logging.warning("update.download_heartbeat_failed")

        def report(component):
            last = None
            def progress(received, total):
                nonlocal last
                now = time.monotonic()
                if last and received != total and now-last < 1.5:
                    return
                self.exchange(dict(id=self.job["id"], version=self.pair.version,
                                   progress=dict(component=component, received=received, total=total)))
                last = now
            return progress

        thread = threading.Thread(target=heartbeat, daemon=True)
        thread.start()
        try:
            worker = feed.cache(self.root, self.notice, self.ledger.target, progress=report("updater"))
            if command(sys.executable, "-I", str(worker), "--identity", timeout=15) != self.pair.version:
                raise ValueError("Wrong updater version")
            progress = report("server")
            progress(0, None)
            network.retry("image", lambda: pull_image(self.pair, progress))
            command("docker", "image", "inspect", "-f", "{{.Id}}", target)
            feed.refresh(self.ledger, version=self.pair.version, pinned=self.pair.manifest)
        finally:
            stop.set()
            thread.join()

    def switch(self, tx, after):
        token = tx["attempt"]
        reply = self.exchange()
        if self.decision(reply, self.job, token) != "ready":
            self.report(self.job, "busy")
            return False
        if not self.snapshot.startswith("Upgrade backup: "):
            raise ValueError("Missing verified backup")
        self.ledger.prepare(reply, self.pair, self.snapshot.removeprefix("Upgrade backup: "))
        try:
            result = self.exchange(dict(id=self.job["id"], version=self.pair.version, commit=token))
        except Exception:
            # A lost commit response is recovered by the original launcher.
            raise SystemExit(76) from None
        if not result or result.get("committed") != token:
            raise SystemExit(76)
        raise SystemExit(75)


def main():
    from nas_build import VERSION
    if sys.argv[1:] == ["--identity"]:
        print(VERSION)
        return
    if len(sys.argv) != 2:
        raise ValueError("Installation directory required")
    worker = PairedWorker(Path(sys.argv[1]))
    worker.check_installation()
    if worker.journal.exists():
        raise ValueError("Finish prior upgrade first")
    print("ready "+VERSION, flush=True)
    if sys.stdin.readline() != "run\n":
        return
    refresh_healthcheck(worker.root, os.getenv("CC_PROJECT"))
    while True:
        try:
            if worker.tick():
                continue
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            logging.warning("update.waiting error=%s", type(exc).__name__)
        time.sleep(5)
