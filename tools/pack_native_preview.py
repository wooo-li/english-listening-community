"""Prepare a platform-specific test feed in a new directory. No upload."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time


def pack(binary, key, folder, version, *, channel="preview"):
    pattern = r"5\.\d{1,4}\.\d{1,4}" + (r"rc[1-9][0-9]{0,3}" if channel == "candidate" else "")
    if not re.fullmatch(pattern, version):
        raise ValueError("Expected a 5.x release candidate")
    if channel not in {"preview", "candidate"}:
        raise ValueError("Use sign_native_feed.py for stable distributions")
    identity = subprocess.check_output([binary, "--identity"], text=True, timeout=30).strip()
    if not re.fullmatch("cuckoocue-" + channel + r"/[a-z0-9]+/[\w-]+/1/" + re.escape(version) + "/[a-f0-9]{64}", identity):
        raise ValueError("Unexpected program identity")
    if channel != "preview":
        public = subprocess.check_output(["openssl", "rsa", "-in", key, "-pubout"])
        if identity.split("/")[-1] != hashlib.sha256(public).hexdigest():
            raise ValueError("Signing key does not match the installed trust anchor")
    payload = binary.read_bytes()
    if not 0 < len(payload) <= 256 * 1024**2:
        raise ValueError("Unsupported artifact size")
    sha = hashlib.sha256(payload).hexdigest()
    data = dict(version=version, identity=identity, sha256=sha, channel=channel, deployment="native",
                min_launcher=1, bytes=len(payload), expires=int(time.time()) + 7*86400)
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    signature = subprocess.check_output(["openssl", "dgst", "-sha256", "-sign", key], input=raw)
    folder.mkdir(parents=True, exist_ok=False)
    (folder / (sha + ".bin")).write_bytes(payload)
    (folder / "manifest.json").write_bytes(raw)
    (folder / "manifest.sig").write_bytes(signature)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("binary", type=Path)
    p.add_argument("private_key", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("version")
    p.add_argument("--channel", choices=("preview", "candidate"), default="preview")
    args = p.parse_args()
    pack(args.binary.resolve(), args.private_key, args.destination, args.version, channel=args.channel)
