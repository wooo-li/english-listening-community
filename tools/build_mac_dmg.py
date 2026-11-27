"""Build a native-architecture preview DMG from a prebuilt English Listening image."""
import argparse
import json
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from listening import __version__

NAME = "English Listening Installer"
DOCKER = ["docker", "--context", "desktop-linux"]


def run(*cmd):
    subprocess.run(cmd, check=True)


def build(image, destination):
    image_id, arch, system = subprocess.check_output(
        DOCKER + ["image", "inspect", "--format", "{{.Id}} {{.Architecture}} {{.Os}}", image],
        text=True).split()
    if arch != {"arm64": "arm64", "x86_64": "amd64"}.get(platform.machine()) or system != "linux":
        raise ValueError("Build the listening image for this Mac's architecture")
    version = subprocess.check_output(DOCKER + ["run", "--rm", "--network", "none", image_id,
        "python", "-c", "from listening import __version__; print(__version__)"], text=True).strip()
    if version != __version__:
        raise ValueError("Image and installer versions differ")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        contents = work / "volume" / (NAME + ".app") / "Contents"
        resources = contents / "Resources"
        executable = contents / "MacOS"
        executable.mkdir(parents=True)
        resources.mkdir()
        run(sys.executable, "-m", "PyInstaller", "--onefile", "--name", "ListeningInstaller",
            "--specpath", tmp, "--workpath", str(work/"build"), "--distpath", str(executable),
            "--paths", str(ROOT), "--log-level", "WARN", str(ROOT/"tools/mac_bundle_entry.py"))
        for rel in ("app-config.example.json", "compose.yaml", "compose.ma-mac.yaml",
                    "compose.mac-wifi.yaml", "tools/mac_wifi_qr.js",
                    "tools/v2-feasibility/macos-discovery/host.py", "tools/v2-feasibility/macos-discovery/guest.py",
                    "LICENSE", "COPYING", "NOTICE", "LICENSING.md", "THIRD_PARTY_NOTICES.md"):
            target = resources / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/rel, target)
        run(*DOCKER, "image", "save", "-o", str(resources/"listening-image.tar"), image_id)
        tag = "english-listening/mac:" + version + "-" + image_id.split(":")[1][:12]
        (resources/"image.json").write_text(json.dumps({"tag": tag, "id": image_id}))
        iconset = work/"Listening.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            for factor, suffix in ((1, ""), (2, "@2x")):
                pixels = str(size*factor)
                run("/usr/bin/sips", "-z", pixels, pixels, str(ROOT/"listening/static/icons/icon-512.png"),
                    "--out", str(iconset / f"icon_{size}x{size}{suffix}.png"))
        run("/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(resources/"Listening.icns"))
        (contents/"Info.plist").write_bytes(plistlib.dumps(dict(
            CFBundleIdentifier="org.english-listening.mac-installer", CFBundlePackageType="APPL",
            CFBundleExecutable="ListeningInstaller", CFBundleIconFile="Listening.icns", CFBundleName=NAME,
            CFBundleDevelopmentRegion="en", CFBundleVersion=version.split(".dev")[-1],
            CFBundleShortVersionString=version.split(".dev")[0], LSUIElement=True)))
        for lang, name in (("en", NAME), ("zh-Hans", "英语熏听安装器")):
            folder = resources/(lang+".lproj")
            folder.mkdir()
            (folder/"InfoPlist.strings").write_text(f'CFBundleDisplayName = "{name}";\n')
        run("/usr/bin/codesign", "--force", "--sign", "-", str(contents.parent))
        run("/usr/bin/codesign", "--verify", "--strict", str(contents.parent))
        destination.parent.mkdir(parents=True, exist_ok=True)
        run("/usr/bin/hdiutil", "create", "-quiet", "-fs", "HFS+", "-format", "UDZO", "-volname", NAME,
            "-srcfolder", str(work/"volume"), str(destination))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.image, args.output.resolve())
