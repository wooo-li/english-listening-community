"""Validate one build across platforms. No registry, feed or release writes."""
import hashlib
import json
import re

if __package__:
    from .release_v5 import PLAN, VERSION, WEB, compose_kit
else:
    from release_v5 import PLAN, VERSION, WEB, compose_kit

from cuckoocue import update_protocol as protocol

LINUX = {"linux-x86_64": "amd64", "linux-aarch64": "arm64"}
PLATFORMS = {*LINUX, "darwin-arm64", "win32-AMD64"}
MANUAL = "CuckooCue-NAS.compose.yaml"
MANIFEST = "CuckooCue-release.json"
REPO = "https://github.com/wooo-li/english-listening-community"
ROLES = ("server", "updater")


def check(value, reason):
    if not value:
        raise ValueError(reason)


def file_record(path):
    with path.open("rb") as stream:
        return dict(size=path.stat().st_size, sha256=hashlib.file_digest(stream, "sha256").hexdigest())


def encoded(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def digest(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def files_for(platform, version):
    names = {PLAN[platform].format(version=version)}
    if platform in LINUX:
        arch = LINUX[platform]
        names.update({f"english-listening-receiver_{version}_{arch}.deb", f"CuckooCue-sources-{arch}.tar.gz"})
    if platform == "win32-AMD64":
        names.add(f"CuckooCue-Speaker-Setup-{version}-Windows-x64.exe")
    return names


def check_files(files, expected):
    check(set(files) == expected, f"Missing or unexpected attachments: {set(files) ^ expected}")
    for name, item in files.items():
        check(type(item.get("size")) is int and item["size"] > 0
              and re.fullmatch("[0-9a-f]{64}", str(item.get("sha256"))), f"Invalid file record: {name}")


WORKER_ASSET = protocol.asset_name("docker-amd64")


def release_updates(version):
    return protocol.version_order(version) >= protocol.version_order(protocol.BRIDGE)


def update_files(platform, program, worker):
    result = {protocol.asset_name(platform): file_record(program)}
    if platform in LINUX:
        result[WORKER_ASSET] = file_record(worker)
    return result


RUN_ID = r"(?:local-)?[1-9][0-9]*-[1-9][0-9]*"


def validate(reports, build, *, trust=None, version=VERSION):
    """A real distribution must match one separately supplied public key fingerprint."""
    check(set(reports) == PLATFORMS, "Expected exactly four platform receipts")
    check(set(build) == {"version", "commit", "tree", "run"} and build["version"] == version
          and re.fullmatch(r"5\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})", version)
          and all(re.fullmatch("[0-9a-f]{40}", build[k]) for k in ("commit", "tree"))
          and re.fullmatch(RUN_ID, build["run"]), "Invalid build identity")
    indices = {}
    seen = set()
    for target, report in reports.items():
        check(report["build"] == build, "Mixed builds")
        check(report["mode"] == ("stable" if trust else "rehearsal"), "Wrong build mode")
        receipt = report["receipt"]
        for k in ("version", "commit", "tree"):
            check(receipt[k] == build[k], "Wrong installer " + k)
        name = PLAN[target].format(version=version)
        check(receipt["platform"] == target and receipt["channel"] == "stable"
              and receipt["installer"] == name, "Wrong installer identity")
        check(re.fullmatch("[a-f0-9]{64}", receipt["trust"]) and re.fullmatch("[a-f0-9]{64}", receipt["payload"])
              and (trust is None or receipt["trust"] == trust), "Wrong payload or update key")
        files = report["files"]
        check_files(files, files_for(target, version))
        check(files[name] == {k: receipt[k] for k in ("size", "sha256")}, "Installer receipt mismatch")
        if release_updates(version):
            name = protocol.asset_name(target)
            updates = report["updates"]
            check_files(updates, {name, WORKER_ASSET} if target in LINUX else {name})
            check(updates[name]["sha256"] == receipt["payload"], "Update differs from installed program")
            check(all(item["size"] <= protocol.MAX_BINARY for item in updates.values()), "Oversized bootstrap input")
            items = protocol.components(version, target, report.get("components", {}))
            check(items == receipt.get("components", {}), "Installer component pins disagree")
        else:
            check("updates" not in report and "components" not in report, "Unexpected legacy updates")
        check(set(report["images"]) == (set(ROLES) if target in LINUX else set()), "Missing or extra image")
    if release_updates(version):
        check(reports["linux-x86_64"]["updates"][WORKER_ASSET] ==
              reports["linux-aarch64"]["updates"][WORKER_ASSET], "Inconsistent portable worker")
    for role in ROLES:
        manifests = []
        for target, arch in LINUX.items():
            child = reports[target]["images"][role]
            check(child["platform"] == {"os": "linux", "architecture": arch}
                  and child["mediaType"] == "application/vnd.oci.image.manifest.v1+json"
                  and type(child["size"]) is int and child["size"] > 0
                  and re.fullmatch("sha256:[a-f0-9]{64}", child["digest"])
                  and child["digest"] not in seen, "Invalid image descriptor")
            seen.add(child["digest"])
            manifests.append(child)
        index = dict(schemaVersion=2, mediaType="application/vnd.oci.image.index.v1+json", manifests=manifests)
        indices[role] = dict(index=index, digest=digest(encoded(index)))
    return indices


def assemble(reports, build, kits, notes, *, trust=None, version=VERSION):
    images = validate(reports, build, trust=trust, version=version)
    check_files(kits, {WEB, MANUAL, compose_kit(version)+".zip"})
    check(f"v{version}" in notes and "## English" in notes and "## 简体中文" in notes
          and re.search(r"[\u4e00-\u9fff]", notes.split("## 简体中文")[-1]), "Missing bilingual notes")
    return dict(schema=1, build=build, mode="stable" if trust else "rehearsal",
                platforms=reports, images=images, kits=kits, notes=digest(notes.strip().encode()))


def public_files(document):
    result = dict(document["kits"])
    for report in document["platforms"].values():
        result.update(report["files"])
        result.update(report.get("updates", {}))
        result.update(report.get("components", {}))
    return result


def verify_release(release, raw, commit, tree, trust, *, version=VERSION):
    """Compare the published bytes and GitHub metadata to the approved source."""
    check(trust and release["tag_name"] == "v" + version and release["draft"] is False
          and release["prerelease"] is False, "Expected the approved stable tag")
    doc = json.loads(raw)
    build = dict(version=version, commit=commit, tree=tree, run=doc["build"]["run"])
    notes = release["body"].replace("\r\n", "\n")
    check(doc == assemble(doc["platforms"], build, doc["kits"], notes, trust=trust, version=version),
          "Manifest mismatch")
    verify_assets(release, doc, raw, version=version)


def verify_assets(release, doc, raw=None, *, version=VERSION):
    expected = public_files(doc)
    if raw is not None:
        expected[MANIFEST] = dict(size=len(raw), sha256=digest(raw)[7:])
    base = f"{REPO}/releases/download/v{version}/"
    for item in release["assets"]:
        name = item["name"]
        check(name in expected and item["state"] == "uploaded" and item["browser_download_url"] == base + name,
              f"Invalid attachment: {name}")
        record = expected.pop(name)
        check(item["size"] == record["size"] and item["digest"] == "sha256:" + record["sha256"],
              f"Digest or size mismatch: {name}")
    check(not expected, f"Missing attachments: {sorted(expected)}")
