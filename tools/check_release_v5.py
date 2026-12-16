"""Exercise candidate output in a temporary directory, with a disposable key."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from release_v5 import PLAN, VERSION, stage


def run(*args, cwd):
    subprocess.run(args, check=True, cwd=cwd, timeout=420)


def exercise(folder):
    src = folder / "src"
    private = folder / "fixture.key"
    public = folder / "fixture.pem"
    run("openssl", "genrsa", "-out", private, "2048", cwd=folder)
    run("openssl", "rsa", "-in", private, "-pubout", "-out", public, cwd=folder)
    stage(src, public)
    out = folder / "desktop"
    run(sys.executable, "tools/release_v5.py", "desktop", out, cwd=src)
    if sys.platform == "darwin":
        binary = out / "CuckooCue Server.app/Contents/MacOS/CuckooCue Server"
    elif os.name == "nt":
        binary = src / "dist/server.exe"
    else:
        binary = out / "unpacked/usr/lib/cuckoocue-server/server"
        run(sys.executable, "tools/release_v5.py", "compose", folder / "kits",
            "sha256:" + "a"*64, "sha256:" + "b"*64, cwd=src)
        image = "cuckoocue-v5:rehearsal"
        run("docker", "build", "-t", image, ".", cwd=src)
        observed = subprocess.check_output(["docker", "run", "--rm", "--network", "none",
            "--entrypoint", "python", image, "-m", "listening", "--version"], text=True).strip()
        if observed != VERSION:
            raise ValueError("Candidate image mismatch")
        run("docker", "build", "-f", "deploy/first-run/Dockerfile.updater",
            "-t", "cuckoocue-v5:updater-rehearsal", ".", cwd=src)
    feed = folder / "stable" / (sys.platform + "-" + platform.machine())
    run(sys.executable, "tools/pack_native_preview.py", binary, private, feed, VERSION,
        "--channel", "stable", cwd=src)
    run("openssl", "dgst", "-sha256", "-verify", public, "-signature",
        feed / "manifest.sig", feed / "manifest.json", cwd=src)
    data = json.loads((feed / "manifest.json").read_bytes())
    if data["channel"] != "stable" or data["sha256"] != hashlib.sha256(binary.read_bytes()).hexdigest():
        raise ValueError("Wrong channel or digest")
    print("Verified", PLAN[feed.name].format(version=VERSION), "and disposable update signature")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp).resolve())
