"""Build the native MP3 tools from pinned upstream source, never from a host media install."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
from urllib.request import urlopen
from zipfile import ZipFile

from cuckoocue.audio_engine import bundled
from cuckoocue.update_protocol import NATIVE

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "tools/build_audio.sh"


def required(version):
    return tuple(map(int, version.split(".")[:2])) >= (5, 2)


def source(work):
    path = work / bundled.SOURCE
    override = os.environ.get("CC_FFMPEG_SOURCE")
    if override:
        shutil.copyfile(override, path)
    else:
        with urlopen("https://ffmpeg.org/releases/" + bundled.SOURCE, timeout=90) as response:
            path.write_bytes(response.read(bundled.MAX_FILE + 1))
    if hashlib.sha256(path.read_bytes()).hexdigest() != bundled.SOURCE_SHA256:
        raise ValueError("Incorrect FFmpeg source digest")
    with tarfile.open(path, "r:xz") as archive:
        archive.extractall(work, filter="data")
    return work / f"ffmpeg-{bundled.VERSION}"


def compile_tools(tree, target):
    shutil.copyfile(RECIPE, tree / "build_audio.sh")
    env = os.environ.copy()
    args = ["bash", "./build_audio.sh"]
    if target == "win32-AMD64":
        msys = Path(env.get("CC_MSYS2", r"C:\msys64"))
        env.update(MSYSTEM="UCRT64", CHERE_INVOKING="1")
        args = [str(msys / "usr/bin/bash.exe"), "-lc",
                "bash ./build_audio.sh --target-os=mingw32 --extra-ldflags=-static"]
    subprocess.run(args, env=env, cwd=tree, check=True)


def pack(work, tree, target):
    path = work / bundled.ARCHIVE
    with ZipFile(path, "x") as package:
        for tool in bundled.TOOLS:
            binary = tree / (tool + (".exe" if target == "win32-AMD64" else ""))
            if target == "darwin-arm64":
                subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", binary], check=True)
            if not binary.is_file() or binary.is_symlink() or not 0 < binary.stat().st_size <= bundled.MAX_FILE:
                raise ValueError("Invalid built audio executable")
            package.write(binary, tool)
        package.write(work / bundled.SOURCE, bundled.SOURCE)
        package.write(tree / "COPYING.LGPLv2.1", "COPYING.LGPLv2.1")
        package.write(RECIPE, "build_audio.sh")
        config = (tree / "ffbuild/config.mak").read_text()
        flags = next(line for line in config.splitlines() if line.startswith("FFMPEG_CONFIGURATION="))
        package.writestr("BUILD.txt", f"FFmpeg {bundled.VERSION} for {target}, LGPL-2.1-or-later.\n"
                         f"Source https://ffmpeg.org/releases/{bundled.SOURCE}\n"
                         f"SHA-256 {bundled.SOURCE_SHA256}\n"
                         "Unpack the source, enter the extracted directory and run bash ../build_audio.sh.\n"
                         "Use Apple Clang on macOS, GCC on Linux or MSYS2 UCRT64 on Windows.\n"
                         "On Windows pass --target-os=mingw32 --extra-ldflags=-static.\n"
                         f"Original build configuration follows.\n{flags}\n")
    return path


def prepare(work, target, version):
    if not required(version):
        return None
    if target not in NATIVE:
        raise ValueError("Unsupported audio platform")
    tree = source(work)
    compile_tools(tree, target)
    path = pack(work, tree, target)
    return {"target": target, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
