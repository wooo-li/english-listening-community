"""Build preview artifacts on their target OS. Never tag or publish."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

if __package__:
    from .native_components import check_binary, configure
else:
    from native_components import check_binary, configure

ROOT = Path(__file__).resolve().parents[1]
MATERIALS = ("LICENSE", "COPYING", "NOTICE", "LICENSING.md", "THIRD_PARTY_NOTICES.md")


def binary(out, version, work, key=None):
    if not re.fullmatch(r"5\.\d+\.\d+(?:\.dev\d+|rc[1-9]\d{0,3})?", version):
        raise ValueError("Expected a preview version")
    entry = work / "native_entry.py"
    shutil.copyfile(ROOT / "tools/native_entry.py", entry)
    audio = configure(work, out, version)
    extra = []
    if key:
        shutil.copyfile(key, work / "preview.pem")
        extra.extend(["--add-data", "preview.pem:."])
    subprocess.run([sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
                    "--onefile", "--name", "server", "--paths", str(ROOT),
                    "--paths", str(ROOT / "tools"), "--distpath", str(out),
                    "--add-data", str(ROOT / "listening/static") + ":listening/static",
                    "--collect-submodules", "mutagen", "--collect-all", "tzdata",
                    *audio, *extra, str(entry)], cwd=work, check=True)
    exe = out / ("server.exe" if sys.platform == "win32" else "server")
    if subprocess.check_output([exe, "--version"], text=True).strip() != version:
        raise ValueError("Wrong runtime version")
    check_binary(exe, version)
    return exe


def deb(out, version, work, key):
    arch = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    if arch not in {"amd64", "arm64"}:
        raise ValueError("Unsupported target")
    root = work / "package"
    app = root / "usr/lib/cuckoocue-preview"
    app.mkdir(parents=True)
    binary(app, version, work, key)
    for name in MATERIALS:
        shutil.copyfile(ROOT / name, app / name)
    for name, target in {
        "postinst": "DEBIAN/postinst", "prerm": "DEBIAN/prerm",
        "open": "usr/lib/cuckoocue-preview/open", "address": "usr/lib/cuckoocue-preview/address",
        "open.desktop": "usr/share/applications/cuckoocue-preview.desktop",
        "cuckoocue-preview.service": "lib/systemd/system/cuckoocue-preview.service",
    }.items():
        path = root / target
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "tools/native-linux" / name, path)
        path.chmod(0o755 if "." not in name else 0o644)
    icon = root / "usr/share/icons/hicolor/512x512/apps/cuckoocue-preview.png"
    icon.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "listening/static/icons/icon-512.png", icon)
    icon.chmod(0o644)
    import hashlib
    fingerprint = hashlib.sha256(Path(key).read_bytes()).hexdigest() if key else "unsigned"
    pre = root / "DEBIAN/preinst"
    pre.write_text(f"""#!/bin/sh
set -eu
app=/usr/lib/cuckoocue-preview/server
data=/var/lib/cuckoocue-preview
if [ -x "$app" ]; then
    runuser -u cuckoocue-preview -- "$app" --check-reinstall "$data" {version} {fingerprint} 1
elif [ -d "$data" ]; then
    echo 'Existing preview data requires repair' >&2
    exit 1
fi
""")
    pre.chmod(0o755)
    (root / "DEBIAN/control").write_text(f"""Package: cuckoocue-preview
Version: {version.replace(".dev", "~dev").replace("rc", "~rc")}
Architecture: {arch}
Maintainer: CuckooCue maintainers <noreply@github.com>
Depends: systemd, adduser, python3, util-linux, tzdata, openssl
Recommends: pkexec, xdg-utils
Description: CuckooCue native service preview for an existing Music Assistant
""")
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", root,
                    out / f"CuckooCue-Preview-{version}-{arch}.deb"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("--version", default="5.0.0.dev1")
    parser.add_argument("--public-key", type=Path)
    args = parser.parse_args()
    target = args.destination.resolve()
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        if sys.platform == "win32":
            from installer_icons import windows_icon
            windows_icon(target / "CuckooCue.ico")
            binary(target, args.version, Path(tmp), args.public_key)
        else:
            deb(target, args.version, Path(tmp), args.public_key)
