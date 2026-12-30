"""Exercise package-local on an isolated builder with disposable keys and no uploads."""
import platform
from pathlib import Path
import subprocess
import sys
import tempfile

from release_pipeline_v5 import ROOT, _package_native, anchor, gate, reference, unpack


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def main():
    target = sys.platform + "-" + platform.machine()
    build = reference("local-1-1")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        key, public = root / "fixture.key", root / "fixture.pem"
        age_key = root / "fixture.agekey"
        run("openssl", "genrsa", "-out", key, "2048")
        run("openssl", "rsa", "-in", key, "-pubout", "-out", public)
        run("age-keygen", "-o", age_key)
        recipient = subprocess.check_output(["age-keygen", "-y", age_key], text=True).strip()
        trust = anchor(public)
        packages = root / "packages"
        # CI has no admin credentials. Exercise only the worker with a fixed
        # fixture ID, locally generated disposable keys and temporary output.
        _package_native(build, build["commit"], public, trust, recipient, packages)
        encrypted, = packages.iterdir()
        gate.check(encrypted.name == target + ".tar.age", "Unexpected encrypted package")
        archive, payload = root / "bundle.tar", root / "unsealed"
        run("age", "-d", "-i", age_key, "-o", archive, encrypted)
        report = unpack(archive, payload)
        receipt = report["receipt"]
        gate.check(report["build"] == build and receipt["platform"] == target
                   and receipt["trust"] == trust and receipt["version"] == build["version"],
                   "Wrong local build or key")
        gate.check_files(report["files"], gate.files_for(target, build["version"]))
        gate.check(report["files"][receipt["installer"]]["sha256"] == receipt["sha256"],
                   "Wrong installer digest")
        for name, expected in {**report["files"], **report.get("components", {})}.items():
            gate.check(gate.file_record(payload / "files" / name) == expected, "Changed " + name)
        program = gate.file_record(payload / "program.bin")
        gate.check(program == report["updates"][gate.protocol.asset_name(target)]
                   and program["sha256"] == receipt["payload"], "Wrong update file")
        print("Verified encrypted local package", target, build["commit"])


if __name__ == "__main__":
    main()
