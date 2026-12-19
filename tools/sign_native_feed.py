"""Offline native feed preparation. Never execute an input program or publish files."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

if __package__:
    from . import native_feed as feed
    from . import release_gate_v5 as gate
else:
    import native_feed as feed
    import release_gate_v5 as gate


def identity(platform, version, trust):
    system, machine = platform.split("-", 1)
    return f"cuckoocue-stable/{system}/{machine}/{feed.LAUNCHER}/{version}/{trust}"


def read_previous(directory, target, public, trust):
    path = directory / "stable" / target / feed.OFFER
    gate.check(path.stat().st_size <= 16384, "Invalid previous offer size")
    body, sig = feed.unpack(path.read_bytes())
    with tempfile.TemporaryDirectory() as temp:
        signature = Path(temp) / "previous.sig"
        signature.write_bytes(sig)
        subprocess.run(["openssl", "dgst", "-sha256", "-verify", public, "-signature", signature],
                       input=body, check=True, capture_output=True)
    # Expired metadata is valid history for offline recovery, never a live offer.
    data = feed.stable_record(json.loads(body), None)
    gate.check(data["identity"] == identity(target, data["version"], trust), "Wrong previous platform or key")
    return data


def snapshot_records(directory, public):
    trust = gate.file_record(public)["sha256"]
    records = {p: read_previous(directory, p, public, trust) for p in gate.PLATFORMS}
    gate.check(len({(d["version"], d["serial"], d["issued"], d["withdrawn"])
                    for d in records.values()}) == 1, "Mixed update snapshots")
    return records


def verify_snapshot(directory, public, minimum_hours=0):
    """Verify a published-tree copy without a private key or network access."""
    gate.check(0 <= minimum_hours <= 168, "Invalid renewal window")
    now = time.time()
    for target, data in snapshot_records(directory, public).items():
        feed.stable_record(data, now)
        gate.check(data["expires"] - now >= minimum_hours * 3600, "Renew update notices")
        if not data["withdrawn"]:
            binary = directory / "stable" / target / (data["sha256"] + ".bin")
            gate.check(not binary.is_symlink() and gate.file_record(binary) ==
                       dict(size=data["bytes"], sha256=data["sha256"]), "Missing or changed program")
    print("Withdrawn" if data["withdrawn"] else "Available", data["version"], "serial", data["serial"],
          "expires", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(data["expires"])))


def issue(directory, target, key, trust, receipt, binary, previous, action, now):
    """Create a single platform directory from approved bytes, or renew a signed record."""
    gate.check(target in gate.PLATFORMS and action in {"offer", "renew", "withdraw"}, "Invalid operation")
    serial = 1
    if previous:
        gate.check(now >= previous["issued"], "Check signing clock")
        serial = previous["serial"] + 1
    if action == "offer":
        version = receipt["version"]
        gate.check(receipt["platform"] == target and receipt["trust"] == trust
                   and receipt["channel"] == "stable" and version == gate.VERSION, "Wrong receipt")
        if previous:
            gate.check(tuple(map(int, version.split("."))) > tuple(map(int, previous["version"].split("."))),
                       "Use renew for identical bytes or prepare a higher version")
        data = dict(version=version, identity=identity(target, version, trust), channel="stable",
                    deployment="native", min_launcher=feed.LAUNCHER, withdrawn=False,
                    sha256=receipt["payload"], bytes=binary.stat().st_size)
    else:
        gate.check(previous is not None, "Missing history")
        data = dict(previous, withdrawn=previous["withdrawn"] or action == "withdraw")
    data.update(serial=serial, issued=now, expires=now + feed.LIFETIME)
    feed.stable_record(data, now)
    directory.mkdir(parents=True, exist_ok=False)
    if not data["withdrawn"]:
        gate.check(not binary.is_symlink() and binary.is_file() and binary.stat().st_size == data["bytes"],
                   "Missing or unexpected program")
        copy = directory / (data["sha256"] + ".bin")
        shutil.copyfile(binary, copy)
        gate.check(gate.file_record(copy) == dict(size=data["bytes"], sha256=data["sha256"]),
                   "Program differs from approved digest")
    body = gate.encoded(data)
    signature = subprocess.check_output(["openssl", "dgst", "-sha256", "-sign", key], input=body)
    (directory / feed.OFFER).write_bytes(gate.encoded(dict(
        manifest=base64.b64encode(body).decode("ascii"), signature=base64.b64encode(signature).decode("ascii"))))
    return data


def prepare(action, key, output, *, previous=None, initial=False, approval=None, manifest=None, payloads=None):
    """Sign one coherent four-platform snapshot into a fresh, local directory."""
    gate.check(initial != (previous is not None) and (not initial or (
        action == "offer" and gate.VERSION == "5.0.0")), "Supply verified history or explicitly initialize v5.0.0")
    gate.check(not output.exists() and not output.is_symlink(), "Use a new output directory")
    gate.check(not key.resolve().is_relative_to(Path(__file__).resolve().parents[1]), "Keep keys outside the checkout")
    now = int(time.time())
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        public = work / "public.pem"
        subprocess.run(["openssl", "rsa", "-in", key, "-pubout", "-out", public], check=True)
        trust = gate.file_record(public)["sha256"]
        if action == "offer":
            gate.check(manifest and payloads and approval, "Supply the independently approved manifest and payloads")
            raw = manifest.read_bytes()
            gate.check(hashlib.sha256(raw).hexdigest() == approval, "Release approval mismatch")
            doc = json.loads(raw)
            reports = doc["platforms"]
            images = gate.validate(reports, doc["build"], trust=trust)
            gate.check(doc["mode"] == "stable" and doc["schema"] == 1 and doc["images"] == images,
                       "Invalid release inventory")
            gate.check_files(doc["kits"], {gate.WEB, gate.MANUAL, f"CuckooCue-Server-Compose-{gate.VERSION}.zip"})
        else:
            gate.check(not any((approval, manifest, payloads)), "Renewal and withdrawal accept no new inputs")
        prior = snapshot_records(previous, public) if previous else {}
        snapshot = work / "next"
        for target in sorted(gate.PLATFORMS):
            before = prior.get(target)
            if action == "offer":
                receipt = reports[target]["receipt"]
                binary = payloads / (receipt["payload"] + ".bin")
            else:
                receipt = None
                binary = previous / "stable" / target / (before["sha256"] + ".bin")
            signed = issue(snapshot / "stable" / target, target, key, trust, receipt, binary, before, action, now)
            gate.check(read_previous(snapshot, target, public, trust) == signed, "Signature self-check failed")
        snapshot.rename(output)
    print("Verified offline snapshot", signed["version"], signed["serial"], "expires", signed["expires"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    verify = actions.add_parser("verify", help="Read-only check of a complete feed snapshot")
    verify.add_argument("directory", type=Path)
    verify.add_argument("--public", type=Path, required=True)
    verify.add_argument("--minimum-hours", type=int, default=0)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--key", type=Path, required=True)
    common.add_argument("--output", type=Path, required=True)
    offer = actions.add_parser("offer", parents=[common])
    history = offer.add_mutually_exclusive_group(required=True)
    history.add_argument("--previous", type=Path)
    history.add_argument("--initial", action="store_true")
    offer.add_argument("--approval", required=True, help="Independently approved SHA-256 of CuckooCue-release.json")
    offer.add_argument("--manifest", type=Path, required=True)
    offer.add_argument("--payloads", type=Path, required=True)
    for mode in ("renew", "withdraw"):
        actions.add_parser(mode, parents=[common]).add_argument("--previous", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "verify":
        verify_snapshot(args.directory, args.public, args.minimum_hours)
    else:
        prepare(**vars(args))
