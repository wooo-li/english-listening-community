"""Record measurements on disposable runners and assemble an offline release rehearsal."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from release_gate_v5 import (LINUX, ROLES, assemble, check, digest, encoded,
                             file_record, files_for, public_files, update_files, validate)
from release_v5 import ROOT, VERSION, revision, stage


def identity():
    return dict(commit=revision("HEAD"), tree=revision("HEAD^{tree}"), version=VERSION,
                run=os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"])


def output(*command):
    return subprocess.check_output(command, text=True, timeout=180).strip()


def image_descriptor(folder, image, arch, role, build):
    # Export from the tested local image without logging in or pushing anything.
    layout = folder / role
    output("skopeo", "copy", "--format", "oci", "docker-daemon:" + image, "oci:" + str(layout) + ":test")
    child, = json.loads((layout / "index.json").read_bytes())["manifests"]

    def blob(descriptor):
        raw = (layout / "blobs/sha256" / descriptor["digest"].split(":")[1]).read_bytes()
        check(digest(raw) == descriptor["digest"] and len(raw) == descriptor["size"], "OCI blob mismatch")
        return json.loads(raw)

    manifest = blob(child)
    config = blob(manifest["config"])
    original = json.loads(output("docker", "image", "inspect", image))[0]
    check(config["architecture"] == arch and config["os"] == "linux"
          and config["rootfs"]["diff_ids"] == original["RootFS"]["Layers"], "Unexpected image or architecture")
    labels = config["config"]["Labels"]
    for key, value in (("revision", build["commit"]), ("version", VERSION), ("title", role)):
        check(labels["org.opencontainers.image." + key] == value, "Image label mismatch: " + key)
    return dict(mediaType=child["mediaType"], size=child["size"], digest=child["digest"],
                platform=dict(os="linux", architecture=arch))


def sources(src, dest, image, arch, commit):
    path = dest / f"CuckooCue-sources-{arch}.tar.gz"
    with path.open("wb") as archive, (src / "tools/image_source_inventory.py").open("rb") as script:
        subprocess.run(["docker", "run", "--rm", "-i", image, "python", "-", arch, commit,
                        "wooo-li/english-listening-community"], stdin=script, stdout=archive,
                       check=True, timeout=420)
    with tarfile.open(path) as archive:
        index = json.load(archive.extractfile("sources/source-index.json"))
        check(index["revision"] == commit and index["architecture"] == arch
              and index["python_packages"] and index["debian_packages"]
              and any(n.startswith("debian-notices/") for n in archive.getnames()), "Missing image sources")


def speaker(src, dest, platform):
    args = [sys.executable, "tools/build_receiver_installer.py"]
    if platform in LINUX:
        args.append("linux-arm64" if LINUX[platform] == "arm64" else "linux-x86_64")
    elif platform == "win32-AMD64":
        base = Path(os.environ["ProgramFiles(x86)"])
        vs = base / "Microsoft Visual Studio/Installer/vswhere.exe"
        refs = base / "Reference Assemblies/Microsoft/Framework/.NETFramework/v4.8"
        args.append("windows-x86_64")
        if vs.is_file() and refs.is_dir():
            compiler = output(vs, "-latest", "-products", "*", "-requires", "Microsoft.Component.MSBuild",
                              "-find", r"MSBuild\Current\Bin\Roslyn\csc.exe").splitlines()[0]
            args.extend(["--compiler", compiler, "--framework-refs", refs])
        else:
            # Same .NET Framework compiler as the native Windows service launcher.
            compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
            check(compiler.is_file(), "No compatible Windows C# compiler")
            args.extend(["--compiler", compiler])
    else:
        return
    if os.environ.get("CC_RECEIVER_CACHE"):
        cache = Path(os.environ["CC_RECEIVER_CACHE"])
        check(cache.is_absolute() and cache.is_dir(), "Invalid speaker asset cache")
        args.extend(["--cache", cache])
    subprocess.run([*args, "--output", dest], cwd=src, check=True, timeout=300)


def measure(folder, binary, platform, report_path, *, trust=None, build=None):
    src, dest = folder / "src", folder / "desktop"
    receipt = json.loads((dest / "receipt.json").read_bytes())
    check(file_record(binary)["sha256"] == receipt["payload"], "Native payload mismatch")
    build = build or identity()
    images = {}
    speaker(src, dest, platform)
    if platform in LINUX:
        arch = LINUX[platform]
        for deb in dest.glob("*.deb"):
            expected = "cuckoocue-server" if deb.name.startswith("cuckoocue-server_") else "english-listening-receiver"
            for field, value in (("Package", expected), ("Architecture", arch), ("Version", VERSION)):
                check(output("dpkg-deb", "-f", deb, field) == value, "Wrong Debian " + field)
        server = "cuckoocue-v5:rehearsal"
        updater = "cuckoocue-v5:updater-rehearsal"
        output("docker", "run", "--rm", "--network", "none", "--entrypoint", "docker", updater, "compose", "version")
        for role, image in (("server", server), ("updater", updater)):
            images[role] = image_descriptor(folder, image, arch, role, build)
        sources(src, dest, server, arch, build["commit"])
    files = {n: file_record(dest / n) for n in files_for(platform, VERSION)}
    if trust:
        check(receipt["trust"] == trust, "Unexpected builder key")
    report = dict(mode="stable" if trust else "rehearsal", build=build, receipt=receipt, files=files, images=images,
                  updates=update_files(platform, binary, src / "tools/worker.pyz"))
    if receipt.get("components"):
        report["components"] = {name: file_record(dest / name) for name in receipt["components"]}
        check(report["components"] == receipt["components"], "Component differs from program pin")
    report_path.write_bytes(encoded(report))
    # Only these files may leave the runner. Rehearsals discard the archive.
    from release_pipeline_v5 import write_bundle, layout
    if platform in LINUX:
        # Exercise the release transport with real layers, entirely on the runner.
        child = images["updater"]
        index = dict(schemaVersion=2, mediaType="application/vnd.oci.image.index.v1+json", manifests=[child])
        spec = dict(index=index, digest=digest(encoded(index)))
        layout(folder / "local", spec, build, "updater", {arch: folder})
        output("skopeo", "copy", "--all", "--preserve-digests", "oci:" + str(folder / "local") + ":release",
               "oci:" + str(folder / "roundtrip") + ":release")
        copied, = json.loads((folder / "roundtrip/index.json").read_bytes())["manifests"]
        check(copied["digest"] == spec["digest"], "OCI transport changed the index")
    return write_bundle(folder, report_path, report, binary)


def preview_pages(folder, doc):
    from tools.build_pages import build as pages
    from tools.release_gate_v5 import REPO
    assets = [dict(name=name, state="uploaded", size=record["size"], digest="sha256:"+record["sha256"],
                   browser_download_url=f"{REPO}/releases/download/v{VERSION}/{name}")
              for name, record in public_files(doc).items()]
    release = dict(tag_name="v"+VERSION, prerelease=False, draft=False, assets=assets)
    pages(folder / "site", release, rehearsal=dict(doc, mode="rehearsal"))
    return len(assets)


def combine(path, destination):
    from check_release_v5 import check_kits
    build = identity()
    reports = {}
    for evidence in path.rglob("receipt.json"):
        report = json.loads(evidence.read_bytes())
        platform = report["receipt"]["platform"]
        check(platform not in reports, "Duplicate platform receipt")
        reports[platform] = report
    images = validate(reports, build)
    notes = (ROOT / f"docs/release-notes/{VERSION}.md").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        public, src, kits = folder / "public.pem", folder / "src", folder / "kits"
        subprocess.run(["openssl", "genrsa", "-out", folder / "key", "2048"], check=True)
        subprocess.run(["openssl", "rsa", "-in", folder / "key", "-pubout", "-out", public], check=True)
        stage(src, public)
        locks = [images[r]["digest"] for r in ROLES]
        subprocess.run([sys.executable, "tools/release_v5.py", "compose", kits, *locks], cwd=src, check=True)
        records = {p.name: file_record(p) for p in kits.iterdir()}
        check_kits(folder, *locks)
        doc = assemble(reports, build, records, notes)
        total = preview_pages(folder, doc)
    destination.write_bytes(encoded(doc))
    print("Verified", total, "files for", VERSION, "from", build["commit"], "with offline OCI digests", *locks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    combine(args.reports, args.output)
