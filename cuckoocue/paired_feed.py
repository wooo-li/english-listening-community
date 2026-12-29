"""Shared, fixed-origin transport and immutable program cache for paired updates."""
from cuckoocue import update_network
import hashlib
import os
import re
import shutil
import tempfile

from . import update_protocol as protocol

HOST = "raw.githubusercontent.com"
BASE = "/wooo-li/english-listening-community/updates-v5/paired/"


def fetch(name, maximum, out, progress=None):
    if not re.fullmatch(r"release\.json|versions/5\.[0-9]+\.[0-9]+\.json", name):
        raise ValueError("Unexpected update resource")
    return update_network.download(HOST, BASE + name, out, maximum, progress)


def notice(key, version=None):
    import io
    out = io.BytesIO()
    fetch("release.json" if version is None else f"versions/{version}.json", 16384, out)
    packet = out.getvalue()
    record = protocol.verified(packet, key)
    if version and record["version"] != version:
        raise ValueError("Wrong installed manifest")
    if record["min_launcher"] > protocol.PROTOCOL:
        raise ValueError("Launcher upgrade required")
    return packet, record


def release_url(version, name):
    protocol.version_order(version)
    return f"https://github.com/wooo-li/english-listening-community/releases/download/v{version}/{name}"


def download_program(pair, size, out, progress):
    url = release_url(pair.version, protocol.asset_name(pair.target))
    update_network.release_download(url, out, size, progress)


def image(pair):
    return f"ghcr.io/wooo-li/cuckoocue:{pair.version}@sha256:{pair.server}"


def program(root, pair):
    # Keep the executable name and suffix for Windows and macOS.
    name = {"darwin-arm64": "CuckooCue Server", "win32-AMD64": "server.exe"}.get(
        pair.target, "worker.pyz" if pair.target in protocol.CONTAINERS else "server")
    return root / "paired-builds" / pair.updater / name


def sync(folder):
    if os.name != "nt":
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def cache(root, record, target, *, source=None, progress=None):
    pair = protocol.select(record, target)
    dest = program(root, pair)
    for folder in (dest.parent.parent, dest.parent):
        folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)():
            raise ValueError("Linked build folder")
    meta = record["native"][target] if target in protocol.NATIVE else record["docker"]["updater"]
    ref = None if target in protocol.NATIVE else image(pair)
    if dest.exists():
        protocol.check_files(record, target, dest, image=ref)
        return dest
    if shutil.disk_usage(root).free < meta["size"] + 16 * 1024**2:
        raise OSError("Insufficient space to stage update")
    def write(out):
        if source is None:
            download_program(pair, meta["size"], out, progress)
        else:
            with source.open("rb") as src:
                shutil.copyfileobj(src, out)
    return publish(dest, write, lambda path: protocol.check_files(record, target, path, image=ref))


def publish(dest, write, verify):
    """Publish one validated executable on the same filesystem as its final slot."""
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as out:
        temp = type(dest)(out.name)
    try:
        with temp.open("wb") as out:
            write(out)
            out.flush()
            if os.name != "nt":
                os.fchmod(out.fileno(), 0o700)
            os.fsync(out.fileno())
        verify(temp)
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
            move.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
            move.restype = wintypes.BOOL
            if not move(str(temp), str(dest), 8):  # MOVEFILE_WRITE_THROUGH
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            temp.rename(dest)
            for folder in (dest.parent, dest.parent.parent, dest.parent.parent.parent):
                sync(folder)
            if os.sys.platform == "darwin":
                import fcntl
                with dest.open("r+b") as stream:
                    fcntl.fcntl(stream, fcntl.F_FULLFSYNC)
        return dest
    finally:
        temp.unlink(missing_ok=True)


def enroll(journal, version, source, *, ref=None):
    """Bootstrap only before first web update. Ordinary launches never need a network."""
    root = journal.path.parent
    marker = root / "paired.enabled"
    if not journal.path.exists():
        if marker.exists():
            raise ValueError("Missing installed release journal")
        packet, record = notice(journal.key, version)
        protocol.check_files(record, journal.target, source, image=ref)
        cache(root, record, journal.target, source=source)
        journal.initialize(packet)
    if not marker.exists():
        with marker.open("wb") as stream:
            stream.write(b"1")
            stream.flush()
            os.fsync(stream.fileno())
        sync(root)
    active = journal.status()["active"]
    if active.version != version:
        raise ValueError("Running version differs from selected version")
    journal.verify_active(source, image=ref)


def refresh(journal, *, version=None, pinned=None):
    packet, record = notice(journal.key)
    journal.observe(packet)
    if version:
        pair = protocol.select(record, journal.target)
        if pair.version != version or pair.manifest != pinned:
            raise ValueError("Update changed before switch")
        journal.check_offer(record)
    return record


def prune(root, journal):
    """Only remove completed, owned build files after acknowledgment."""
    state = journal.status()
    if state["phase"] not in {"done", "rolled_back"}:
        return
    keep = {p.updater for p in (state["active"], state["previous"]) if p}
    builds = root / "paired-builds"
    if builds.is_symlink() or not builds.is_dir():
        return
    name = program(root, state["active"]).name
    for folder in builds.iterdir():
        if (not re.fullmatch("[0-9a-f]{64}", folder.name) or folder.name in keep or folder.is_symlink()
                or not folder.is_dir() or folder.resolve().parent != builds.resolve()):
            continue
        path = folder / name
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != folder.name:
                    continue
            path.unlink()
            folder.rmdir()
