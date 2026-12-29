"""Portable signed release contract. No network, process control or household DB."""
import base64
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

PROTOCOL = 1
DATA_FORMAT = 1
NATIVE = frozenset({"darwin-arm64", "win32-AMD64", "linux-x86_64", "linux-aarch64"})
CONTAINERS = frozenset({"docker-amd64", "docker-arm64"})
BRIDGE = "5.1.3"
GIT_LIMIT = 95 * 1024**2
MAX_BINARY = GIT_LIMIT  # Immutable 5.1.2 parents recheck every entry at boot.
MAX_COMPONENT = 2**31 - 1


def asset_name(target):
    if target in CONTAINERS:
        target = "nas"
    elif target not in NATIVE:
        raise ValueError("Unknown installation target")
    return f"CuckooCue-Update-{target}.bin"


def audio_name(target):
    if target not in NATIVE:
        raise ValueError("Audio runtime requires a native platform")
    return f"CuckooCue-Audio-{target}.bin"


def components(version, target, items):
    """No executable names, commands or URLs supplied by an update."""
    if items == {}:
        return {}
    if version_order(version) <= version_order(BRIDGE):
        raise ValueError("The 5.1.3 bridge must be self-contained")
    _fields(items, {audio_name(target)})
    spec = items[audio_name(target)]
    _fields(spec, {"sha256", "size"})
    _positive(spec["size"], MAX_COMPONENT)
    _digest(spec["sha256"])
    return items


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def verify_signature(raw, signature, key):
    """Verify exactly the signed bytes against the installed key, including on Windows."""
    if os.name == "nt":
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
        public = serialization.load_pem_public_key(key.read_bytes())
        if not isinstance(public, rsa.RSAPublicKey) or public.key_size < 2048:
            raise ValueError("Invalid signing key")
        try:
            public.verify(signature.read_bytes(), raw, padding.PKCS1v15(), hashes.SHA256())
        except InvalidSignature:
            raise ValueError("Invalid signature") from None
    else:
        subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", key,
                        "-signature", signature], input=raw, check=True, capture_output=True, timeout=5)


def unpack(raw):
    """Envelope shared with the original signed native feed."""
    if len(raw) > 16384:
        raise ValueError("Oversized signed offer")
    envelope = json.loads(raw)
    if not isinstance(envelope, dict) or set(envelope) != {"manifest", "signature"}:
        raise ValueError("Invalid signed offer")
    if not all(isinstance(value, str) for value in envelope.values()):
        raise ValueError("Invalid signed offer encoding")
    body, signature = (base64.b64decode(envelope[k], validate=True) for k in ("manifest", "signature"))
    if not 0 < len(body) <= 4096 or not 0 < len(signature) <= 8192:
        raise ValueError("Invalid signed offer length")
    return body, signature


def version_order(version):
    if not isinstance(version, str) or not re.fullmatch(r"5\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})", version):
        raise ValueError("Expected a stable 5.x release")
    return tuple(map(int, version.split(".")))


def _fields(record, keys):
    if type(record) is not dict or record.keys() != keys:
        raise ValueError("Unexpected manifest fields")


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
        raise ValueError("Invalid artifact digest")
    return value


def _positive(value, limit=2**63 - 1):
    if type(value) is not int or not 0 < value <= limit:
        raise ValueError("Invalid manifest integer")
    return value


def _binary(record):
    _fields(record, {"sha256", "size"})
    _positive(record["size"], MAX_BINARY)
    return _digest(record["sha256"])


def validate(record):
    """A single version covers all targets. No URLs, path names or commands on the wire."""
    _fields(record, {"schema", "channel", "version", "serial", "issued", "withdrawn", "inventory",
                     "min_launcher", "data_format", "rollback", "native", "docker"})
    if record["schema"] != "cuckoocue.pair/1" or record["channel"] != "stable":
        raise ValueError("Unknown release protocol")
    if version_order(record["version"]) < (5, 1, 0):
        raise ValueError("Legacy installs require an explicit launcher handoff")
    for field in ("serial", "issued", "min_launcher", "data_format"):
        _positive(record[field])
    if type(record["withdrawn"]) is not bool or type(record["rollback"]) is not bool:
        raise ValueError("Invalid release policy")
    _digest(record["inventory"])
    _fields(record["native"], NATIVE)
    # Native uses one executable with both roles. Docker uses a multi-arch
    # server index and a portable worker, never the launcher image as a worker.
    digests = [_binary(record["native"][target]) for target in NATIVE]
    docker = record["docker"]
    _fields(docker, {"server_index", "updater"})
    digests.extend((_digest(docker["server_index"]), _binary(docker["updater"])))
    if record["version"] == BRIDGE and record["min_launcher"] != 1:
        raise ValueError("Bridge must work on 5.1.2")
    if len(set(digests)) != len(digests):
        raise ValueError("Reused artifact across targets or roles")


@dataclass(frozen=True)
class Pair:
    version: str
    target: str
    server: str
    updater: str
    manifest: str


def select(record, target):
    """Resolve the two required runtime digests from a verified offer."""
    validate(record)
    if record["withdrawn"]:
        raise ValueError("Withdrawn release")
    if target in NATIVE:
        server = updater = record["native"][target]["sha256"]
    elif target in CONTAINERS:
        server = record["docker"]["server_index"]
        updater = record["docker"]["updater"]["sha256"]
    else:
        raise ValueError("Unknown installation target")
    return Pair(record["version"], target, server, updater, hashlib.sha256(encoded(record)).hexdigest())


def check_files(record, target, program, *, image=None):
    """Check the actual program and, on Docker, the pulled official image reference."""
    pair = select(record, target)
    if target in NATIVE:
        artifact = record["native"][target]
        expected = None
    else:
        artifact = record["docker"]["updater"]
        expected = f"ghcr.io/wooo-li/cuckoocue:{pair.version}@sha256:{pair.server}"
    if image != expected or program.is_symlink() or not program.is_file():
        raise ValueError("Unexpected program or image")
    with program.open("rb") as stream:
        if (os.fstat(stream.fileno()).st_size != artifact["size"]
                or hashlib.file_digest(stream, "sha256").hexdigest() != artifact["sha256"]):
            raise ValueError("Program differs from signed release")
    return pair


def verified(packet, key, *, online=True):
    body, signature = unpack(packet)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "manifest.sig"
        path.write_bytes(signature)
        verify_signature(body, path, key)
    record = json.loads(body)
    validate(record)
    if encoded(record) != body:
        raise ValueError("Noncanonical release manifest")
    if online and record["issued"] > time.time() + 300:
        raise ValueError("Future update notice")
    return record


def check_successor(previous, notice):
    """The newest seen notice survives a failed trial or rollback."""
    if previous == notice:
        return
    before, after = version_order(previous["version"]), version_order(notice["version"])
    if after < before or notice["serial"] <= previous["serial"] or notice["issued"] < previous["issued"]:
        raise ValueError("Stale update notice")
    if after == before and (previous["withdrawn"] or notice != dict(
            previous, serial=notice["serial"], issued=notice["issued"], withdrawn=True)):
        raise ValueError("Replacement or reinstated release")


def check_upgrade(active, notice, launcher=PROTOCOL):
    if notice["withdrawn"] or version_order(notice["version"]) <= version_order(active["version"]):
        raise ValueError("Expected a newer available release")
    if notice["min_launcher"] > launcher:
        raise ValueError("Launcher upgrade required")
    if not notice["rollback"] or notice["data_format"] != active["data_format"]:
        raise ValueError("Manual migration required")
