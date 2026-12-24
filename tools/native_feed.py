"""Pinned native feeds. Only metadata is fetched before explicit confirmation."""
from contextlib import closing
import base64
import hashlib
import io
import json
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
STABLE_SCHEMA = 2
# Each stable binary is a single Git blob, with headroom for the repository limit.
STABLE_LIMIT = 95 * 1024**2
OFFER = "offer.json"


def stable_record(data, now):
    """Stable offers have no expiry. Reject future issuance on online checks."""
    if not isinstance(data, dict):
        raise ValueError("Invalid stable metadata")
    issued = data.get("issued")
    serial = data.get("serial")
    version = data.get("version")
    if (type(data.get("schema")) is not int or data["schema"] != STABLE_SCHEMA or "expires" in data
            or data.get("channel") != "stable" or type(issued) is not int or issued <= 0
            or (now is not None and issued > now + 300)
            or type(serial) is not int or not 0 < serial < 2**63
            or type(data.get("withdrawn")) is not bool
            or data.get("deployment") != "native" or type(data.get("min_launcher")) is not int
            or data["min_launcher"] != LAUNCHER
            or type(data.get("bytes")) is not int or not 0 < data["bytes"] <= STABLE_LIMIT
            or not isinstance(data.get("sha256"), str) or not re.fullmatch("[0-9a-f]{64}", data["sha256"])
            or not isinstance(version, str) or not re.fullmatch(r"5[.](0|[1-9][0-9]{0,3})[.](0|[1-9][0-9]{0,3})", version)):
        raise ValueError("Invalid stable metadata")
    return data


def unpack(raw):
    # One response binds a signature to its exact bytes across CDN cache refreshes.
    envelope = json.loads(raw)
    if not isinstance(envelope, dict) or set(envelope) != {"manifest", "signature"}:
        raise ValueError("Invalid signed offer")
    body, signature = (base64.b64decode(envelope[k], validate=True) for k in ("manifest", "signature"))
    if not 0 < len(body) <= 4096 or not 0 < len(signature) <= 8192:
        raise ValueError("Invalid signed offer length")
    return body, signature


def fetch(name, out, limit, progress=None):
    if CHANNEL == "candidate":
        raise ValueError("Candidates use only local signed bundles")
    if name not in (OFFER, "manifest.json", "manifest.sig") and not re.fullmatch("[0-9a-f]{64}[.]bin", name):
        raise ValueError("Invalid asset name")
    with closing(http.client.HTTPSConnection(HOST, timeout=15)) as conn:
        conn.request("GET", BASE + name, headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache"})
        response = conn.getresponse()
        if response.status != 200:
            raise ConnectionError("Update service unavailable")
        written = 0
        while block := response.read(128 * 1024):
            written += len(block)
            if written > limit:
                raise ValueError("Oversized preview")
            out.write(block)
            if progress:
                progress(written, limit)
        return written


def check(data, *, now=None, installed=False):
    if CHANNEL == "stable":
        stable_record(data, None if installed else (time.time() if now is None else now))
        if installed and data["withdrawn"]:
            raise ValueError("Withdrawal is not an installable manifest")
        return data
    if (data.get("channel") != CHANNEL or data.get("deployment") != "native"
            or type(data.get("min_launcher")) is not int or not 1 <= data["min_launcher"] <= LAUNCHER
            or type(data.get("bytes")) is not int or not 0 < data["bytes"] <= LIMIT
            or type(data.get("expires")) is not int or data["expires"] <= (0 if installed else time.time() if now is None else now)
            or not re.fullmatch("[0-9a-f]{64}", str(data.get("sha256")))):
        raise ValueError("Incompatible or expired feed")
    return data


def metadata(directory, verify):
    if CHANNEL == "stable":
        packet = io.BytesIO()
        fetch(OFFER, packet, 16384)
        body, signature = unpack(packet.getvalue())
        for name, content in (("manifest.json", body), ("manifest.sig", signature)):
            with (directory / name).open("xb") as out:
                out.write(content)
    else:
        for name, maximum in (("manifest.json", 4096), ("manifest.sig", 8192)):
            with (directory / name).open("xb") as out:
                fetch(name, out, maximum)
    return check(verify(directory))


def latest(verify):
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        return metadata(Path(tmp), verify)


def download(directory, verify, binary, version, pinned, progress, observe=None):
    data = metadata(directory, verify)
    if observe:
        observe(data)
    if data.get("withdrawn") or data["version"] != version or data["sha256"] != pinned:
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
