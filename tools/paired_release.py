"""Offline preparation of the paired update manifest. No publication or key discovery."""
import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from cuckoocue import update_protocol as protocol
from . import release_gate_v5 as gate


def build(inventory, programs, worker, public, *, serial, issued, rollback, data_format, min_launcher):
    """Bind the reviewed distribution, four native payloads and one portable NAS worker.

    The returned bytes need their own review before signing. A v5.0 inventory
    approval alone cannot authorize an executable with Docker access.
    """
    doc = json.loads(inventory)
    trust = gate.file_record(public)["sha256"]
    reports = doc["platforms"]
    images = gate.validate(reports, doc["build"], trust=trust)
    version = doc["build"]["version"]
    gate.check(doc["schema"] == 1 and doc["mode"] == "stable" and doc["images"] == images,
               "Expected a verified stable inventory")
    gate.check_files(doc["kits"], {gate.WEB, gate.MANUAL, gate.compose_kit(version)+".zip"})
    native = {}
    for target, report in reports.items():
        digest = report["receipt"]["payload"]
        program = programs / (digest + ".bin")
        gate.check(program.is_file() and not program.is_symlink(), "Missing native program")
        native[target] = gate.file_record(program)
        gate.check(native[target]["sha256"] == digest, "Native program differs from receipt")
    gate.check(worker.is_file() and not worker.is_symlink(), "Missing updater program")
    manifest = dict(schema="cuckoocue.pair/1", version=version, channel="stable", issued=issued,
                    inventory=hashlib.sha256(inventory).hexdigest(), serial=serial, withdrawn=False,
                    min_launcher=min_launcher, data_format=data_format, rollback=rollback, native=native,
                    docker=dict(server_index=images["server"]["digest"].removeprefix("sha256:"),
                                updater=gate.file_record(worker)))
    attachments = gate.public_files(doc)
    for name, spec in artifacts(manifest).items():
        gate.check(attachments[name] == spec, "Update differs from release attachment")
    protocol.validate(manifest)
    return protocol.encoded(manifest)


def sign(body, approval, key, public, *, previous=None):
    """Use only an explicitly approved manifest and verify the result before returning it."""
    gate.check(hashlib.sha256(body).hexdigest() == approval, "Unapproved update manifest")
    record = json.loads(body)
    protocol.validate(record)
    gate.check(protocol.encoded(record) == body, "Noncanonical update manifest")
    if previous is None:
        gate.check(record["serial"] == 1 and not record["withdrawn"], "Missing prior signed release")
    else:
        prior = protocol.verified(previous, public)
        gate.check(record["serial"] == prior["serial"] + 1, "Unexpected update serial")
        protocol.check_successor(prior, record)
        if record["withdrawn"]:
            gate.check(record["version"] == prior["version"], "Can only withdraw the current release")
    signature = subprocess.check_output(["openssl", "dgst", "-sha256", "-sign", key], input=body)
    packet = protocol.encoded(dict(manifest=base64.b64encode(body).decode(),
                                   signature=base64.b64encode(signature).decode()))
    gate.check(protocol.verified(packet, public) == record, "Signature self-check failed")
    return packet


def reviewed(folder, public, serial, issued):
    from .build_paired_worker import build as bundle
    from .release_v5 import ROOT, VERSION

    worker = folder / "worker.pyz"
    gate.check(worker.read_bytes() == bundle(ROOT, VERSION), "Worker differs from the launcher build")
    inventory = (folder / "files" / gate.MANIFEST).read_bytes()
    doc = json.loads(inventory)
    gate.check(len(inventory) <= 65536 and inventory == gate.encoded(doc), "Invalid release inventory")
    for report in doc["platforms"].values():
        target = report["receipt"]["platform"]
        for name, spec in protocol.components(VERSION, target, report.get("components", {})).items():
            path = folder / "files" / name
            gate.check(not path.is_symlink() and gate.file_record(path) == spec, "Component changed")
    return build(inventory, folder / "payloads", worker, public,
                 serial=serial, issued=issued, rollback=True,
                 data_format=protocol.DATA_FORMAT, min_launcher=protocol.PROTOCOL)


def artifacts(record):
    return {**{protocol.asset_name(t): spec for t, spec in record["native"].items()},
            gate.WORKER_ASSET: record["docker"]["updater"]}


def current(directory):
    # 5.1.2 snapshots predate the release-only channel.
    path = directory / "release.json"
    return (path if path.exists() else directory / "latest.json").read_bytes()


def write_notice(dest, packet, record):
    (dest / "release.json").write_bytes(packet)
    if record["version"] == protocol.BRIDGE:
        (dest / "latest.json").write_bytes(packet)


def verify(folder, public, directory):
    packet = (directory / "release.json").read_bytes()
    record = protocol.verified(packet, public)
    expected = reviewed(folder, public, record["serial"], record["issued"])
    gate.check(protocol.encoded(record) == expected, "Paired snapshot differs from approved inventory")
    versions = directory / "versions"
    gate.check((versions / (record["version"]+".json")).read_bytes() == packet, "Bootstrap mismatch")
    for path in versions.iterdir():
        before = protocol.verified(path.read_bytes(), public)
        gate.check(not path.is_symlink() and path.name == before["version"]+".json"
                   and not before["withdrawn"], "Unexpected installed manifest")
        protocol.check_successor(before, record)
    if record["version"] == protocol.BRIDGE:
        gate.check((versions / "5.1.2.json").is_file(), "Missing 5.1.2 enrollment record")
    for name, spec in artifacts(record).items():
        path = folder / "files" / name
        gate.check(not path.is_symlink() and gate.file_record(path) == spec, "Release attachment changed")
    if record["version"] != protocol.BRIDGE:
        gate.check({p.name for p in directory.iterdir()} == {"versions", "release.json"},
                   "Only signed metadata may advance after the bridge")
        return record
    gate.check((directory / "latest.json").read_bytes() == packet, "Bridge notice mismatch")
    files = directory / "files"
    gate.check({p.name for p in files.iterdir()} == {a["sha256"]+".bin" for a in artifacts(record).values()},
               "Unexpected paired payloads")
    for spec in artifacts(record).values():
        path = files / (spec["sha256"]+".bin")
        gate.check(not path.is_symlink() and gate.file_record(path) == spec, "Paired payload changed")
    return record


def prepare(folder, public, key, output, serial, issued, approval, previous=None):
    from .release_v5 import ROOT
    gate.check(not key.resolve().is_relative_to(ROOT) and not output.exists() and not output.is_symlink(),
               "Keep keys outside the checkout and use a new output directory")
    body = reviewed(folder, public, serial, issued)
    record = json.loads(body)
    if record["version"] == protocol.BRIDGE:
        gate.check(previous and (previous / "versions" / "5.1.2.json").is_file(),
                   "Missing 5.1.2 enrollment record")
    packet = sign(body, approval, key, public,
                  previous=current(previous) if previous else None)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp) / "paired"
        files, versions = dest / "files", dest / "versions"
        versions.mkdir(parents=True)
        if previous:
            prior = protocol.verified(current(previous), public)
            gate.check((previous / "versions" / (prior["version"]+".json")).is_file(), "Incomplete history")
            for path in (previous / "versions").iterdir():
                gate.check(path.is_file() and not path.is_symlink(), "Invalid bootstrap history")
                shutil.copyfile(path, versions / path.name)
        write_notice(dest, packet, record)
        with (versions / (record["version"]+".json")).open("xb") as out:
            out.write(packet)
        if record["version"] == protocol.BRIDGE:
            files.mkdir()
            for name, spec in artifacts(record).items():
                shutil.copyfile(folder / "files" / name, files / (spec["sha256"]+".bin"))
        verify(folder, public, dest)
        dest.rename(output)


def withdrawal(directory, public):
    record = protocol.verified(current(directory), public)
    gate.check(not record["withdrawn"], "Already withdrawn")
    return protocol.encoded(dict(record, serial=record["serial"]+1, withdrawn=True))


def withdraw(previous, public, key, output, approval):
    from .release_v5 import ROOT
    gate.check(not key.resolve().is_relative_to(ROOT) and not output.exists() and not output.is_symlink(),
               "Use a new output folder and keep private keys outside the checkout")
    body = withdrawal(previous, public)
    packet = sign(body, approval, key, public, previous=current(previous))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp) / "paired"
        (dest / "versions").mkdir(parents=True)
        for path in (previous / "versions").iterdir():
            data = protocol.verified(path.read_bytes(), public)
            gate.check(path.name == data["version"]+".json" and not data["withdrawn"]
                       and not path.is_symlink(), "Untrusted bootstrap record")
            shutil.copyfile(path, dest / "versions" / path.name)
        write_notice(dest, packet, json.loads(body))
        dest.rename(output)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("review", "sign", "verify", "review-withdrawal", "withdraw"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--public", type=Path, required=True)
    parser.add_argument("--serial", type=int)
    parser.add_argument("--issued", type=int)
    parser.add_argument("--feed", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--approval")
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    if args.action in ("review", "review-withdrawal"):
        body = (withdrawal(args.folder / "paired", args.public) if args.action == "review-withdrawal"
                else reviewed(args.folder, args.public, args.serial, args.issued))
        print(body.decode())
        print("SHA-256", hashlib.sha256(body).hexdigest())
        return
    gate.check(args.feed, "Supply the stable snapshot directory")
    directory = args.feed / "paired"
    if args.action == "withdraw":
        gate.check(args.key and args.approval, "Supply local key and withdrawal approval")
        withdraw(args.folder / "paired", args.public, args.key, directory, args.approval)
        return
    if args.action == "sign":
        gate.check(args.key and args.approval, "Supply local key and paired approval")
        prepare(args.folder, args.public, args.key, directory, args.serial, args.issued,
                args.approval, args.previous / "paired" if args.previous else None)
    print("Verified offline pair", verify(args.folder, args.public, directory)["version"])


if __name__ == "__main__":
    main()
