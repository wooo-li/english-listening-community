"""Shared, fixed-origin transport and immutable program cache for paired updates."""
from contextlib import closing
import hashlib
import http.client
import os
import re
import shutil
import tempfile

from . import update_protocol as protocol

HOST = "raw.githubusercontent.com"
BASE = "/wooo-li/english-listening-community/updates-v5/paired/"


def fetch(name, maximum, out, progress=None):
    if not re.fullmatch(r"latest\.json|versions/5\.[0-9]+\.[0-9]+\.json|files/[a-f0-9]{64}\.bin", name):
        raise ValueError("Unexpected update resource")
    with closing(http.client.HTTPSConnection(HOST, timeout=15)) as connection:
        connection.request("GET", BASE+name, headers={"Cache-Control": "no-cache", "Accept-Encoding": "identity"})
        response = connection.getresponse()
        if response.status != 200:
            raise ConnectionError("Update service unavailable")
        count = 0
        while block := response.read(128 * 1024):
            count += len(block)
            if count > maximum:
                raise ValueError("Oversized update resource")
            out.write(block)
            if progress:
                progress(count, maximum)


def notice(key, version=None):
    import io
    out = io.BytesIO()
    fetch("latest.json" if version is None else f"versions/{version}.json", 16384, out)
    packet = out.getvalue()
    record = protocol.verified(packet, key)
    if version and record["version"] != version:
        raise ValueError("Wrong installed manifest")
    return packet, record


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
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as out:
        temp = type(dest)(out.name)
    try:
        with temp.open("wb") as out:
            if source is None:
                fetch("files/"+pair.updater+".bin", meta["size"], out, progress)
            else:
                with source.open("rb") as src:
                    shutil.copyfileobj(src, out)
            out.flush()
            if os.name != "nt":
                os.fchmod(out.fileno(), 0o700)
            os.fsync(out.fileno())
        protocol.check_files(record, target, temp, image=ref)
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
            for folder in (dest.parent, dest.parent.parent, root):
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
