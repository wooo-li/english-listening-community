"""Produce the single-file NAS kit and the native Debian/Ubuntu launcher."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def build(out, version, image, updater_digest=None):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        pkg = Path(directory)
        share = pkg / "usr/share/cuckoocue"
        share.mkdir(parents=True)
        name = "CuckooCue-NAS.compose.yaml"
        template = (ROOT / "deploy/first-run" / name).read_text()
        default = f"ghcr.io/wooo-li/cuckoocue:{version}"
        if f"image: {default}\n" not in template:
            raise ValueError("NAS Compose image must match the package version")
        text = template.replace(default, image)
        web_name = "CuckooCue-NAS-Web-Updates.compose.yaml"
        web_template = (ROOT / "deploy/first-run" / web_name).read_text()
        updater = f"ghcr.io/wooo-li/cuckoocue:updater-{version}"
        if f"image: {updater}\n" not in web_template or f"CC_INITIAL_IMAGE: {default}\n" not in web_template:
            raise ValueError("NAS web-update images must match the package version")
        if updater_digest is not None and not re.fullmatch(r"sha256:[0-9a-f]{64}", updater_digest):
            raise ValueError("Invalid updater digest")
        if "@" in image and updater_digest is None:
            raise ValueError("Release packaging requires a pinned updater")
        web = web_template.replace(default, image)
        if updater_digest:
            web = web.replace(updater, updater + "@" + updater_digest)
        (out / web_name).write_text(web)
        (out / name).write_text(text)
        (share / name).write_text(text.replace("image: " + image, "image: ${EL_IMAGE:-" + image + "}"))
        shutil.copy(ROOT / "listening/Music-Assistant.compose.yaml", share)
        shutil.copy(HERE / "desktop.yaml", share)
        for filename, target in [("cuckoocue", "usr/bin"), ("start-service", "usr/lib/cuckoocue"),
                                 ("cuckoocue.desktop", "usr/share/applications")]:
            dest = pkg / target
            dest.mkdir(parents=True)
            shutil.copy(HERE / filename, dest)
            if not filename.endswith(".desktop"):
                (dest / filename).chmod(0o755)
        for filename in ("compose_update_worker.py", "pre_upgrade.py"):
            shutil.copy(ROOT / "tools" / filename, pkg / "usr/lib/cuckoocue")
        shutil.copy(ROOT / "cuckoocue/update_network.py", pkg / "usr/lib/cuckoocue")
        units = pkg / "usr/lib/systemd/system"
        units.mkdir(parents=True)
        for unit in HERE.glob("cuckoocue-install-music.*"):
            shutil.copy(unit, units)
        shutil.copy(HERE / "cuckoocue-update.service", units)
        control = pkg / "DEBIAN"
        control.mkdir()
        for name in ("postinst", "prerm"):
            shutil.copy(HERE / name, control)
            (control / name).chmod(0o755)
        (control / "control").write_text(f"Package: cuckoocue-setup\nVersion: {version}\nArchitecture: all\n"
            "Maintainer: CuckooCue maintainers <maintainers@users.noreply.github.com>\n"
            "Depends: zenity, xdg-utils, pkexec, curl, python3\nDescription: CuckooCue first-run setup for Docker\n")
        subprocess.run(["dpkg-deb","--root-owner-group","--build",str(pkg),str(out/f"CuckooCue-Linux-{version}.deb")], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("version")
    parser.add_argument("image")
    parser.add_argument("--updater-digest")
    args = parser.parse_args()
    build(args.output, args.version, args.image, args.updater_digest)
