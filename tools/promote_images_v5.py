"""Transfer approved OCI bytes from the offline review set to a protected Actions job."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from tools import release_gate_v5 as gate, release_pipeline_v5 as pipeline
from tools.release_v5 import IMAGE, ROOT, VERSION, anchor, revision

check = gate.check
REPO = pipeline.REPOSITORY
CONTEXT = b"CuckooCue GHCR promotion v1\n"


def authorize(raw, approval, public, signature, trust):
    check(len(raw) <= 65536 and gate.digest(raw)[7:] == approval, "Unapproved manifest")
    check(anchor(public) == trust, "Unexpected update public key")
    subprocess.run(["openssl", "dgst", "-sha256", "-verify", public, "-signature", signature],
                   input=CONTEXT + raw, check=True, capture_output=True)
    doc = json.loads(raw)
    build = pipeline.reference(doc["build"]["run"])
    check(raw == gate.encoded(gate.assemble(doc["platforms"], build, doc["kits"],
                                          pipeline.notes(), trust=trust)), "Unexpected release inventory")
    return doc


def bundle(folder, doc, key, output):
    """Only the signed inventory and reachable image blobs may leave the workstation."""
    raw = (folder / "files" / gate.MANIFEST).read_bytes()
    check(raw == gate.encoded(doc), "Manifest changed during export")
    with tempfile.TemporaryDirectory() as tmp:
        signature = Path(tmp) / "approval.sig"
        subprocess.run(["openssl", "dgst", "-sha256", "-sign", key, "-out", signature],
                       input=CONTEXT + raw, check=True)
        with tarfile.open(output, "x", dereference=True) as tar:
            tar.add(signature, "approval.sig")
            tar.add(folder / "files" / gate.MANIFEST, "report.json")
            for role in gate.ROLES:
                root = folder / role
                spec = doc["images"][role]
                pipeline.layout(root, spec, doc["build"], role)
                paths = {root / "oci-layout", root / "index.json", root / "blobs/sha256" / spec["digest"][7:]}
                for child in spec["index"]["manifests"]:
                    paths.update(pipeline.contents(root, child, role, doc["build"]))
                for path in sorted(paths):
                    check(path.is_file() and not path.is_symlink(), "Unexpected image input")
                    tar.add(path, path.relative_to(folder).as_posix(), recursive=False)


def verify_archive(archive, dest, checksum, approval, public, trust):
    check(archive.stat().st_size < 2**31 and gate.file_record(archive)["sha256"] == checksum,
          "Wrong image archive")
    pipeline.unpack(archive, dest)
    doc = authorize((dest / "report.json").read_bytes(), approval, public, dest / "approval.sig", trust)
    for role in gate.ROLES:
        pipeline.layout(dest / role, doc["images"][role], doc["build"], role)
    return doc


def remote_digest(ref, auth):
    result = subprocess.run(["skopeo", "inspect", "--raw", "--authfile", auth, ref], capture_output=True)
    if result.returncode:
        check(b"manifest unknown" in result.stderr.lower(), "Cannot inspect " + ref)
        return None
    return gate.digest(result.stdout)


def publish(folder, doc, auth):
    refs = {}
    # Check BOTH tags before writing either. A partial retry only fills missing tags.
    for role in gate.ROLES:
        ref = "docker://" + IMAGE + ("updater-" if role == "updater" else "") + VERSION
        wanted = doc["images"][role]["digest"]
        found = remote_digest(ref, auth)
        check(found in (None, wanted), "Refusing to replace " + ref)
        if found is None:
            refs[role] = ref
    for role, ref in refs.items():
        subprocess.run(["skopeo", "copy", "--all", "--preserve-digests", "--authfile", auth,
                        "oci:" + str(folder / role) + ":release", ref], check=True)
    pipeline.verify_registry(doc)


def promote(env):
    check(env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_REF"] == "refs/heads/main"
          and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
          and env["GITHUB_SHA"] == env["COMMIT"] == revision("HEAD"), "Unapproved workflow context")
    check(re.fullmatch("[1-9][0-9]*", env["ASSET_ID"]), "Invalid asset ID")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        public = work / "public.pem"
        public.write_bytes(base64.b64decode(env["UPDATE_PUBLIC"], validate=True))
        archive = work / "promotion.tar"
        with archive.open("xb") as out:
            subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream",
                            f"repos/{REPO}/releases/assets/{env['ASSET_ID']}"], stdout=out, check=True)
        folder = work / "verified"
        doc = verify_archive(archive, folder, env["ARCHIVE_SHA"], env["APPROVAL"], public, env["UPDATE_TRUST"])
        if doc["build"]["run"].startswith("local-"):
            pipeline.authorize_local(env)
        pipeline.remote_checks(doc, int(env["CI_RUN"]), int(env["NATIVE_RUN"]))
        check(pipeline.api("commits/" + pipeline.TAG)["sha"] == env["COMMIT"], "Tag mismatch")
        auth = work / "auth.json"
        subprocess.run(["skopeo", "login", "--authfile", auth, "-u", env["GITHUB_ACTOR"],
                        "--password-stdin", "ghcr.io"], input=env["GH_TOKEN"].encode(), check=True)
        publish(folder, doc, auth)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("publish")
    export = sub.add_parser("export")
    for name in ("folder", "public", "feed", "key", "output"):
        export.add_argument("--" + name, type=Path, required=True)
    for name in ("approval", "trust", "run"):
        export.add_argument("--" + name, required=True)
    args = parser.parse_args()
    if args.command == "publish":
        return promote(os.environ)
    check(__debug__ and not subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT).returncode,
          "Use a clean release checkout")
    check(not any(p.resolve().is_relative_to(ROOT) for p in (args.output, args.key)),
          "Keep the archive and private key outside the checkout")
    doc = pipeline.preflight(args.folder, pipeline.reference(args.run), args.public, args.trust,
                             args.approval, args.feed)
    bundle(args.folder, doc, args.key, args.output)
    checksum = gate.file_record(args.output)["sha256"]
    with tempfile.TemporaryDirectory() as tmp:
        verify_archive(args.output, Path(tmp) / "verified", checksum, args.approval, args.public, args.trust)
    print("Verified transfer SHA-256", checksum)


if __name__ == "__main__":
    main()
