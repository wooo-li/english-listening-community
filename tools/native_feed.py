"""Pinned preview feed. Only metadata is fetched before explicit confirmation."""
from contextlib import closing
import hashlib
import http.client
import os
import platform
import re
import shutil
import sys
import tempfile
import time

# The candidate staging tool writes the distribution settings in a clean export.
CHANNEL = "preview"
if CHANNEL == "stable":
    HOST = "raw.githubusercontent.com"
    BASE = f"/wooo-li/english-listening-community/updates-v5/stable/{sys.platform}-{platform.machine()}/"
else:
    HOST = "wooo-li.github.io"
    BASE = f"/english-listening-community/preview/{sys.platform}-{platform.machine()}/"
LIMIT = 256 * 1024 * 1024
LAUNCHER = 1


def fetch(name, out, limit, progress=None):
    if CHANNEL == "candidate":
        raise ValueError("Candidates use only local signed bundles")
    if not re.fullmatch(r"[a-z0-9.\-]+", name):
        raise ValueError("Invalid asset name")
    with closing(http.client.HTTPSConnection(HOST, timeout=15)) as conn:
        conn.request("GET", BASE + name, headers={"Accept-Encoding": "identity"})
        response = conn.getresponse()
        if response.status != 200:
            raise ConnectionError("Preview unavailable")
        written = 0
        while block := response.read(128 * 1024):
            written += len(block)
            if written > limit:
                raise ValueError("Oversized preview")
            out.write(block)
            if progress:
                progress(written, limit)
        return written


def check(data, *, now=None):
    if (data.get("channel") != CHANNEL or data.get("deployment") != "native"
            or type(data.get("min_launcher")) is not int or not 1 <= data["min_launcher"] <= LAUNCHER
            or type(data.get("bytes")) is not int or not 0 < data["bytes"] <= LIMIT
            or type(data.get("expires")) is not int or data["expires"] <= (time.time() if now is None else now)
            or not re.fullmatch("[0-9a-f]{64}", str(data.get("sha256")))):
        raise ValueError("Incompatible or expired feed")
    return data


def metadata(directory, verify):
    for name, maximum in (("manifest.json", 4096), ("manifest.sig", 8192)):
        with (directory / name).open("xb") as out:
            fetch(name, out, maximum)
    return check(verify(directory))


def latest(verify):
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        return metadata(Path(tmp), verify)


def download(directory, verify, binary, version, pinned, progress):
    data = metadata(directory, verify)
    if data["version"] != version or data["sha256"] != pinned:
        raise ValueError("Offer changed")
    if shutil.disk_usage(directory).free < data["bytes"] + 16 * 1024**2:
        raise OSError("Insufficient space")
    partial = directory / "download.partial"
    try:
        with partial.open("xb") as out:
            count = fetch(data["sha256"] + ".bin", out, data["bytes"], progress)
            out.flush()
            os.fsync(out.fileno())
        with partial.open("rb") as stream:
            if count != data["bytes"] or hashlib.file_digest(stream, "sha256").hexdigest() != pinned:
                raise ValueError("Incomplete or damaged payload")
        check(data)
        partial.replace(directory / binary)
    finally:
        partial.unlink(missing_ok=True)
