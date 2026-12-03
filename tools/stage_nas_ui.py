"""Stage committed static files for a NAS UI-only image layer."""
import argparse
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="output directory for the image build")
    parser.add_argument("assets", nargs="*", help="paths under listening/static, e.g. standalone.js")
    parser.add_argument("--ref", default="HEAD", help="source commit, tag or branch (default: HEAD)")
    args = parser.parse_args()
    dest = args.destination.resolve()
    if dest.is_relative_to(ROOT / "listening"):
        parser.error("choose a staging directory outside the application source")
    commit = git("rev-parse", "--verify", "--end-of-options", args.ref + "^{commit}").decode().strip()
    revision = git("rev-parse", "--short=7", commit).strip()
    files = {}
    for name in dict.fromkeys(["control.html", *args.assets]):
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or not path.name:
            parser.error("asset paths must be relative to listening/static")
        files[path] = git("show", f"{commit}:listening/static/{path.as_posix()}")
    control = Path("control.html")
    marker = b'data-ui-revision=""'
    if files[control].count(marker) != 1:
        parser.error("the selected revision does not support the UI version footer")
    files[control] = files[control].replace(marker, b'data-ui-revision="' + revision + b'"')
    for path, data in files.items():
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print(f"Staged {len(files)} UI files from {commit} in {dest}")


if __name__ == "__main__":
    main()
