"""Test the stable Compose boundary offline, using only a temporary project."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

# Immutable multi-platform stable fixture. Never substitute a native preview.
IMAGE = "ghcr.io/wooo-li/cuckoocue@sha256:1c97a48efde92a74056eed89f95cdd8fd20dae8c48ff4deb99216d327dc13956"


def main(reference=IMAGE, version="3.0.9"):
    if sys.platform == "darwin":
        docker = ["docker", "--context", "desktop-linux"]
    elif os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
        docker = ["docker", "--host", "unix:///var/run/docker.sock"]
    else:
        raise RuntimeError("Use an isolated test host")
    image = subprocess.check_output([*docker, "image", "inspect", reference, "--format", "{{.Id}}"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        project = "cc-offline-" + secrets.token_hex(8)
        data = root / "data"
        data.mkdir()
        (root / "audio").mkdir()
        config = dict(auth_mode="local", provider_id="builtin", public_url="http://127.0.0.1:8098",
                      host="127.0.0.1", ma_url="http://127.0.0.1:8095", ma_token="fixture", timezone="UTC")
        (data / "config.json").write_text(json.dumps(config))
        (root / "compose.yaml").write_text(json.dumps({"services": {"app": {
            "image": reference, "network_mode": "none", "pull_policy": "never",
            "user": f"{os.getuid()}:{os.getgid()}",
            "volumes": ["./data:/data", "./audio:/media/english"]}}}))
        def compose(*args, payload=""):
            return subprocess.check_output([*docker, "compose", "-p", project, "-f", root / "compose.yaml", *args],
                                           text=True, input=payload, cwd=root, timeout=90).strip()
        password = secrets.token_hex(20)
        def start(action):
            compose("up", "-d", "--force-recreate")
            cid = compose("ps", "-q", "app")
            assert cid and subprocess.check_output([*docker, "inspect", "--format", "{{.Image}}", cid],
                                                   text=True).strip() == image
            result = compose("exec", "-T", "app", "python", "-c", PROBE, action, version, payload=password)
            assert result.endswith("verified"), result[-60:]
            return cid
        try:
            first = start("setup")
            if version.startswith("5."):
                assert (data / ".cuckoocue-container-5").is_dir()
            compose("stop")
            shutil.copytree(data, root / "backup")
            assert start("login") != first
            compose("down")
            data.rename(root / "used")
            shutil.copytree(root / "backup", data)
            start("login")
            print("Verified Compose image, recreate and restored household", image[:19])
        finally:
            compose("down")


PROBE = """
import sys, time, json
from urllib.request import Request, urlopen
base = 'http://127.0.0.1:8098'
for _ in range(60):
    try:
        assert json.load(urlopen(base+'/health',timeout=1))['version']==sys.argv[2]
        break
    except OSError:
        time.sleep(0.5)
else:
    raise RuntimeError('No control page')
user = dict(username=sys.argv[3] if len(sys.argv) > 3 else 'Preview',password=sys.stdin.read())
request = Request(base+'/auth/'+sys.argv[1], data=json.dumps(user).encode(),headers={
    'Origin':base,'Content-Type':'application/json','X-Requested-With':'EnglishListening'})
with urlopen(request,timeout=10) as result:
    assert result.status in (200,201)
print('verified')
"""


if __name__ == "__main__":
    main()
