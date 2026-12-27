"""Manage the NAS listening container using a private, persistent Compose project."""
import fcntl
import json
import logging
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

from compose_update_worker import IMAGE, VERSION, Worker, atomic_write, command

ROOT = Path("/state")
TEMPLATE = Path(__file__).with_name("CuckooCue-NAS.compose.yaml")


def forward_proxy(model):
    # Preserve user settings and resolve credentials only when Compose starts the server.
    service = model["services"]["listening-service"]
    env = service.setdefault("environment", {})
    for key in ("CC_UPDATE_PROXY", "NO_PROXY"):
        env[key] = "${" + key + ":-}"


def prepare_project(root, project, initial):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
        raise ValueError("Invalid installation name")
    if not re.fullmatch(re.escape(IMAGE + ":") + VERSION + r"(@sha256:[a-f0-9]{64})?", initial):
        raise ValueError("Expected the official initial application image")
    compose = root / "compose.yaml"
    env = root / ".env"
    v5 = initial.startswith(IMAGE + ":5.")
    runtime = project + ("-v5-runtime" if v5 else "-runtime")
    volume = project + ("_v5_data" if v5 else "_data")
    if env.exists():
        selected = env.read_text().strip()
        major = initial.split(":")[1].split(".")[0]
        if not re.fullmatch(re.escape("EL_IMAGE=" + IMAGE + ":" + major)
                            + r"\.\d{1,6}\.\d{1,6}(@sha256:[0-9a-f]{64})?", selected):
            raise ValueError("Cannot reuse another release line or unknown image pin")
    if v5 and compose.exists():
        saved = json.loads(compose.read_text())
        if saved["volumes"]["data"]["name"] != volume or saved["services"]["listening-service"]["image"] != "${EL_IMAGE:?}":
            raise ValueError("Unexpected volume or image in the existing project")
    if compose.exists():
        if json.loads(compose.read_text())["name"] != runtime or not env.is_file():
            raise ValueError("Update state does not match this installation")
        if v5 and os.getenv("CC_UPDATE_PROXY") and "CC_UPDATE_PROXY" not in saved["services"]["listening-service"].get("environment", {}):
            forward_proxy(saved)
            atomic_write(compose, json.dumps(saved).encode())
        return
    model = json.loads(command("docker", "compose", "-p", runtime, "-f", str(TEMPLATE),
                               "config", "--format", "json"))
    model["services"]["listening-service"]["image"] = "${EL_IMAGE:?}"
    model["volumes"]["data"]["name"] = volume
    forward_proxy(model)
    if not env.exists():
        atomic_write(env, ("EL_IMAGE=" + initial + "\n").encode())
    atomic_write(compose, json.dumps(model).encode())


class Shutdown(SystemExit):
    pass


def stop(signum, frame):
    raise Shutdown()


def serve():
    os.umask(0o077)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with (ROOT / "supervisor.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        prepare_project(ROOT, os.environ["CC_PROJECT"], os.environ["CC_INITIAL_IMAGE"])
        worker = Worker(ROOT)
        process = None
        try:
            if Path(__file__).with_name("worker.pyz").is_file():
                from nas_paired import supervise
                return supervise(ROOT)
            # Restore the accepted image on every deployment. An interrupted
            # switch belongs to the worker's transaction recovery.
            if not worker.journal.exists() or json.loads(worker.journal.read_text()).get("accepted"):
                worker.compose("up", "-d", "--no-build", "listening-service", timeout=3600)
            process = subprocess.Popen([sys.executable, str(Path(__file__).with_name("compose_update_worker.py")),
                                        str(ROOT)])
            code = process.wait()
            logging.error("Update worker stopped (%s); check the installation before restarting it", code)
            while True:
                signal.pause()
        except Shutdown:
            if process is not None and process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            # Stopping or removing the imported project also stops its managed
            # application. Keep the named household volumes and the image pin.
            try:
                worker.compose("down", "--timeout", "25", timeout=40)
            except subprocess.SubprocessError:
                # During a host shutdown the engine can stop answering before
                # Compose finishes. Reconcile on the next boot in that case.
                try:
                    command("docker", "info", "--format", "{{.ServerVersion}}", timeout=3)
                except subprocess.SubprocessError:
                    logging.info("Docker is unavailable during shutdown; the next start will reconcile the application")
                    return
                raise


if __name__ == "__main__":
    serve()
