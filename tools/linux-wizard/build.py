"""Produce the single-file NAS kit and the native Debian/Ubuntu launcher."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def build(out, version, image):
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
        (out / name).write_text(text)
        (share / name).write_text(text)
        shutil.copy(ROOT / "listening/Music-Assistant.compose.yaml", share)
        shutil.copy(HERE / "desktop.yaml", share)
        for filename, target in [("cuckoocue", "usr/bin"), ("start-service", "usr/lib/cuckoocue"),
                                 ("cuckoocue.desktop", "usr/share/applications")]:
            dest = pkg / target
            dest.mkdir(parents=True)
            shutil.copy(HERE / filename, dest)
            if not filename.endswith(".desktop"):
                (dest / filename).chmod(0o755)
        units = pkg / "usr/lib/systemd/system"
        units.mkdir(parents=True)
        for unit in HERE.glob("cuckoocue-install-music.*"):
            shutil.copy(unit, units)
        control = pkg / "DEBIAN"
        control.mkdir()
        for name in ("postinst", "prerm"):
            shutil.copy(HERE / name, control)
            (control / name).chmod(0o755)
        (control / "control").write_text(f"Package: cuckoocue-setup\nVersion: {version}\nArchitecture: all\n"
            "Maintainer: CuckooCue maintainers <maintainers@users.noreply.github.com>\n"
            "Depends: zenity, xdg-utils, pkexec, curl\nDescription: CuckooCue first-run setup for Docker\n")
        subprocess.run(["dpkg-deb","--root-owner-group","--build",str(pkg),str(out/f"CuckooCue-Linux-{version}.deb")], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("version")
    parser.add_argument("image")
    args = parser.parse_args()
    build(args.output, args.version, args.image)
