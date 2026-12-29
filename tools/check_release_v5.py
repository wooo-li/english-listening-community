"""Exercise candidate output in a temporary directory, with a disposable key."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

if __package__:
    from .release_v5 import IMAGE, PLAN, ROOT, VERSION, WEB, stage, revision, compose_kit
else:
    from release_v5 import IMAGE, PLAN, ROOT, VERSION, WEB, stage, revision, compose_kit


def run(*args, cwd):
    subprocess.run(args, check=True, cwd=cwd, timeout=420)


def check_defaults(src, expected=None):
    """Resolve the checkout and its export separately without touching a Docker daemon."""
    version = subprocess.check_output([sys.executable, "-m", "listening", "--version"],
                                      cwd=src, text=True).strip()
    app, updater = IMAGE + version, IMAGE + "updater-" + version
    if ((expected is not None and version != expected)
            or "# EL_IMAGE=" + app not in (src / ".env.example").read_text().splitlines()):
        raise ValueError("Application version and example configuration disagree")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("EL_", "COMPOSE_", "CC_"))}
    env.update(CC_CONTROL_PORT="19098", CC_STREAM_PORT="8097", CC_STREAM_BIND="127.0.0.1",
               CC_MA_BROWSER_PORT="8095")

    def service(path, name="listening-service"):
        model = json.loads(subprocess.check_output(
            ["docker", "compose", "--env-file", os.devnull, "-f", path, "config", "--format", "json"],
            env=env, cwd=src, timeout=30))
        return model["services"][name]

    for file, name in (("compose.yaml", "listening-service"), ("compose.ha.yaml", "listening-service"),
                       ("compose.v2-dev.yaml", "listening-v2-dev"),
                       ("deploy/first-run/CuckooCue-NAS.compose.yaml", "listening-service")):
        if service(src / file, name)["image"] != app:
            raise ValueError("Wrong default image in " + file)
    web = service(src / "deploy/first-run" / WEB, "updater")
    if web["image"] != updater or web["environment"]["CC_INITIAL_IMAGE"] != app:
        raise ValueError("Wrong NAS application or updater")
    # The Windows wizard supplies the extended service as a second file.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "compose.yaml"
        shutil.copyfile(src / "tools/windows-wizard/compose.yaml", path)
        shutil.copyfile(src / "listening/Music-Assistant.compose.yaml", path.with_name("music-base.yaml"))
        if service(path)["image"] != app:
            raise ValueError("Wrong Windows wizard image")
    print("Verified default images", app, updater)


def check_cached_selection(src, image):
    """Only tag local images on the disposable Linux runner. Never publish them."""
    if (sys.platform != "linux" or os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"):
        raise RuntimeError("Requires a disposable Linux runner")
    previous = IMAGE.rstrip(":") + "@sha256:1a6a4ed014980154d040a7dc47613e50741815f4de117ac31168111671a4a1a6"
    docker = ["docker", "--host", "unix:///var/run/docker.sock"]
    run(*docker, "pull", previous, cwd=src)
    run(*docker, "tag", previous, IMAGE + "3.0.13", cwd=src)
    run(*docker, "tag", image, IMAGE + VERSION, cwd=src)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("EL_", "COMPOSE_", "CC_"))}
    for checkout, version in ((ROOT, "3.0.13"), (src, VERSION)):
        with tempfile.TemporaryDirectory() as tmp:
            env.update(DATA_DIR=tmp, AUDIO_DIR=tmp)
            overlay = Path(tmp) / "isolated.yaml"
            overlay.write_text("services: {listening-service: {network_mode: none}}")
            observed = subprocess.check_output([
                *docker, "compose", "--env-file", os.devnull, "-p", "cc-cache-test",
                "-f", checkout / "compose.yaml", "-f", overlay, "run", "-T", "--rm", "--no-deps",
                "--pull", "never", "--entrypoint", "python", "listening-service", "-m", "listening", "--version",
            ], env=env, cwd=tmp, text=True, timeout=90).strip()
            if observed != version:
                raise ValueError(f"Cached image selection expected {version}, observed {observed}")
            print("Verified cached Compose runtime", IMAGE + version, observed)


def check_kits(folder, server_digest, updater_digest):
    def model(path):
        return json.loads(subprocess.check_output(
            ["docker", "compose", "-f", path, "config", "--format", "json"], cwd=folder))

    kits = folder / "kits"
    app = IMAGE + VERSION + "@" + server_digest
    manual, web = model(kits / "CuckooCue-NAS.compose.yaml"), model(kits / WEB)
    assert manual["name"] == web["name"] == "cuckoocue-v5"
    assert manual["volumes"]["data"]["name"] == "cuckoocue-v5_v5_data"
    assert manual["services"]["listening-service"]["image"] == app
    assert web["volumes"]["update-state"]["name"] == "cuckoocue-v5_v5_updates"
    updater = web["services"]["updater"]
    assert updater["environment"]["CC_INITIAL_IMAGE"] == app
    assert updater["image"] == IMAGE + "updater-" + VERSION + "@" + updater_digest
    name = compose_kit(VERSION)
    with ZipFile(kits / (name + ".zip")) as archive:
        assert archive.read(name + "/compose.web-updates.yaml") == (kits / WEB).read_bytes()
        for file in ("compose.yaml", "START.txt"):
            archive.extract(name + "/" + file, kits)
    guide = (kits / name / "START.txt").read_text()
    assert all("/docs/installation-v5" + lang + ".md" in guide for lang in ("", ".zh-CN"))
    custom = model(kits / name / "compose.yaml")
    assert custom["name"] == "cuckoocue-v5-standalone"
    service = custom["services"]["listening-service"]
    assert service["image"] == app
    assert next(v for v in service["volumes"] if v["target"] == "/data")["source"].endswith("/data/v5")
    print("Verified both container templates, volume isolation and the manual Compose ZIP")


def exercise(folder, evidence=None, *, public_key=None, build=None):
    src = folder / "src"
    private = folder / "fixture.key"
    public = public_key or folder / "fixture.pem"
    if public_key is None:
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
        check_defaults(ROOT)
        check_defaults(src, VERSION)
        binary = out / "unpacked/usr/lib/cuckoocue-server/server"
        run(sys.executable, "tools/release_v5.py", "compose", folder / "kits",
            "sha256:" + "a"*64, "sha256:" + "b"*64, cwd=src)
        check_kits(folder, "sha256:" + "a"*64, "sha256:" + "b"*64)
        image = "cuckoocue-v5:rehearsal"
        common = ["docker", "build", "--label", "org.opencontainers.image.revision="+revision("HEAD"),
                  "--label", "org.opencontainers.image.version="+VERSION]
        run(*common, "--label", "org.opencontainers.image.title=server", "-t", image, ".", cwd=src)
        observed = subprocess.check_output(["docker", "run", "--rm", "--network", "none",
            "--entrypoint", "python", image, "-m", "listening", "--version"], text=True).strip()
        if observed != VERSION:
            raise ValueError("Candidate image mismatch")
        if os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
            from check_compose_recovery import main as recovery
            check_cached_selection(src, image)
            recovery(image, VERSION)
        run(*common, "--label", "org.opencontainers.image.title=updater", "-f", "deploy/first-run/Dockerfile.updater",
            "-t", "cuckoocue-v5:updater-rehearsal", ".", cwd=src)
    feed = folder / "stable" / (sys.platform + "-" + platform.machine())
    from sign_native_feed import issue, read_previous
    receipt = json.loads((out / "receipt.json").read_bytes())
    trust = hashlib.sha256(public.read_bytes()).hexdigest()
    if public_key is None:
        data = issue(feed, feed.name, private, trust, receipt, binary, None, "offer", int(time.time()))
        if data != read_previous(folder, feed.name, public, trust):
            raise ValueError("Wrong channel or digest")
    else:
        from rehearse_v5 import measure
        return measure(folder, binary, feed.name, evidence, trust=trust, build=build)
    run(sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_stable_feed.py", cwd=src)
    assets = [out / PLAN[feed.name].format(version=VERSION)]
    if sys.platform == "linux":
        assets.extend([folder / "kits" / WEB, folder / "kits" / (compose_kit(VERSION)+".zip")])
    print("Rehearsal assets", json.dumps([dict(name=p.name, size=p.stat().st_size,
          sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in assets]))
    if evidence:
        from rehearse_v5 import measure
        measure(folder, binary, feed.name, evidence)
    print("Verified", assets[0].name, "and disposable update signature")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp).resolve(), Path(sys.argv[1]) if len(sys.argv) > 1 else None)
