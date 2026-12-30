"""Private audio tools from the running, signed one-file server. Never download on boot."""

from dataclasses import dataclass
import hashlib
import os
import platform
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

VERSION = "8.1.4"
SOURCE = f"ffmpeg-{VERSION}.tar.xz"
SOURCE_SHA256 = "8155bdaf6640bfcec206d543a152832d1737a225eb64edf7d9e4f912f0f04bac"
ARCHIVE = "cuckoocue-audio.zip"
DOCUMENTS = (SOURCE, "COPYING.LGPLv2.1", "build_audio.sh", "BUILD.txt")
TOOLS = ("ffmpeg", "ffprobe")
MAX_FILE = 32 * 1024**2


@dataclass(frozen=True)
class Bundle:
    folder: Path
    digest: str
    target: str

    def command(self, name):
        if name not in TOOLS:
            raise ValueError("Unknown audio tool")
        return self.folder / (name + (".exe" if os.name == "nt" else ""))


_active: Bundle | None = None


def command(name):
    if _active is not None:
        return str(_active.command(name))
    if getattr(sys, "frozen", False):
        raise RuntimeError("Native audio runtime is not active")
    return name  # Source checkouts and the system-managed container.


def platform_id():
    # Match the x64 Windows interpreter even when emulated on ARM.
    if sys.platform == "win32":
        import sysconfig
        if sysconfig.get_platform() == "win-amd64":
            return "win32-AMD64"
    return sys.platform + "-" + platform.machine()


def available():
    return _active is not None


def unpack(root, spec):
    """Only fixed filenames can be created in the private extraction directory."""
    archive = root / ARCHIVE
    if archive.is_symlink() or archive.is_junction() or not archive.is_file() or archive.stat().st_size > MAX_FILE * 3:
        raise ValueError("Invalid embedded audio bundle")
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != spec["sha256"]:
            raise ValueError("Damaged embedded audio bundle")
        stream.seek(0)
        with ZipFile(stream) as package:
            expected = set(TOOLS + DOCUMENTS)
            if len(package.infolist()) != len(expected) or set(package.namelist()) != expected:
                raise ValueError("Unexpected audio bundle contents")
            if any(not 0 < item.file_size <= MAX_FILE for item in package.infolist()):
                raise ValueError("Invalid audio bundle size")
            bundle = Bundle(Path(tempfile.mkdtemp(prefix="audio-", dir=root)), digest, spec["target"])
            for name in TOOLS:
                path = bundle.command(name)
                with path.open("xb") as out:
                    out.write(package.read(name))
                path.chmod(0o700)
            return bundle


def activate(root, spec):
    """A missing or unusable tool must fail the trial before /health is available."""
    global _active
    from .mp3 import MP3

    if spec["target"] != platform_id():
        raise ValueError("Wrong native audio platform")
    bundle = unpack(root, spec)
    for name in TOOLS:
        result = subprocess.run([str(bundle.command(name)), "-version"], cwd=bundle.folder,
                                stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=8,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.stdout.split()[:3] != [name.encode(), b"version", VERSION.encode()]:
            raise ValueError("Unexpected native audio tool version")
    _active = bundle
    try:
        cue = MP3(root / "listening/static/announcements/en-start.mp3")
        if not any(cue.decode(44100, 4096)):
            raise ValueError("Silent audio runtime probe")
    except BaseException:
        _active = None
        raise
    return {"version": VERSION, "target": bundle.target, "sha256": bundle.digest, "decoded": True}


def export_source(root, destination):
    """Provide the exact source, build instructions and license without network access."""
    with ZipFile(root / ARCHIVE) as package:
        destination.mkdir(mode=0o700)
        for name in DOCUMENTS:
            with (destination / name).open("xb") as out:
                out.write(package.read(name))
