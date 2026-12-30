"""Prepare isolated 5.x builds. No publication, registry login or production secrets."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from cuckoocue.update_network import compose_kit

IMAGE = "ghcr.io/wooo-li/cuckoocue:"
WEB = "CuckooCue-NAS-Web-Updates.compose.yaml"
SOURCE = ROOT / "deploy/first-run"
PLAN = json.loads((ROOT / "tools/release-v5.json").read_text())
VERSION = PLAN["version"]
PREVIEW_VERSION = ("5.2.0" if int(VERSION.split(".")[1]) < 2 else VERSION) + ".dev1"
CHANNEL = "candidate" if "rc" in VERSION else "stable"
if not re.fullmatch(r"5\.[0-9]{1,4}\.[0-9]{1,4}(?:rc[1-9][0-9]{0,3})?", VERSION):
    raise ValueError("Expected a stable 5.x target")


def revision(ref):
    return subprocess.check_output(["git", "rev-parse", ref], cwd=ROOT, text=True).strip()


def anchor(path):
    public = path.read_bytes()
    if len(public) > 8192 or not public.startswith(b"-----BEGIN PUBLIC KEY-----"):
        raise ValueError("Provide only a public key")
    command = ["openssl", "rsa", "-pubin", "-pubout"]
    canonical = subprocess.check_output(command, input=public).replace(b"\r\n", b"\n")
    description = subprocess.check_output(command + ["-text", "-noout"], input=public)
    if public.replace(b"\r\n", b"\n") != canonical or not re.search(rb"\((2048|3072|4096) bit", description):
        raise ValueError("Expected canonical RSA public key")
    return hashlib.sha256(public).hexdigest()


def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise ValueError(f"Missing packaging marker in {path.name}: {old}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def stage(dest, key, *, rc=None):
    """Export tracked build inputs. Never rewrite the maintenance checkout."""
    if rc is not None and (type(rc) is not int or not 1 <= rc <= 9999):
        raise ValueError("Expected RC number 1 to 9999")
    if CHANNEL != "stable" or subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT).returncode:
        raise ValueError("Export only from a clean release checkout")
    version = VERSION if rc is None else f"{VERSION}rc{rc}"
    channel = "candidate" if rc else "stable"
    fingerprint = anchor(key)
    if dest.resolve().is_relative_to(ROOT):
        raise ValueError("Use a fresh directory outside the source tree")
    dest.mkdir(parents=True, exist_ok=False)
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    for filename in filter(None, files):
        src = ROOT / filename
        if src.is_symlink():
            raise ValueError("Unexpected linked source")
        target = dest / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
    package = dest / "listening/__init__.py"
    old = re.search(r'__version__ = "([0-9.]+)"', package.read_text())[1]
    replace(package, old, version)
    (dest / "tools/release-v5.json").write_text(json.dumps(dict(PLAN, version=version)))
    for name in ("compose.yaml", "compose.ha.yaml", "compose.v2-dev.yaml", ".env.example",
                 "tools/windows-wizard/compose.yaml", "deploy/first-run/" + WEB,
                 "deploy/first-run/CuckooCue-NAS.compose.yaml"):
        replace(dest / name, IMAGE + old, IMAGE + version)
    replace(dest / "deploy/first-run" / WEB, IMAGE + "updater-" + old, IMAGE + "updater-" + version)

    # Keep both isolated and offline Compose entry points off maintenance volumes.
    replace(dest / "compose.yaml", "name: english-listening-standalone", "name: cuckoocue-v5-standalone")
    for name in ("compose.yaml", ".env.example"):
        replace(dest / name, "./data/standalone", "./data/v5")
    manual = dest / "deploy/first-run/CuckooCue-NAS.compose.yaml"
    web = dest / "deploy/first-run" / WEB
    for path in (manual, web):
        replace(path, "name: cuckoocue\n", "name: cuckoocue-v5\n")
    replace(manual, "  data:\n", "  data:\n    name: ${COMPOSE_PROJECT_NAME:?}_v5_data\n")
    replace(web, "  update-state: {}", "  update-state:\n    name: ${COMPOSE_PROJECT_NAME:?}_v5_updates")
    music = dest / "listening/Music-Assistant.compose.yaml"
    replace(music, "name: cuckoocue-music", "name: cuckoocue-v5-music")
    for path in (manual, music):
        replace(path, "cuckoocue-wizard-", "cuckoocue-v5-wizard-")

    tools = dest / "tools"
    replace(tools / "native_feed.py", 'CHANNEL = "preview"', f'CHANNEL = "{channel}"')
    if not rc and int(version.split(".")[1]) >= 1:
        replace(tools / "native_feed.py", "PAIRED = False", 'PAIRED = getattr(sys, "frozen", False)')
        if __package__:
            from .build_paired_worker import build
        else:
            from build_paired_worker import build
        (tools / "worker.pyz").write_bytes(build(dest, version))
        shutil.copyfile(key, tools / "distribution.pem")
        recipe = dest / "deploy/first-run/Dockerfile.updater"
        replace(recipe, "apk add --no-cache python3", "apk add --no-cache python3 openssl")
        replace(recipe, "WORKDIR /opt/cuckoocue", """WORKDIR /opt/cuckoocue
COPY tools/worker.pyz tools/distribution.pem tools/nas_paired.py tools/nas_paired_worker.py ./
COPY cuckoocue/__init__.py cuckoocue/paired_feed.py cuckoocue/paired_launcher.py cuckoocue/update_protocol.py cuckoocue/update_state.py ./cuckoocue/""")
    replace(tools / "native_host.py", " 原生预览版", " 服务器 RC" if rc else " 服务器")
    replace(tools / "native_host.py", "{self.platform} preview", "{self.platform} Server RC" if rc else "{self.platform} Server")
    # Only OS packaging templates carry platform-specific service identifiers.
    # Never share a data directory or a service account with an unsigned preview.
    service = "cuckoocue-server-rc" if rc else "cuckoocue-server"
    title = "CuckooCue Server RC" if rc else "CuckooCue Server"
    for path in [tools / n for n in ("native_mac.py", "native_service.py", "build_native_mac.py",
                                      "build_native_service.py", "native-windows/Setup.iss",
                                      "native-windows/Open.cs", "native-windows/Service.cs")] + list(
                                          (tools / "native-linux").iterdir()):
        text = path.read_text(encoding="utf-8")
        for src, target in (("CuckooCue-Server-Preview-{#ServerVersion}-x64", "CuckooCue-Server-{#ServerVersion}-Windows-x64"),
                            ("CuckooCue-Preview-{version}-{arch}.deb", "cuckoocue-server_{version}_{arch}.deb"),
                            ("org.cuckoocue.preview.server", "org.cuckoocue.server.rc" if rc else "org.cuckoocue.server"),
                            ("CuckooCue.Server.Preview", "CuckooCue.Server.RC" if rc else "CuckooCue.Server.Stable"),
                            ("CuckooCue Server Preview", title),
                            ("CuckooCue Preview", title),
                            ("CuckooCuePreview", "CuckooCueServerRC" if rc else "CuckooCueServer"),
                            ("布谷铃服务预览版", "布谷铃服务 RC" if rc else "布谷铃服务"),
                            ("cuckoocue-preview", service),
                            ("native service preview", "native service"),
                            ("Existing preview data", "Existing server data"),
                            ("已有预览数据", "已有服务数据")):
            text = text.replace(src, target)
        path.write_text(text, encoding="utf-8")
    unit = tools / "native-linux/cuckoocue-preview.service"
    unit.rename(unit.with_name(service + ".service"))
    shutil.copyfile(key, dest / "distribution.pem")
    (dest / "candidate.json").write_text(json.dumps(dict(version=version, channel=channel, trust=fingerprint,
        commit=revision("HEAD"), tree=revision("HEAD^{tree}"))))


def verify_source():
    info = json.loads((ROOT / "candidate.json").read_text())
    if info["channel"] != CHANNEL or info["trust"] != anchor(ROOT / "distribution.pem") or info["version"] != VERSION:
        raise ValueError("Candidate key or version changed")
    if subprocess.check_output([sys.executable, "-m", "listening", "--version"],
                               cwd=ROOT, text=True).strip() != VERSION:
        raise ValueError("Wrong application version")
    return info


def compose(out, app_digest, updater_digest):
    verify_source()
    if CHANNEL != "stable":
        raise ValueError("Do not create public Compose kits from private candidates")
    if (app_digest == updater_digest or not all(re.fullmatch("sha256:[a-f0-9]{64}", d)
                                               for d in (app_digest, updater_digest))):
        raise ValueError("Two verified image digests required")
    out.mkdir(parents=True, exist_ok=False)
    for name in (WEB, "CuckooCue-NAS.compose.yaml"):
        shutil.copyfile(SOURCE / name, out / name)
        replace(out / name, IMAGE + VERSION, IMAGE + VERSION + "@" + app_digest)
    replace(out / WEB, IMAGE + "updater-" + VERSION, IMAGE + "updater-" + VERSION + "@" + updater_digest)
    subprocess.run([sys.executable, "tools/build_release_kits.py", app_digest, "--web-yaml", out / WEB,
                    "--output", out], cwd=ROOT, check=True)
    kit = compose_kit(VERSION)
    with ZipFile(out / (kit + ".zip")) as package:
        if package.read(kit + "/release-image.txt").decode().strip() != IMAGE + VERSION + "@" + app_digest:
            raise ValueError("Wrong Compose image")
    if list(out.glob("CuckooCue-Compose-*")):
        raise ValueError("Legacy asset collision")


def check_component(component, spec, output):
    """Never run a probe from a signed app or an installer output directory."""
    from cuckoocue.runtime_components import verify, probe
    verify(component, spec)
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary) / component.name
        shutil.copy2(component, copy)
        verify(copy, spec)
        probe(copy)
    shutil.copyfile(component, output)
    verify(output, spec)


def desktop(output):
    info = verify_source()
    key = ROOT / "distribution.pem"
    output.mkdir(parents=True, exist_ok=False)
    if CHANNEL == "stable":
        import platform
        if __package__:
            from .native_components import prepare_inputs
        else:
            from native_components import prepare_inputs
        prepare_inputs(VERSION, "win32-AMD64" if sys.platform == "win32" else sys.platform+"-"+platform.machine())
    args = ["--version", VERSION, "--public-key", key]
    if sys.platform == "darwin":
        subprocess.run([sys.executable, "tools/build_native_mac.py", output, *args], cwd=ROOT, check=True)
        app = output / "CuckooCue Server.app"
        binary = app / "Contents/MacOS/CuckooCue Server"
        subprocess.run(["hdiutil", "create", "-srcfolder", app, "-format", "UDZO",
                        output / PLAN["darwin-arm64"].format(version=VERSION)], check=True)
    elif sys.platform == "win32":
        subprocess.run(["pwsh.exe", "-NoProfile", "-NonInteractive", "-File", "tools/native-windows/build.ps1",
                        "-Version", VERSION, "-Key", key], cwd=ROOT, check=True)
        binary = ROOT / "dist/server.exe"
        name = PLAN["win32-AMD64"].format(version=VERSION)
        shutil.copyfile(ROOT / "dist/Output" / name, output / name)
    elif sys.platform == "linux":
        subprocess.run([sys.executable, "tools/build_native_service.py", output, *args], cwd=ROOT, check=True)
        deb, = output.glob("*.deb")
        subprocess.run(["dpkg-deb", "-x", deb, output / "unpacked"], check=True)
        service = "cuckoocue-server-rc" if CHANNEL == "candidate" else "cuckoocue-server"
        binary = output / "unpacked/usr/lib" / service / "server"
    else:
        raise ValueError("Unsupported platform")
    import platform
    target = sys.platform + "-" + platform.machine()
    identity = f"cuckoocue-{CHANNEL}/{sys.platform}/{platform.machine()}/1/{VERSION}/{info['trust']}"
    if (subprocess.check_output([binary, "--identity"], text=True).strip() != identity
            or not (output / PLAN[target].format(version=VERSION)).stat().st_size):
        raise ValueError("Wrong platform, version or trust anchor")
    installer = output / PLAN[target].format(version=VERSION)
    receipt = dict(info, platform=target, installer=installer.name,
                   size=installer.stat().st_size, sha256=hashlib.sha256(installer.read_bytes()).hexdigest(),
                   payload=hashlib.sha256(binary.read_bytes()).hexdigest())
    if CHANNEL == "stable":
        from cuckoocue import update_protocol as protocol
        from cuckoocue.runtime_components import EXECUTABLE
        runtime = json.loads(subprocess.check_output([binary, "--runtime-info"], timeout=60))
        if runtime["identity"] != identity:
            raise ValueError("Wrong runtime identity")
        items = protocol.components(VERSION, target, runtime["components"])
        if items:
            name, spec = next(iter(items.items()))
            check_component(binary.with_name(EXECUTABLE), spec, output / name)
            receipt["components"] = items
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2))
    print(binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("stage", "compose", "desktop"):
        cmd = sub.add_parser(action)
        cmd.add_argument("output", type=Path)
        if action == "stage":
            cmd.add_argument("public_key", type=Path)
            cmd.add_argument("--rc", type=int)
        if action == "compose":
            cmd.add_argument("application_digest")
            cmd.add_argument("updater_digest")
    options = parser.parse_args()
    out = options.output.resolve()
    if options.action == "stage":
        stage(out, options.public_key, rc=options.rc)
    elif options.action == "desktop":
        desktop(out)
    else:
        compose(out, options.application_digest, options.updater_digest)
