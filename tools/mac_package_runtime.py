"""Packaged Mac wizard resources and Docker Desktop preflight."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

FROZEN = getattr(sys, "frozen", False)
ROOT = (Path(sys.executable).parent.parent / "Resources" if FROZEN
        else Path(__file__).resolve().parents[1])
DOCKER = ["docker", "--context", "desktop-linux"]
DOCKER_HELP = "https://docs.docker.com/desktop/setup/install/mac-install/"


def ensure_image(resources, log):
    manifest = json.loads((resources / "image.json").read_text())
    image_id, tag = manifest["id"], manifest["tag"]

    def inspect(ref):
        result = subprocess.run(DOCKER + ["image", "inspect", "--format", "{{.Id}}", ref],
                                capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else ""

    if inspect(tag) != image_id:
        subprocess.run(DOCKER + ["image", "load", "-i", str(resources / "listening-image.tar")],
                       stdout=log, stderr=log, check=True)
        if inspect(image_id) != image_id:
            raise ValueError("Packaged image identity differs from manifest")
        subprocess.run(DOCKER + ["image", "tag", image_id, tag], check=True)
    return tag


def docker_ready():
    if not shutil.which("docker"):
        return False
    try:
        result = subprocess.check_output(["docker", "context", "inspect", "desktop-linux"],
                                         text=True, stderr=subprocess.DEVNULL, timeout=5)
        if not json.loads(result)[0]["Endpoints"]["docker"]["Host"].startswith("unix:///"):
            return False
        return all(subprocess.run(DOCKER + args, capture_output=True, timeout=6).returncode == 0
                   for args in (["info", "--format", "{{.ServerVersion}}"], ["compose", "version"]))
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return False


def prompt(message, cancel, retry, download=None):
    # Pass labels and messages as data to the native macOS dialog.
    source = """on run a
        set choices to {item 2 of a, item 3 of a}
        if (count a) is 4 then set choices to {item 2 of a, item 4 of a, item 3 of a}
        return button returned of (display dialog (item 1 of a) with title "English Listening" buttons choices default button (item 3 of a) cancel button (item 2 of a))
    end run"""
    result = subprocess.run(["/usr/bin/osascript", "-", message, cancel, retry] + ([download] if download else []),
                            input=source, capture_output=True, text=True)
    return result.stdout.strip() if not result.returncode else cancel


def prepare_docker():
    result = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True)
    zh = result.stdout.lstrip('( \n"').startswith("zh")
    def tr(cn, en):
        return cn if zh else en
    cancel, retry, download = (tr("退出", "Quit"), tr("重新检查", "Check again"), tr("下载 Docker", "Get Docker"))
    locations = [Path("/Applications/Docker.app"), Path.home() / "Applications/Docker.app"]
    os.environ["PATH"] = os.pathsep.join([*(str(p / "Contents/Resources/bin") for p in locations),
        str(Path.home() / ".docker/bin"), "/usr/local/bin", "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
    while not docker_ready():
        desktop = next((p for p in locations if p.is_dir()), None)
        if desktop:
            subprocess.run(["/usr/bin/open", "-g", "-a", str(desktop)], capture_output=True)
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if docker_ready():
                    return
                time.sleep(2)
            message = tr("请在 Docker Desktop 中完成首次设置，待其启动后点「重新检查」。",
                         "Finish opening Docker Desktop, then choose Check again when it is running.")
        else:
            message = tr("熏听需要 Docker Desktop。请下载并安装到「应用程序」，然后回来点「重新检查」。",
                         "English Listening needs Docker Desktop. Install it in Applications, then return and choose Check again.")
        choice = prompt(message, cancel, retry, None if desktop else download)
        if choice == cancel:
            raise SystemExit(0)
        if choice == download:
            subprocess.run(["/usr/bin/open", DOCKER_HELP], check=True)
