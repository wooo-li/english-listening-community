"""Build a local Mac preview. No image, Docker daemon or Python needed at runtime."""
from pathlib import Path
import subprocess
import plistlib
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def build(output):
    app = output / "CuckooCue Server.app"
    executable = app / "Contents/MacOS"
    executable.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        subprocess.run([sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
                        "--onefile", "--name", "CuckooCue Server",
                        "--osx-bundle-identifier", "org.cuckoocue.preview.server",
                        "--paths", str(ROOT), "--specpath", work, "--workpath", work + "/build",
                        "--distpath", str(executable), "--add-data", str(ROOT / "listening/static") + ":listening/static",
                        "--collect-submodules", "mutagen", "--log-level", "WARN",
                        str(ROOT / "tools/native_entry.py")], check=True, cwd=work)
        resources = app / "Contents/Resources"
        resources.mkdir(exist_ok=True)
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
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
        return app


if __name__ == "__main__":
    print(build(Path(sys.argv[1]).resolve()))
