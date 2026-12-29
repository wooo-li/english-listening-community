"""Replaceable native launcher. The fixed parent verifies the main program only.

The signed inventory authorizes downloads. The same spec in the selected
program authorizes offline launches, including 5.1.2 parent rollback.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from . import paired_feed as feed, update_network, update_protocol as protocol

INVENTORY = "CuckooCue-release.json"
RESERVE = 16 * 1024**2
EXECUTABLE = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"


def inventory(record, target):
    """Load the bounded, byte-for-byte inventory covered by the signed pair."""
    version = record["version"]
    data = io.BytesIO()
    update_network.release_download(feed.release_url(version, INVENTORY), data, 65536, None, exact=False)
    raw = data.getvalue()
    if hashlib.sha256(raw).hexdigest() != record["inventory"]:
        raise ValueError("Untrusted release inventory")
    doc = json.loads(raw)
    if (protocol.encoded(doc) != raw or doc["schema"] != 1 or doc["mode"] != "stable"
            or doc["build"]["version"] != version):
        raise ValueError("Unexpected release inventory")
    report = doc["platforms"][target]
    if (report["build"] != doc["build"] or report["receipt"]["platform"] != target
            or report["updates"][protocol.asset_name(target)] != record["native"][target]):
        raise ValueError("Inventory belongs to another program")
    return protocol.components(version, target, report.get("components", {}))


def linked(path):
    return path.is_symlink() or path.is_junction()


def location(root, program_digest):
    if not re.fullmatch("[0-9a-f]{64}", program_digest):
        raise ValueError("Invalid program identity")
    base = root / "paired-components"
    slot = base / program_digest
    for folder in (base, slot):
        if linked(folder):
            raise ValueError("Linked component directory")
    path = slot / EXECUTABLE
    if linked(path):
        raise ValueError("Linked audio runtime")
    return path


def verify(path, spec):
    if linked(path) or not path.is_file():
        raise ValueError("Missing audio runtime")
    with path.open("rb") as stream:
        st = os.fstat(stream.fileno())
        if (st.st_nlink != 1 or st.st_size != spec["size"]
                or hashlib.file_digest(stream, "sha256").hexdigest() != spec["sha256"]):
            raise ValueError("Damaged audio runtime")


def probe(path):
    # No shell, search path, filename or arguments supplied by the release.
    subprocess.run([str(path.resolve(strict=True)), "-version"], cwd=path.parent,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=8, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def cached(path, spec):
    try:
        verify(path, spec)
    except (OSError, ValueError):
        return False
    return True


def install(path, spec, write):
    for folder in (path.parent.parent, path.parent):
        folder.mkdir(mode=0o700, exist_ok=True)
        if linked(folder):
            raise ValueError("Linked component directory")
    if shutil.disk_usage(path.parent).free < spec["size"] + RESERVE:
        raise OSError("Insufficient space for audio runtime")
    if path.exists():
        # Only repair a corrupt, non-linked file in this exact candidate slot.
        if linked(path) or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("Unsafe component destination")
        path.unlink()
    feed.publish(path, write, lambda temp: verify(temp, spec))


def activate(root, binary, components, *, bundled=None):
    """Never fetch on boot. Failure here precedes /health and rejects the trial."""
    if not components:
        return None
    spec, = components.values()
    with binary.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    path = location(root, digest)
    if bundled is not None and not cached(path, spec):
        verify(bundled, spec)
        def copy(out):
            with bundled.open("rb") as source:
                shutil.copyfileobj(source, out)
        install(path, spec, copy)
    verify(path, spec)
    probe(path)
    return path


def prune(root, keep):
    """Only at the next serialized stage. Keep the active and fallback slots."""
    base = root / "paired-components"
    if linked(base) or not base.is_dir():
        return
    for folder in base.iterdir():
        if (folder.name in keep or not re.fullmatch("[0-9a-f]{64}", folder.name)
                or linked(folder) or not folder.is_dir()):
            continue
        path = folder / EXECUTABLE
        if path.is_file() and not linked(path) and path.stat().st_nlink == 1:
            path.unlink()
            if not any(folder.iterdir()):
                folder.rmdir()


def stage(root, record, target, state, progress, inspect):
    """Download before the scheduler fence. Report bytes for cache misses only."""
    pair = protocol.select(record, target)
    items = inventory(record, target)
    active = {p.updater for p in (state["active"], state["previous"]) if p}
    if pair.updater in active:
        raise ValueError("Cannot overwrite an installed slot")
    prune(root, active | {pair.updater})
    main = feed.program(root, pair)
    main_bytes = 0 if main.exists() else record["native"][target]["size"]
    component_bytes = 0
    if items:
        (name, spec), = items.items()
        path = location(root, pair.updater)
        if not cached(path, spec):
            component_bytes = spec["size"]
    total = main_bytes + component_bytes
    if shutil.disk_usage(root).free < total + RESERVE:
        raise OSError("Insufficient space for update")
    def report(count, _):
        if progress:
            progress(count, total)
    binary = feed.cache(root, record, target, progress=report)
    if inspect(binary, pair.version) != items:
        raise ValueError("Program and signed component inventory disagree")
    if items:
        if component_bytes:
            def write(out):
                update_network.release_download(feed.release_url(pair.version, name), out, component_bytes,
                                               lambda n, size: report(main_bytes+n, size))
            install(path, spec, write)
        verify(path, spec)
        probe(path)
    return binary
