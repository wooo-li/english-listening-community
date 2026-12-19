import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import unittest
from unittest.mock import patch

from tools import release_pipeline_v5 as pipeline, release_gate_v5 as gate
from tools.release_v5 import ROOT, VERSION
import test_release_gate_v5 as fixtures


class Pipeline(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.Distribution()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.f = fixture

    def test_dispatch_and_ci_require_the_exact_protected_source(self):
        workflow = (ROOT / ".github/workflows/release-v5.yml").read_text()
        for text in ("workflow_dispatch:", "environment: v5-build", "inputs.commit == github.sha",
                     "refs/heads/main", "path: distribution.tar.age", "persist-credentials: false"):
            self.assertIn(text, workflow)
        for text in ("push:", "pull_request:", ": write", "secrets.", "gh release", "docker push"):
            self.assertNotIn(text, workflow)
        build = self.f.build
        run = dict(id=123, run_attempt=1, repository=dict(full_name=pipeline.REPOSITORY),
                   event="workflow_dispatch", head_branch="main", head_sha=build["commit"],
                   conclusion="success", path=".github/workflows/release-v5.yml")
        jobs = [dict(name=n, conclusion="success") for n in
                ["authorize", *("package (" + r + ")" for r in pipeline.RUNNERS)]]
        verify = pipeline.verified_run
        verify(run, build, "release-v5", jobs)
        for field, value in (("head_branch", "develop/5.0"), ("event", "pull_request"), ("run_attempt", 2),
                             ("head_sha", "0"*40), ("conclusion", "failure"), ("path", "another.yml")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(dict(run, **{field: value}), build, "release-v5", jobs)
        jobs[-1]["conclusion"] = "skipped"
        with self.assertRaises(ValueError):
            verify(run, build, "release-v5", jobs)
        with patch.dict(os.environ, GITHUB_EVENT_NAME="push"), self.assertRaises(ValueError):
            pipeline.builder(True)

    def test_extraction_rejects_links_duplicates_and_traversal(self):
        for i, name in enumerate(("../outside", "/absolute", "a/../../b", "link", "duplicate")):
            tar = self.f.tmp / "example.tar"
            with tarfile.open(tar, "w") as archive:
                entry = tarfile.TarInfo(name)
                if name == "link":
                    entry.type = tarfile.SYMTYPE
                    entry.linkname = "other"
                archive.addfile(entry, io.BytesIO())
                if name == "duplicate":
                    archive.addfile(entry, io.BytesIO())
            with self.assertRaises((ValueError, FileExistsError)):
                pipeline.unpack(tar, self.f.tmp / str(i))

    def test_wrong_draft_stops_before_any_registry_request(self):
        f = self.f
        folder = f.tmp / "files"
        folder.mkdir()
        (folder / gate.MANIFEST).write_bytes(f.raw)
        with patch.object(pipeline, "api") as api:
            for changes in (dict(draft=False), dict(draft=True, prerelease=True), dict(draft=True, assets=[]),
                            dict(draft=True, body="Changed")):
                with self.assertRaises(ValueError):
                    pipeline.verify_staging(f.doc, f.tmp, dict(f.release, target_commitish=f.build["commit"], **changes))
            api.assert_not_called()

    def make_inputs(self, root, trust):
        f = self.f
        inputs = {}
        for platform, report in f.reports.items():
            report["receipt"]["trust"] = trust
            tmp = root / platform
            (tmp / "desktop").mkdir(parents=True)
            for name in report["files"]:
                (tmp / "desktop" / name).write_text(name)
            for role, child in report["images"].items():
                blobs = tmp / role / "blobs/sha256"
                blobs.mkdir(parents=True)

                def add(content):
                    data = gate.encoded(content)
                    checksum = gate.digest(data)
                    (blobs / checksum[7:]).write_bytes(data)
                    return dict(digest=checksum, size=len(data))

                labels = {"org.opencontainers.image." + k: v for k, v in
                          (("title", role), ("version", VERSION), ("revision", f.build["commit"]))}
                config = add(dict(**child["platform"], config=dict(Labels=labels)))
                child.update(add(dict(schemaVersion=2, config=config, layers=[add("layer")])))
            (tmp / "program").write_text(platform)
            (tmp / "report").write_bytes(gate.encoded(report))
            archive = pipeline.write_bundle(tmp, tmp / "report", report, tmp / "program")
            inputs[platform] = tmp / "unsealed"
            self.assertEqual(pipeline.unpack(archive, inputs[platform]), report)
        return f.reports, inputs

    def test_signed_four_platform_set_and_real_file_tampering(self):
        f = self.f
        key, public = f.tmp / "key", f.tmp / "public"
        subprocess.run(["openssl", "genrsa", "-out", key, "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", key, "-pubout", "-out", public], check=True, capture_output=True)
        trust = pipeline.anchor(public)
        reports, inputs = self.make_inputs(f.tmp, trust)
        images = gate.validate(reports, f.build, trust=trust)
        for role in gate.ROLES:
            pipeline.layout(f.tmp / role, images[role], f.build, role,
                            {arch: inputs[t] for t, arch in gate.LINUX.items()})
        doc = gate.assemble(reports, f.build, f.kits, f.notes, trust=trust)
        folder = f.tmp / "files"
        folder.mkdir()
        for name in gate.public_files(doc):
            (folder / name).write_text(name)
        manifest = folder / gate.MANIFEST
        manifest.write_bytes(gate.encoded(doc))
        approval = gate.file_record(manifest)["sha256"]
        feed = f.tmp / "feed"
        for name, report in reports.items():
            shutil.copyfile(inputs[name] / "program.bin", f.tmp / (report["receipt"]["payload"] + ".bin"))
        pipeline.signer.prepare("offer", key, feed, initial=True, approval=approval, manifest=manifest, payloads=f.tmp)
        self.enterContext(patch.object(pipeline, "notes", return_value=f.notes))

        def verify():
            return pipeline.preflight(f.tmp, f.build, public, trust, approval, feed)

        self.assertEqual(verify(), doc)
        child = images["server"]["index"]["manifests"][0]
        layer = json.loads(pipeline.blob(f.tmp / "server", child).read_bytes())["layers"][0]
        for file in (manifest, folder / gate.WEB, pipeline.blob(f.tmp / "server", layer),
                     next(feed.rglob("*.bin")), f.tmp / "updater/index.json"):
            data = file.read_bytes()
            file.write_bytes(data + b"x")
            with self.subTest(file=file), self.assertRaises(ValueError):
                verify()
            file.write_bytes(data)
        other = f.tmp / "withdrawn"
        pipeline.signer.prepare("withdraw", key, other, previous=feed)
        feed = other
        with self.assertRaises(ValueError):
            verify()
