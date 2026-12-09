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


def prepare_project(root, project, initial):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
        raise ValueError("Invalid installation name")
    if not re.fullmatch(re.escape(IMAGE + ":") + VERSION + r"(@sha256:[a-f0-9]{64})?", initial):
        raise ValueError("Expected the official initial application image")
    compose = root / "compose.yaml"
    env = root / ".env"
    runtime = project + "-runtime"
    if compose.exists():
        if json.loads(compose.read_text())["name"] != runtime or not env.is_file():
            raise ValueError("Update state does not match this installation")
        return
    model = json.loads(command("docker", "compose", "-p", runtime, "-f", str(TEMPLATE),
                               "config", "--format", "json"))
    model["services"]["listening-service"]["image"] = "${EL_IMAGE:?}"
    model["volumes"]["data"]["name"] = project + "_data"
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
