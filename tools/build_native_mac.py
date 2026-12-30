"""Build the native Mac app for the selected release channel."""
from pathlib import Path
import argparse
import re
import subprocess
import plistlib
import shutil
import sys
import tempfile

if __package__:
    from .installer_icons import mac_icon
else:
    from installer_icons import mac_icon

if __package__:
    from .native_components import check_binary, configure
else:
    from native_components import check_binary, configure

ROOT = Path(__file__).resolve().parents[1]


def bundle_versions(version):
    # Finder expects the numeric release. The runtime retains the channel suffix.
    match = re.fullmatch(r"(5\.\d+\.\d+)(?:\.dev\d+|rc[1-9]\d{0,3})?", version)
    if not match:
        raise ValueError("Expected a 5.x build version")
    return dict(CFBundleShortVersionString=match[1], CFBundleVersion=match[1])


def build(output, version="5.0.0.dev1", public_key=None):
    versions = bundle_versions(version)
    app = output / "CuckooCue Server.app"
    executable = app / "Contents/MacOS"
    executable.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        entry = Path(work) / "native_entry.py"
        shutil.copyfile(ROOT / "tools/native_entry.py", entry)
        audio = configure(Path(work), executable, version)
        data = []
        if public_key:
            key = Path(work) / "preview.pem"
            key.write_bytes(public_key.read_bytes())
            data = ["--add-data", str(key) + ":."]
        subprocess.run([sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
                        "--onefile", "--name", "CuckooCue Server",
                        "--osx-bundle-identifier", "org.cuckoocue.preview.server",
                        "--paths", str(ROOT), "--specpath", work, "--workpath", work + "/build",
                        "--distpath", str(executable), "--add-data", str(ROOT / "listening/static") + ":listening/static",
                        "--collect-submodules", "mutagen", "--log-level", "WARN",
                        *audio, *data, "--paths", str(ROOT / "tools"), str(entry)], check=True, cwd=work)
        resources = app / "Contents/Resources"
        resources.mkdir(exist_ok=True)
        mac_icon(Path(work), resources / "CuckooCue.icns")
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
            **versions, CFBundleIconFile="CuckooCue.icns",
            CFBundleIdentifier="org.cuckoocue.preview.server", CFBundleExecutable="CuckooCue Server",
            CFBundlePackageType="APPL", CFBundleName="CuckooCue Server", LSUIElement=True,
            NSLocalNetworkUsageDescription="Find and connect to your Music Assistant.",
            NSBonjourServices=["_mass._tcp"])))
        for lang, purpose in (("en", "Find and connect to your Music Assistant."),
                              ("zh-Hans", "查找并连接家里的 Music Assistant。")):
            folder = resources / (lang + ".lproj")
            folder.mkdir(exist_ok=True)
            (folder / "InfoPlist.strings").write_text(f'NSLocalNetworkUsageDescription = "{purpose}";')
        for name in ("LICENSE", "COPYING", "NOTICE", "LICENSING.md", "THIRD_PARTY_NOTICES.md"):
            shutil.copyfile(ROOT / name, resources / name)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", app], check=True)
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", app], check=True)
        check_binary(executable / "CuckooCue Server", version)
        return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default="5.0.0.dev1")
    parser.add_argument("--public-key", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(build(args.destination.resolve(), args.version, args.public_key))
