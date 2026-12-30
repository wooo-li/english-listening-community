"""Check license scope/materials in built artifacts; not a legal-compliance audit."""
from __future__ import annotations

import argparse
from email.parser import BytesParser
import json
from pathlib import Path
import re
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
MATERIALS = ("LICENSE", "COPYING", "LICENSING.md", "NOTICE", "THIRD_PARTY_NOTICES.md")
UI_ASSETS = ("theme.js", "cuckoocue.css", "home-screen.js", "home-screen.css", "icons/apple-touch-icon.png",
             "icons/icon-192.png", "control.html", "standalone.js", "plan-directory.js", "locale.js", "plan-card.js", "import.html", "library.html", "library.js",
             "receiver.html", "receiver.js", "receiver-audio.js", "receiver-controls.js",
             "receiver-identity.js", "receiver-render-clock.js", "receiver-sdk.js",
             "receiver-sdk.LICENSES.txt")


def ui_check(read, prefix=""):
    for module in sorted((ROOT / "cuckoocue").rglob("*.py")):
        name = module.relative_to(ROOT).as_posix()
        require(read(prefix + name) == module.read_bytes(), "Missing or stale core module: " + name)
    clips = [f"announcements/{lang}-{cue}.mp3"
             for lang in ("zh", "en") for cue in ("start", "end", "complete")]
    for asset in (*UI_ASSETS, *clips):
        path = "listening/static/" + asset
        require(read(prefix + path) == (ROOT / path).read_bytes(),
                "Artifact UI asset differs or is missing: " + path)


def no_generated_dependencies(names):
    require(not any("node_modules" in name.split("/") or name.endswith("receiver.bundle.js")
                    for name in names),
            "Artifact must not vendor generated receiver or test dependencies.")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def metadata_check(body):
    metadata = BytesParser().parsebytes(body)
    require(metadata.get("License-Expression") == "Apache-2.0",
            "The project-source artifact must declare Apache-2.0 metadata.")
    require(set(MATERIALS).issubset(metadata.get_all("License-File", [])),
            "Artifact metadata is missing required license materials.")
    require(any(re.match(r"mutagen\b", item, flags=re.I)
                for item in metadata.get_all("Requires-Dist", [])),
            "Mutagen must remain a declared runtime dependency.")


def check_wheel(path, expected):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        metadata = [name for name in names if name.endswith(".dist-info/METADATA")]
        require(len(metadata) == 1, "Expected one wheel metadata record.")
        prefix = metadata[0].rsplit("/", 1)[0] + "/licenses/"
        for name, body in expected.items():
            require(archive.read(prefix + name) == body, "Wheel license material differs: " + name)
        metadata_check(archive.read(metadata[0]))
        ui_check(archive.read)
        no_generated_dependencies(names)


def check_sdist(path, expected):
    with tarfile.open(path) as archive:
        names = archive.getnames()
        metadata = [name for name in names if name.count("/") == 1 and name.endswith("/PKG-INFO")]
        require(len(metadata) == 1, "Expected one source-archive metadata record.")
        prefix = metadata[0].rsplit("/", 1)[0] + "/"
        for name, body in expected.items():
            require(archive.extractfile(prefix + name).read() == body,
                    "Source-archive license material differs: " + name)
        metadata_check(archive.extractfile(metadata[0]).read())
        ui_check(lambda name: archive.extractfile(name).read(), prefix)
        no_generated_dependencies(names)
        for directory in ("deploy/first-run", "tools/linux-wizard", "tools/windows-wizard"):
            for source in (ROOT / directory).iterdir():
                if source.is_file() and not source.name.startswith("."):
                    name = source.relative_to(ROOT).as_posix()
                    require(archive.extractfile(prefix + name).read() == source.read_bytes(),
                            "Missing or stale installer source: " + name)
        require(prefix + "tools/upgrade-compose.sh" in names, "Missing Compose upgrade script")
        require(prefix + "tools/build_audio.sh" in names, "Missing native FFmpeg recipe")
        require(prefix + "tools/browser-receiver-poc/package-lock.json" in names,
                "The test receiver SDK lockfile is missing from the source archive.")
        for filename in ("package.json", "package-lock.json", "build.mjs", "sdk.js", "bundle.json", "README.md"):
            recipe = "tools/receiver-build/" + filename
            require(archive.extractfile(prefix + recipe).read() == (ROOT / recipe).read_bytes(),
                    "The receiver build recipe differs or is missing: " + recipe)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--sdist", type=Path)
    parser.add_argument("--image-root", type=Path,
                        help="Installed application directory inside an isolated image")
    args = parser.parse_args()
    if not any((args.wheel, args.sdist, args.image_root)):
        parser.error("Choose --wheel, --sdist or --image-root.")
    expected = {name: (ROOT / name).read_bytes() for name in MATERIALS}
    try:
        if args.wheel:
            check_wheel(args.wheel, expected)
        if args.sdist:
            check_sdist(args.sdist, expected)
        if args.image_root:
            for name, body in expected.items():
                require((args.image_root / name).read_bytes() == body,
                        "Installed image license material differs: " + name)
            ui_check(lambda name: (args.image_root / name).read_bytes())
    except (KeyError, OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
        parser.exit(1, "Artifact check failed: " + str(error) + "\n")
    print(json.dumps({"pass": True, "license_files": len(MATERIALS),
                      "wheel": bool(args.wheel), "sdist": bool(args.sdist),
                      "image": bool(args.image_root), "ui_assets": len(UI_ASSETS), "scope": "artifact contents and metadata only"}))


if __name__ == "__main__":
    main()
