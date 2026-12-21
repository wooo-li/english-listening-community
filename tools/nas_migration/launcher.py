"""Open a local-only NAS migration assistant. The administrator supplies a trusted profile."""
import argparse
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shlex
import subprocess
import sys
import threading
import webbrowser
import zipfile

if __name__ == "__main__":
    # Keep one exception type when invoked as a script or with -m.
    sys.modules["tools.nas_migration.launcher"] = sys.modules[__name__]

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BOOT = """import sys, io, zipfile, base64, os
os.umask(0o077)
with zipfile.ZipFile(io.BytesIO(base64.b64decode(sys.stdin.buffer.readline()))) as z:
    z.extractall('/tmp/code')
sys.path.insert(0,'/tmp/code')
from tools.nas_migration.worker import main
main()
"""


def bundle():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for folder in ("listening", "cuckoocue"):
            for file in (ROOT / folder).rglob("*.py"):
                z.write(file, file.relative_to(ROOT))
        for name in ("tools/container_handoff.py", "tools/nas_migration/worker.py"):
            z.write(ROOT / name, name)
    return base64.b64encode(out.getvalue()) + b"\n"


class Stop(Exception):
    pass


def validate(p):
    if (not isinstance(p.get("lab", False), bool) or not p["docker"].startswith("/")
            or any(not isinstance(p[k], list) for k in ("stop", "projects"))):
        raise ValueError("Invalid NAS profile")
    for name in ("data", "audio", "root", "settings"):
        path = PurePosixPath(p[name])
        if (not path.is_absolute() or len(path.parts) < 3 or ".." in path.parts
                or str(path) != p[name] or any(c in p[name] for c in ',\n\r"')):
            raise ValueError("Expected separate absolute NAS directories")
    paths = [PurePosixPath(p[name]) for name in ("data", "audio", "root", "settings")]
    if any(a.is_relative_to(b) for i,a in enumerate(paths) for j,b in enumerate(paths) if i != j):
        raise ValueError("Overlapping directories")
    if (not re.fullmatch(r"sha256:[a-f0-9]{64}", p["image"])
            or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*", p["host"])
            or not re.fullmatch(r"3\.\d+\.\d+", p["version"])
            or not p["stop"] or not p["projects"]
            or not all(re.fullmatch(r"[\w.-]+", s) for s in [p["ma"], *p["stop"], *p["projects"]])):
        raise ValueError("Incomplete administrator profile")


class Remote:
    def __init__(self, profile):
        validate(profile)
        self.p = profile
        self.payload = bundle()
        self.read_private = profile.get("mixed_owner", False)
        self.identity = hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()

    def cmd(self, *args):
        return ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=10", self.p["host"],
                shlex.join([self.p["docker"], *args])]

    def read(self, *args):
        return subprocess.check_output(self.cmd(*args), stderr=subprocess.DEVNULL, text=True, timeout=25)

    def parked(self):
        p = self.p
        listing = self.read("ps", "-a", "--format",
                            '{{.Names}}|{{.State}}|{{.Label "com.docker.compose.project"}}')
        for line in listing.splitlines():
            name, state, project = line.split("|")
            if (name in p["stop"] or project in p["projects"]) and state not in ("created", "exited"):
                raise Stop("running")

    def check(self):
        self.parked()
        return self.peer()

    def peer(self):
        p = self.p
        info = self.read("inspect", "--type", "container", "--format",
                         "{{.Id}} {{json .Mounts}}", p["ma"])
        cid, mounts = info.strip().split(" ", 1)
        sources = {m["Destination"]: m["Source"] for m in json.loads(mounts) if m["Type"] == "bind"}
        peer = sources.get("/media/english")
        if (peer not in (p["audio"], p["root"] + "/prod/audio")
                or sources.get("/data", "") + "/settings.json" != p["settings"]):
            raise Stop("mount")
        return cid, peer

    def __call__(self, action, progress):
        p = self.p
        survey = action == "survey"
        check = self.peer if survey else self.check
        initial = check()
        label = self.read("image", "inspect", "--format",
                          '{{index .Config.Labels "org.opencontainers.image.version"}}', p["image"])
        if label.strip() != p["version"]:
            raise Stop("invalid")
        args = ["run", "--rm", "-i", "--pull=never", "--network=none", "--read-only",
                "--cap-drop=ALL", "--security-opt=no-new-privileges", "--no-healthcheck",
                "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=288m",
                "--tmpfs", "/legacy/data:rw,nosuid,nodev,noexec,size=256m"]
        if survey:
            del args[-2:]
        if self.read_private:
            # Read-only source traversal for root-owned files under a private NAS UID.
            args.extend(["--cap-add", "DAC_READ_SEARCH"])
        for src, target in ((p["data"], "/legacy/data" if survey else "/original"), (p["audio"], "/legacy/audio"),
                            (initial[1], "/peer"), (p["settings"], "/settings.json"),
                            (p["root"], "/migration")):
            if survey and target == "/migration":
                continue
            flags = "" if target == "/migration" and action != "check" else ",readonly"
            args.extend(["--mount", f"type=bind,src={src},dst={target}{flags}"])
        args.extend(["--entrypoint", "python", p["image"], "-IBc", BOOT, action])
        # No listen port, Docker socket or SSH credential in the data worker.
        # Recheck retirement and the exact MA container at each handoff barrier.
        result = None
        with subprocess.Popen(self.cmd(*args), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as process:
            process.stdin.write(self.payload)
            process.stdin.flush()
            for line in process.stdout:
                event = json.loads(line)
                if "guard" in event:
                    if check() != initial:
                        raise Stop("running")
                    process.stdin.write(self.identity.encode() + b"\n")
                    process.stdin.flush()
                elif "phase" in event:
                    progress(event["phase"])
                elif "error" in event:
                    raise Stop(event["error"])
                else:
                    result = event["result"]
        if process.returncode or result is None:
            raise Stop("access")
        return result


class Wizard:
    def __init__(self, run, description):
        self.run = run
        self.lock = threading.Lock()
        self.state = dict(step="start", busy=False, phase="", error="", **description)

    def start(self, action):
        with self.lock:
            allowed = {"check"}
            if not self.state["error"]:
                allowed.update({"initial": ["prepare"], "active": ["rollback"]}.get(self.state["step"], []))
            if action not in allowed or self.state["busy"]:
                return False
            self.state.update(busy=True, phase="connecting", error="")
            threading.Thread(target=self.execute, args=(action,), daemon=False).start()
            return True

    def execute(self, action):
        def progress(phase):
            with self.lock:
                self.state.update(phase=phase)
        try:
            data = self.run(action, progress)
            result = dict(step=data["stage"], stats=data["stats"], recovered=action != "rollback" and data["stage"] == "retired")
        except Stop as exc:
            result = dict(error=str(exc))
        except Exception:
            result = dict(error="access")
        with self.lock:
            self.state.update(busy=False, phase="", **result)


def serve(wizard):
    token = secrets.token_urlsafe(32)
    page = (HERE / "index.html").read_bytes()
    icon = (ROOT / "listening/static/icons/favicon.svg").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, data, content="application/json"):
            self.send_response(200)
            self.send_header("Content-Type", content)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                             "script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("Host") != server.address:
                return self.send_error(403)
            if self.path == "/":
                return self.send(page, "text/html; charset=utf-8")
            if self.path == "/icon":
                return self.send(icon, "image/svg+xml")
            if self.path == "/state" and self.headers.get("X-Wizard") == token:
                with wizard.lock:
                    data = json.dumps(wizard.state).encode()
                return self.send(data)
            self.send_error(403)

        def do_POST(self):
            action = self.path[1:]
            if (self.headers.get("Host") != server.address or self.headers.get("Origin") != server.origin
                    or self.headers.get("X-Wizard") != token or self.headers.get("Content-Length") != "0"
                    or action not in ("check", "prepare", "rollback")):
                return self.send_error(403)
            if not wizard.start(action):
                return self.send_error(409)
            self.send(b"{}")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.address = f"127.0.0.1:{server.server_port}"
    server.origin = "http://" + server.address
    server.link = server.origin + "/#" + token
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", type=Path)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    profile = json.loads(args.profile.read_text())
    if __package__:
        from .manager import Manager
    else:
        sys.path.insert(0, str(ROOT))
        from tools.nas_migration.manager import Manager
    manager = Manager(profile)
    wizard = Wizard(manager, dict(version=profile["version"], lab=profile["lab"],
                                  url=manager.url))
    manager.resume(wizard)
    with serve(wizard) as server:
        print(server.link, flush=True)
        if not args.no_open:
            webbrowser.open(server.link)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
