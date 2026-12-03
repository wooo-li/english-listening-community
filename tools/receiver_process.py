"""Run one outgoing native player in the user's audio session."""
import contextlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time


@contextlib.contextmanager
def player(profile, binary, config, endpoint, name, output):
    # The pinned CLI starts a wildcard listener even in outgoing mode. Reserve
    # the wildcard port on both address families without listening, so it can only dial MA.
    with contextlib.ExitStack() as stack:
        def reserve(family, address, port):
            sock = stack.enter_context(socket.socket(family, socket.SOCK_STREAM))
            if os.name == "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            if family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.bind((address, port))
            return sock.getsockname()[1]

        port = reserve(socket.AF_INET, "0.0.0.0", 0)
        if socket.has_ipv6:
            reserve(socket.AF_INET6, "::", port)
        opts = ["--config", str(config), "--port", str(port)]
        process = subprocess.Popen([str(binary), *opts, "--state-dir", str(profile),
            "--server", endpoint, "--output", output, "--name", name], stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            yield process, opts
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def serve(root):
    os.umask(0o077)
    spec = json.loads((root / "active.json").read_text(encoding="utf-8"))
    folder = root / spec["profile"]
    stop = root / "stop"
    if stop.exists():
        return
    with player(folder, root / spec["binary"], folder / "paired.conf",
                spec["endpoint"], spec["name"], spec["output"]) as (child, opts):
        path = root / "running.json"
        tmp = path.with_suffix(".new")
        tmp.write_text(json.dumps(opts), encoding="utf-8")
        tmp.replace(path)
        try:
            while child.poll() is None and not stop.exists():
                time.sleep(.2)
            if not stop.exists() and child.returncode:
                raise SystemExit(child.returncode)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
