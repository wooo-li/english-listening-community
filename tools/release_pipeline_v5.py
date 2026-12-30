"""Prepare a private release set, then check it before and after manual staging."""
import argparse
import base64
import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

if __package__:
    from . import release_gate_v5 as gate, sign_native_feed as signer
    from .release_v5 import IMAGE, ROOT, VERSION, anchor, revision, stage
else:
    import release_gate_v5 as gate
    import sign_native_feed as signer
    from release_v5 import IMAGE, ROOT, VERSION, anchor, revision, stage

REPOSITORY = gate.REPO.removeprefix("https://github.com/")
TAG = "v" + VERSION
NOTES = ROOT / f"docs/release-notes/{VERSION}.md"
RUNNERS = ("macos-15", "windows-2022", "ubuntu-24.04", "ubuntu-24.04-arm")
check = gate.check


def reference(run):
    check(re.fullmatch(gate.RUN_ID, run), "Expected run-attempt")
    return dict(commit=revision("HEAD"), tree=revision("HEAD^{tree}"), version=VERSION, run=run)


def notes():
    text = NOTES.read_text(encoding="utf-8")
    check("Internal release rehearsal" not in text and "内部发布演练" not in text,
          "Replace rehearsal notes before production")
    return text


def operator_login():
    return json.loads(subprocess.check_output(["gh", "api", "user"]))["login"]


def require_admin(login):
    check(isinstance(login, str) and re.fullmatch(r"[A-Za-z0-9-]+", login)
          and api(f"collaborators/{login}/permission")["permission"] == "admin",
          "Local release requires a repository administrator")


def authorize_local(env):
    check(env["GITHUB_REPOSITORY"] == REPOSITORY and env["GITHUB_REF"] == "refs/heads/main"
          and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
          and env["GITHUB_SHA"] == revision("HEAD") == api("commits/main")["sha"],
          "Local release must use the current main commit")
    for login in {env["GITHUB_ACTOR"], env["GITHUB_TRIGGERING_ACTOR"]}:
        require_admin(login)


def check_local_run(build, run):
    # The protected manual preview is the batch ID. Never infer an override
    # from a failed or unavailable hosted build.
    check(build["run"].startswith("local-") and build["run"].split("-")[1] == str(run)
          and build["commit"] == api("commits/main")["sha"], "Wrong local build run or main moved")
    check_run(build, "native-preview", run)


def package_local(build, commit, public, trust, recipient, destination):
    # Never start the compiler on the strength of a caller-supplied run ID.
    require_admin(operator_login())
    check_local_run(build, build["run"].split("-")[1])
    _package_native(build, commit, public, trust, recipient, destination)


def _package_native(build, commit, public, trust, recipient, destination):
    from check_release_v5 import exercise
    target = sys.platform + "-" + platform.machine()
    check(build["run"].startswith("local-") and target in gate.PLATFORMS
          and build["commit"] == commit == revision("HEAD")
          and not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)
          and anchor(public) == trust and re.fullmatch(r"age1[a-z0-9]{58}", recipient),
          "Wrong local source, platform or public key")
    check(not destination.resolve().is_relative_to(ROOT), "Keep packages outside the checkout")
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / (target + ".tar.age")
    check(not output.exists() and not output.is_symlink(), "Local package already exists")
    notes()
    if target == "darwin-arm64":
        for script in ("check_native_cutover.py", "check_candidate_v5.py"):
            subprocess.run([sys.executable, ROOT / "tools" / script], cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        archive = exercise(folder, folder / "report.json", public_key=public, build=build)
        check(json.loads((folder / "report.json").read_bytes())["build"] == build
              and reference(build["run"]) == build, "Build source changed")
        # A failed encryption must not look like a completed package on retry.
        with tempfile.TemporaryDirectory(dir=destination) as stage_dir:
            sealed = Path(stage_dir) / output.name
            subprocess.run(["age", "-r", recipient, "-o", sealed, archive], check=True)
            if output.exists() or output.is_symlink():
                raise FileExistsError(output)
            sealed.rename(output)
    print(target, gate.file_record(output)["sha256"])


def builder(package):
    env = os.environ
    check(env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env["GITHUB_REPOSITORY"] == REPOSITORY
          and env["GITHUB_REF"] == "refs/heads/main" and env["GITHUB_SHA"] == revision("HEAD")
          and env["TARGET"] == VERSION, "Unapproved source or version")
    notes()
    recipient = env["RECIPIENT"]
    check(re.fullmatch("age1[a-z0-9]{58}", recipient), "Expected a single age recipient")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        public = folder / "public.pem"
        public.write_bytes(base64.b64decode(env["UPDATE_PUBLIC"], validate=True))
        trust = anchor(public)
        check(trust == env["UPDATE_TRUST"], "Unapproved signing key")
        if not package:
            with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                print("key=" + env["UPDATE_PUBLIC"], "trust=" + trust, "recipient=" + recipient,
                      sep="\n", file=output)
            return
        from check_release_v5 import exercise
        archive = exercise(folder, folder / "report.json", public_key=public)
        path = Path(subprocess.check_output(["go", "env", "GOPATH"], text=True).strip())
        age = path / "bin" / ("age.exe" if os.name == "nt" else "age")
        subprocess.run([age, "-r", recipient, "-o", ROOT / "distribution.tar.age", archive], check=True)


def blob(folder, descriptor):
    digest = descriptor["digest"]
    check(re.fullmatch("sha256:[0-9a-f]{64}", digest), "Bad OCI digest")
    path = folder / "blobs/sha256" / digest[7:]
    check(not path.is_symlink() and gate.file_record(path) ==
          dict(size=descriptor["size"], sha256=digest[7:]), "Damaged OCI content")
    return path


def contents(root, child, role, build):
    manifest = blob(root, child)
    yield manifest
    data = json.loads(manifest.read_bytes())
    check(data["schemaVersion"] == 2 and data["layers"], "Expected image layers")
    config = blob(root, data["config"])
    yield config
    info = json.loads(config.read_bytes())
    check(all(info[k] == child["platform"][k] for k in ("os", "architecture")), "Wrong platform")
    labels = info["config"]["Labels"]
    for field, expected in (("revision", build["commit"]), ("version", VERSION), ("title", role)):
        check(labels["org.opencontainers.image." + field] == expected, "Unexpected OCI " + field)
    for layer in data["layers"]:
        check(not layer.get("urls"), "External layer")
        yield blob(root, layer)


def write_bundle(folder, report_path, report, binary):
    path = folder / "distribution.tar"
    with tarfile.open(path, "x") as archive:
        archive.add(report_path, "report.json")
        archive.add(binary, "program.bin")
        for name in (*report["files"], *report.get("components", {})):
            archive.add(folder / "desktop" / name, "files/" + name)
        for role, child in report["images"].items():
            items = set(contents(folder / role, child, role, report["build"]))
            for item in sorted(items):
                archive.add(item, role + "/blobs/sha256/" + item.name)
    return path


def unpack(path, dest):
    dest.mkdir()
    with tarfile.open(path, "r:") as archive:
        for item in archive:
            check(item.isreg() and re.fullmatch(r"[A-Za-z0-9._/-]+", item.name)
                  and all(p not in ("", ".", "..") for p in item.name.split("/")), "Invalid bundle entry")
            target = dest / item.name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                shutil.copyfileobj(archive.extractfile(item), output)
    return json.loads((dest / "report.json").read_bytes())


def layout(folder, spec, build, role, inputs=None):
    """Create or verify an OCI layout. Preserve the exact approved index bytes."""
    index = gate.encoded(spec["index"])
    files = {"oci-layout": gate.encoded({"imageLayoutVersion": "1.0.0"}),
             "index.json": gate.encoded(dict(schemaVersion=2, manifests=[dict(
                 mediaType=spec["index"]["mediaType"], digest=spec["digest"], size=len(index),
                 annotations={"org.opencontainers.image.ref.name": "release"})])),
             "blobs/sha256/" + gate.digest(index)[7:]: index}
    check(spec["digest"] == gate.digest(index), "Index mismatch")
    if inputs:
        (folder / "blobs/sha256").mkdir(parents=True)
        for name, data in files.items():
            (folder / name).write_bytes(data)
    for name, data in files.items():
        check((folder / name).read_bytes() == data, "OCI layout mismatch")
    for child in spec["index"]["manifests"]:
        source = inputs[child["platform"]["architecture"]] / role if inputs else folder
        for item in contents(source, child, role, build):
            target = folder / "blobs/sha256" / item.name
            if inputs and not target.exists():
                shutil.copyfile(item, target)


def verified_run(data, build, workflow, jobs):
    check(data["path"] == ".github/workflows/" + workflow + ".yml"
          and data["event"] == "workflow_dispatch" and data["head_branch"] == "main"
          and data["head_sha"] == build["commit"] and data["conclusion"] == "success"
          and data["repository"]["full_name"] == REPOSITORY, "Expected successful approved main workflow")
    if workflow == "release-v5":
        check(f'{data["id"]}-{data["run_attempt"]}' == build["run"], "Wrong production run")
    names = {"release-v5": {"authorize", *("package (" + r + ")" for r in RUNNERS)},
             "ci": {"Source and documentation checks", "python (3.13)", "python (3.14)", "container", "windows", "ui"},
             "native-preview": {"release-rehearsal", "windows-native", "mac-preview",
                                "linux (ubuntu-24.04)", "linux (ubuntu-24.04-arm)"}}
    if workflow == "native-preview" and build["run"].startswith("local-"):
        check(build["run"] == f'local-{data["id"]}-{data["run_attempt"]}', "Wrong local attempt")
        names[workflow] = (names[workflow] - {"mac-preview"}) | {"local-authorization"}
        for login in {data["actor"]["login"], data["triggering_actor"]["login"]}:
            require_admin(login)
    check(names[workflow] <= {job["name"] for job in jobs if job["conclusion"] == "success"},
          "Incomplete " + workflow)


def api(endpoint):
    return json.loads(subprocess.check_output(["gh", "api", "repos/" + REPOSITORY + "/" + endpoint]))


def check_run(build, workflow, run):
    endpoint = "actions/runs/" + str(int(run))
    verified_run(api(endpoint), build, workflow, api(endpoint + "/jobs?per_page=100")["jobs"])


def unseal(dest, key):
    # Both sources use the same fixed filenames expected by the offline key helper.
    source = dest / "distribution.tar"
    subprocess.run(["age", "-d", "-i", key, "-o", source, dest / "distribution.tar.age"], check=True)
    return unpack(source, dest / "input")


def collect_local(build, key, folder, packages):
    check(build["run"].startswith("local-") and packages.is_dir() and not packages.is_symlink(),
          "Expected local batch and encrypted packages")
    check_local_run(build, build["run"].split("-")[1])
    require_admin(operator_login())
    check({p.name for p in packages.iterdir()} == {t + ".tar.age" for t in gate.PLATFORMS},
          "Expected exactly four encrypted local packages")
    reports, roots = {}, {}
    for target in sorted(gate.PLATFORMS):
        path = packages / (target + ".tar.age")
        check(path.is_file() and not path.is_symlink(), "Invalid local package")
        dest = folder / target
        dest.mkdir()
        shutil.copyfile(path, dest / "distribution.tar.age")
        roots[target] = dest / "input"
        report = unseal(dest, key)
        check(report["build"] == build and report["receipt"]["platform"] == target,
              "Local package does not match authorized batch or platform")
        reports[target] = report
    return reports, roots


def collect(build, key, folder):
    run, attempt = build["run"].split("-")
    check_run(build, "release-v5", run)
    reports, roots = {}, {}
    for runner in RUNNERS:
        dest = folder / runner
        subprocess.run(["gh", "run", "download", run, "--repo", REPOSITORY, "--dir", dest,
                        "--name", f"sealed-{attempt}-{runner}"], check=True)
        report = unseal(dest, key)
        platform = report["receipt"]["platform"]
        check(platform not in reports, "Duplicate platform")
        reports[platform], roots[platform] = report, dest / "input"
    return reports, roots


def check_files(folder, records):
    check({p.name for p in folder.iterdir()} == set(records), "Unexpected or missing files")
    for name, expected in records.items():
        path = folder / name
        check(path.is_file() and not path.is_symlink() and gate.file_record(path) == expected,
              "File mismatch: " + name)


def assemble(build, public, trust, key, destination, *, local_packages=None):
    from check_release_v5 import check_kits
    check(anchor(public) == trust and not destination.exists()
          and not destination.resolve().is_relative_to(ROOT), "Check output and public key")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp).resolve()
        check(build["run"].startswith("local-") == (local_packages is not None),
              "Select local packages only for an authorized local run")
        if local_packages is None:
            reports, roots = collect(build, key, folder)
        else:
            reports, roots = collect_local(build, key, folder, local_packages)
        images = gate.validate(reports, build, trust=trust)
        result = folder / "result"
        files, payloads = result / "files", result / "payloads"
        files.mkdir(parents=True)
        payloads.mkdir()
        for platform, report in reports.items():
            source = roots[platform]
            attachments = {**report["files"], **report.get("components", {})}
            check_files(source / "files", attachments)
            for name in attachments:
                shutil.copyfile(source / "files" / name, files / name)
            checksum = report["receipt"]["payload"]
            program = source / "program.bin"
            name = gate.protocol.asset_name(platform)
            check(gate.file_record(program) == report["updates"][name], "Wrong program")
            shutil.copyfile(program, files / name)
            shutil.copyfile(program, payloads / (checksum + ".bin"))
        for role in gate.ROLES:
            layout(result / role, images[role], build, role,
                   {arch: roots[target] for target, arch in gate.LINUX.items()})
        src, kits = folder / "src", folder / "kits"
        stage(src, public)
        if (src / "tools/worker.pyz").is_file():
            shutil.copyfile(src / "tools/worker.pyz", result / "worker.pyz")
            shutil.copyfile(result / "worker.pyz", files / gate.WORKER_ASSET)
        locks = [images[role]["digest"] for role in gate.ROLES]
        subprocess.run([sys.executable, "tools/release_v5.py", "compose", kits, *locks], cwd=src, check=True)
        records = {p.name: gate.file_record(p) for p in kits.iterdir()}
        check_kits(folder, *locks)
        doc = gate.assemble(reports, build, records, notes(), trust=trust)
        for name in records:
            shutil.copyfile(kits / name, files / name)
        check_files(files, gate.public_files(doc))
        if local_packages is not None:
            from rehearse_v5 import preview_pages
            preview_pages(folder, doc)
        raw = gate.encoded(doc)
        (files / gate.MANIFEST).write_bytes(raw)
        result.rename(destination)
        print("Review manifest SHA-256", gate.digest(raw)[7:])


def preflight(folder, build, public, trust, approval, feed):
    check(anchor(public) == trust, "Signing key changed")
    files = folder / "files"
    raw = (files / gate.MANIFEST).read_bytes()
    check(gate.digest(raw)[7:] == approval and len(raw) <= 65536, "Unapproved inventory")
    doc = json.loads(raw)
    check(raw == gate.encoded(gate.assemble(doc["platforms"], build, doc["kits"], notes(), trust=trust)),
          "Unexpected source, kits, notes or images")
    records = gate.public_files(doc)
    records[gate.MANIFEST] = dict(size=len(raw), sha256=approval)
    check_files(files, records)
    for role in gate.ROLES:
        layout(folder / role, doc["images"][role], build, role)
    if int(VERSION.split(".")[1]) >= 1:
        from tools import paired_release
        paired_release.verify(folder, public, feed / "paired")
    if gate.protocol.version_order(VERSION) > gate.protocol.version_order(gate.protocol.BRIDGE):
        # Only overlay this delta. Never replace the frozen 5.1.3 bridge.
        check({p.name for p in feed.iterdir()} == {"paired"}, "Do not advance legacy offers")
        return doc
    signer.verify_snapshot(feed, public)
    for target, signed in signer.snapshot_records(feed, public).items():
        check(not signed["withdrawn"] and signed["version"] == VERSION
              and signed["sha256"] == doc["platforms"][target]["receipt"]["payload"],
              "Feed differs from installer: " + target)
        directory = feed / "stable" / target
        check({p.name for p in directory.iterdir()} == {signed["sha256"] + ".bin", signer.feed.OFFER},
              "Unexpected update files")
    return doc


def remote_checks(doc, ci, native):
    build = doc["build"]
    check(api("commits/main")["sha"] == build["commit"], "main moved")
    check_run(build, "ci", ci)
    if build["run"].startswith("local-"):
        check_local_run(build, native)
    else:
        check_run(build, "release-v5", build["run"].split("-")[0])
        check_run(build, "native-preview", native)


def verify_staging(doc, folder, release):
    check(release["draft"] is True and release["prerelease"] is False
          and release["tag_name"] == TAG and release["target_commitish"] == doc["build"]["commit"],
          "Wrong draft")
    raw = (folder / "files" / gate.MANIFEST).read_bytes()
    check(gate.digest(release["body"].replace("\r\n", "\n").strip().encode()) == doc["notes"],
          "Draft notes changed")
    gate.verify_assets(release, doc, raw)
    check(api("commits/" + TAG)["sha"] == doc["build"]["commit"], "Wrong tag")
    verify_registry(doc)


def verify_registry(doc):
    for role in gate.ROLES:
        ref = IMAGE + ("updater-" if role == "updater" else "") + VERSION
        # Fetch every manifest and layer anonymously. Do not accept a rewritten index.
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "image"
            subprocess.run(["skopeo", "copy", "--src-no-creds", "--all", "--preserve-digests",
                            "docker://" + ref, "oci:" + str(target) + ":release"], check=True)
            spec = doc["images"][role]
            root, = json.loads((target / "index.json").read_bytes())["manifests"]
            check(root["digest"] == spec["digest"] and blob(target, root).read_bytes() ==
                  gate.encoded(spec["index"]), "Published index changed")
            for child in spec["index"]["manifests"]:
                list(contents(target, child, role, doc["build"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("authorize")
    actions.add_parser("package")
    actions.add_parser("authorize-local")
    local = actions.add_parser("package-local")
    local.add_argument("destination", type=Path)
    local.add_argument("--public", type=Path, required=True)
    for field in ("commit", "run", "trust", "recipient"):
        local.add_argument("--" + field, required=True)
    for name in ("assemble", "verify", "ready", "draft", "final"):
        command = actions.add_parser(name)
        command.add_argument("folder", type=Path)
        command.add_argument("--run", required=True, help="Sealed build ID-attempt")
        command.add_argument("--public", type=Path, required=True)
        command.add_argument("--trust", required=True)
        if name == "assemble":
            command.add_argument("--identity", type=Path, required=True, help="Local age identity")
            command.add_argument("--local-packages", type=Path)
        else:
            command.add_argument("--approval", required=True, help="Approved manifest SHA-256")
            command.add_argument("--feed", type=Path, required=True)
        if name in {"ready", "draft", "final"}:
            command.add_argument("--ci", type=int, required=True)
            command.add_argument("--native", type=int, required=True)
        if name == "draft":
            command.add_argument("--create-private-draft", required=True, choices=[TAG])
        if name == "final":
            command.add_argument("--draft-id", required=True, type=int)
    args = parser.parse_args()
    if args.action == "authorize-local":
        return authorize_local(os.environ)
    if args.action in ("authorize", "package"):
        return builder(args.action == "package")
    check(__debug__ and not subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT).returncode,
          "Use an unmodified checkout and enabled assertions")
    build = reference(args.run)
    if args.action == "package-local":
        return package_local(build, args.commit, args.public.resolve(), args.trust,
                             args.recipient, args.destination)
    folder = args.folder.resolve()
    if args.action == "assemble":
        return assemble(build, args.public, args.trust, args.identity, folder,
                        local_packages=args.local_packages)
    doc = preflight(folder, build, args.public, args.trust, args.approval, args.feed)
    if args.action != "verify":
        if build["run"].startswith("local-"):
            require_admin(operator_login())
        remote_checks(doc, args.ci, args.native)
    if args.action == "draft":
        # Pass the explicit allowlist even if the directory changes after verification.
        names = sorted([*gate.public_files(doc), gate.MANIFEST])
        subprocess.run(["gh", "release", "create", TAG, "--repo", REPOSITORY, "--draft",
                        "--target", build["commit"], "--notes-file", NOTES, "--title", "CuckooCue " + TAG,
                        *(folder / "files" / name for name in names)], check=True)
    if args.action == "final":
        verify_staging(doc, folder, api("releases/" + str(args.draft_id)))
    print(args.action, "checked", TAG, build["commit"], "No automatic publication.")


if __name__ == "__main__":
    main()
