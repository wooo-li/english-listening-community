import base64
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import sys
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

    def prepare_pair(self, folder, public, key, feed):
        from tools import paired_release
        previous = folder / "prior-paired"
        (previous / "versions").mkdir(parents=True)
        body = paired_release.reviewed(folder, public, 2, 1000)
        prior = gate.encoded(dict(json.loads(body), version="5.1.2", serial=1))
        signed = paired_release.sign(prior, gate.digest(prior)[7:], key, public)
        (previous / "latest.json").write_bytes(signed)
        (previous / "versions/5.1.2.json").write_bytes(signed)
        paired_release.prepare(folder, public, key, feed / "paired", 2, 1000, gate.digest(body)[7:], previous)

    def signing_options(self, key, trust):
        if VERSION == "5.0.0":
            return dict(initial=True)
        return dict(previous=fixtures.signed_v500_history(self.f.tmp / "previous", key, trust))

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

    def test_mac_rehearses_the_same_age_setup_as_sealed_builds(self):
        base = ROOT / ".github"
        action = (base / "actions/setup-age/action.yml").read_text()
        self.assertRegex(action, r"actions/setup-go@[0-9a-f]{40}\b")
        self.assertLess(action.index("actions/setup-go@"), action.index("go install filippo.io/age/cmd/age@"))
        for file, job, step in (("native-preview", "mac-preview", "tools/build_native_mac.py"),
                                ("native-preview", "release-rehearsal", "go install"),
                                ("release-v5", "package", "tools/release_pipeline_v5.py package")):
            with self.subTest(workflow=file, job=job):
                workflow = (base / f"workflows/{file}.yml").read_text()
                body = workflow.split(f"\n  {job}:\n", 1)[1]
                setup = body.index("      - uses: ./.github/actions/setup-age")
                self.assertLess(body.index("actions/checkout@"), setup)
                self.assertLess(setup, body.index(step))

    def test_local_is_explicit_admin_only_and_pinned_to_attempt(self):
        build = pipeline.reference("local-123-1")
        env = dict(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REPOSITORY=pipeline.REPOSITORY,
                   GITHUB_REF="refs/heads/main", GITHUB_SHA=build["commit"],
                   GITHUB_ACTOR="owner", GITHUB_TRIGGERING_ACTOR="owner")
        run = dict(id=123, run_attempt=1, repository=dict(full_name=pipeline.REPOSITORY),
                   actor=dict(login="owner"), triggering_actor=dict(login="owner"),
                   event="workflow_dispatch", head_branch="main", head_sha=build["commit"],
                   conclusion="success", path=".github/workflows/native-preview.yml")
        jobs = [dict(name=n, conclusion="success") for n in
                ("linux (ubuntu-24.04)", "linux (ubuntu-24.04-arm)", "windows-native",
                 "release-rehearsal", "local-authorization")]

        def api(path):
            if path == "commits/main":
                return {"sha": build["commit"]}
            return {"permission": "admin" if path == "collaborators/owner/permission" else "write"}

        with patch.object(pipeline, "api", side_effect=api):
            pipeline.authorize_local(env)
            for change in (dict(GITHUB_ACTOR="writer"), dict(GITHUB_TRIGGERING_ACTOR="writer"),
                           dict(GITHUB_EVENT_NAME="pull_request"), dict(GITHUB_REF="refs/heads/other")):
                with self.assertRaises(ValueError):
                    pipeline.authorize_local({**env, **change})
            pipeline.verified_run(run, build, "native-preview", jobs)
            for change in (dict(run_attempt=2), dict(id=321), dict(triggering_actor=dict(login="writer"))):
                with self.assertRaises(ValueError):
                    pipeline.verified_run({**run, **change}, build, "native-preview", jobs)
            with self.assertRaises(ValueError):
                pipeline.verified_run(run, build, "native-preview", jobs[:-1])
            with self.assertRaises(ValueError):
                pipeline.verified_run(run, pipeline.reference("123-1"), "native-preview", jobs)
            with patch.object(pipeline, "check_run") as checks:
                pipeline.remote_checks({"build": build}, 456, 123)
                self.assertEqual([c.args[1:] for c in checks.call_args_list],
                                 [("ci", 456), ("native-preview", 123)])
                with self.assertRaises(ValueError):
                    pipeline.remote_checks({"build": build}, 456, 124)
                checks.reset_mock()
                pipeline.remote_checks({"build": pipeline.reference("78-1")}, 456, 123)
                self.assertEqual([c.args[1] for c in checks.call_args_list], ["ci", "release-v5", "native-preview"])
        for run_id in ("local-123", "local-123-0", "local-123-1-extra", "LOCAL-123-1"):
            with self.assertRaises(ValueError):
                pipeline.reference(run_id)

    def test_local_packaging_requires_current_operator_and_approved_run_before_work(self):
        build = pipeline.reference("local-123-1")
        args = (build, build["commit"], "public", "trust", "recipient", self.f.tmp)
        with (patch.object(pipeline, "operator_login", return_value="builder"),
              patch.object(pipeline, "api") as api,
              patch.object(pipeline, "check_local_run") as validate,
              patch.object(pipeline, "_package_native") as package):
            for permission in ("maintain", "write", "triage", "read", "none"):
                api.return_value = {"permission": permission}
                with self.assertRaisesRegex(ValueError, "administrator"):
                    pipeline.package_local(*args)
                api.assert_called_with("collaborators/builder/permission")
            validate.assert_not_called()
            api.return_value = {"permission": "admin"}
            validate.side_effect = ValueError("Wrong local attempt")
            with self.assertRaisesRegex(ValueError, "Wrong local attempt"):
                pipeline.package_local(*args)
            package.assert_not_called()
            validate.side_effect = None
            pipeline.package_local(*args)
            validate.assert_called_with(build, "123")
            package.assert_called_once_with(*args)

    def test_isolated_windows_builder_can_use_framework_without_visual_studio(self):
        with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
            import rehearse_v5
        base = self.f.tmp
        compiler = base / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        compiler.parent.mkdir(parents=True)
        with (patch.dict(os.environ, {"ProgramFiles(x86)": str(base), "WINDIR": str(base),
                                      "CC_RECEIVER_CACHE": str(base)}),
              patch.object(subprocess, "run") as run):
            with self.assertRaisesRegex(ValueError, "compiler"):
                rehearse_v5.speaker(base, base, "win32-AMD64")
            compiler.touch()
            rehearse_v5.speaker(base, base, "win32-AMD64")
            self.assertEqual(run.call_args.args[0][2:], ["windows-x86_64", "--compiler", compiler,
                                                         "--cache", base, "--output", base])

    def test_local_packages_cannot_silently_fall_back_or_mix_batches(self):
        packages = self.f.tmp / "packages"
        packages.mkdir()
        for t in gate.PLATFORMS:
            (packages / (t + ".tar.age")).touch()
        build = pipeline.reference("local-123-1")
        with (patch.object(pipeline, "check_local_run"), patch.object(pipeline, "require_admin"),
              patch.object(subprocess, "check_output", return_value=b'{"login":"owner"}'),
              patch.object(subprocess, "run") as run, patch.object(pipeline, "unpack") as unpack):
            for report in (dict(build=pipeline.reference("123-1")),
                           dict(build=build, receipt={"platform": "unexpected"})):
                unpack.return_value = report
                with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "authorized batch"):
                    pipeline.collect_local(build, "identity", Path(tmp), packages)
                cmd = run.call_args.args[0]
                self.assertEqual(cmd[-2].name, "distribution.tar")
                self.assertEqual(cmd[-1], cmd[-2].with_name("distribution.tar.age"))
            next(packages.iterdir()).unlink()
            with self.assertRaisesRegex(ValueError, "exactly four"):
                pipeline.collect_local(build, "identity", self.f.tmp, packages)
            self.assertTrue(all(call.args[0][0] == "age" for call in run.call_args_list))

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
            report["build"] = dict(f.build)
            report["receipt"].update(commit=f.build["commit"], tree=f.build["tree"])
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
        bridge = VERSION == gate.protocol.BRIDGE
        if bridge:
            pipeline.signer.prepare("offer", key, feed, approval=approval, manifest=manifest, payloads=f.tmp,
                                    **self.signing_options(key, trust))
        from tools.build_paired_worker import build
        (f.tmp / "worker.pyz").write_bytes(build(ROOT, VERSION))
        for target in reports:
            shutil.copyfile(inputs[target] / "program.bin", folder / gate.protocol.asset_name(target))
        shutil.copyfile(f.tmp / "worker.pyz", folder / gate.WORKER_ASSET)
        (f.tmp / "payloads").mkdir()
        for program in f.tmp.glob("*.bin"):
            shutil.copyfile(program, f.tmp / "payloads" / program.name)
        self.prepare_pair(f.tmp, public, key, feed)
        self.enterContext(patch.object(pipeline, "notes", return_value=f.notes))

        def verify():
            return pipeline.preflight(f.tmp, f.build, public, trust, approval, feed)

        self.assertEqual(verify(), doc)
        with patch.object(pipeline.signer.time, "time", return_value=2100000000):
            self.assertEqual(verify(), doc)
        bridge_files = []
        if bridge:
            enrollment = feed / "paired/versions/5.1.2.json"
            enrollment.rename(f.tmp / "held")
            with self.assertRaisesRegex(ValueError, "Missing 5.1.2"):
                verify()
            (f.tmp / "held").rename(enrollment)
            bridge_files = [feed / "paired/latest.json", next((feed / "stable").rglob("*.bin")),
                            next((feed / "paired/files").iterdir())]
        else:
            self.assertFalse(list(feed.rglob("*.bin")))
        child = images["server"]["index"]["manifests"][0]
        layer = json.loads(pipeline.blob(f.tmp / "server", child).read_bytes())["layers"][0]
        for file in (manifest, folder / gate.WEB, folder / gate.WORKER_ASSET,
                     folder / gate.protocol.asset_name("darwin-arm64"), feed / "paired/release.json",
                     *bridge_files, pipeline.blob(f.tmp / "server", layer),
                     f.tmp / "updater/index.json", f.tmp / "worker.pyz",
                     feed / "paired/versions" / (VERSION + ".json")):
            data = file.read_bytes()
            file.write_bytes(data + b"x")
            with self.subTest(file=file), self.assertRaises(ValueError):
                verify()
            file.write_bytes(data)
        from tools import paired_release
        from cuckoocue import update_protocol as protocol
        raw = paired_release.withdrawal(feed / "paired", public)
        stopped = f.tmp / "stopped"
        paired_release.withdraw(feed / "paired", public, key, stopped, gate.digest(raw)[7:])
        self.assertTrue(protocol.verified((stopped / "release.json").read_bytes(), public)["withdrawn"])
        if bridge:
            self.assertEqual((stopped / "latest.json").read_bytes(), (stopped / "release.json").read_bytes())
        self.assertFalse((stopped / "files").exists())
        self.assertEqual((stopped / "versions" / (VERSION+".json")).read_bytes(),
                         (feed / "paired/release.json").read_bytes())
        if not bridge:
            (feed / "stable").mkdir()
            with self.assertRaisesRegex(ValueError, "Do not advance legacy"):
                verify()
            return
        other = f.tmp / "withdrawn"
        pipeline.signer.prepare("withdraw", key, other, previous=feed)
        shutil.copytree(feed / "paired", other / "paired")
        feed = other
        with self.assertRaises(ValueError):
            verify()

    @unittest.skipUnless(os.environ.get("CUCKOOCUE_TEST_HANDOFF") == "1", "needs age and Compose")
    def test_operator_handoff(self):
        """Real archive, encryption, Compose, signing and CLI. No GitHub or registry writes."""
        self.handoff("123-1")

    @unittest.skipUnless(os.environ.get("CUCKOOCUE_TEST_HANDOFF") == "1", "needs age and Compose")
    def test_local_operator_handoff(self):
        self.handoff("local-123-1")

    def handoff(self, run):
        f = self.f
        f.build = pipeline.reference(run)
        key, public, identity = (f.tmp / name for name in ("key", "public.pem", "identity"))
        subprocess.run(["openssl", "genrsa", "-out", key, "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", key, "-pubout", "-out", public], check=True, capture_output=True)
        subprocess.run(["age-keygen", "-o", identity], check=True, capture_output=True)
        recipient = subprocess.check_output(["age-keygen", "-y", identity], text=True).strip()
        trust = pipeline.anchor(public)
        out = f.tmp / "vars"
        env = dict(UPDATE_PUBLIC=base64.b64encode(public.read_bytes()).decode(), UPDATE_TRUST=trust,
                   TARGET=VERSION, RECIPIENT=recipient, GITHUB_REF="refs/heads/main",
                   GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REPOSITORY=pipeline.REPOSITORY,
                   GITHUB_SHA=f.build["commit"], GITHUB_OUTPUT=str(out))
        with patch.dict(os.environ, env):
            pipeline.builder(False)
            self.assertIn("trust=" + trust, out.read_text())
            with patch.dict(os.environ, UPDATE_TRUST="a"*64), self.assertRaises(ValueError):
                pipeline.builder(False)
        reports, inputs = self.make_inputs(f.tmp, trust)
        sealed = {}
        for runner, root in zip(pipeline.RUNNERS, inputs.values(), strict=True):
            encrypted = root.parent / "fixture.age"
            subprocess.run(["age", "-r", recipient, "-o", encrypted, root.parent / "distribution.tar"], check=True)
            sealed["sealed-1-" + runner] = encrypted
        original = subprocess.run

        def local(command, **kwargs):
            if command[0] == "gh":
                self.assertEqual(command[1:4], ["run", "download", "123"])
                dest = Path(command[command.index("--dir") + 1])
                dest.mkdir()
                shutil.copyfile(sealed[command[-1]], dest / "distribution.tar.age")
                return subprocess.CompletedProcess(command, 0)
            return original(command, **kwargs)

        directory = f.tmp / "review"
        self.enterContext(patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]))
        with patch.object(pipeline, "check_run"), patch.object(subprocess, "run", side_effect=local):
            if run.startswith("local-"):
                packages = f.tmp / "packages"
                packages.mkdir()
                for target, path in zip(inputs, sealed.values(), strict=True):
                    shutil.copyfile(path, packages / (target + ".tar.age"))
                with (patch.object(pipeline, "api", return_value={"sha": f.build["commit"]}),
                      patch.object(pipeline, "require_admin"),
                      patch.object(pipeline, "operator_login", return_value="owner")):
                    pipeline.assemble(f.build, public, trust, identity, directory, local_packages=packages)
            else:
                pipeline.assemble(f.build, public, trust, identity, directory)
        manifest = directory / "files" / gate.MANIFEST
        approval = gate.file_record(manifest)["sha256"]
        snapshot = f.tmp / "feed"
        if VERSION == gate.protocol.BRIDGE:
            pipeline.signer.prepare("offer", key, snapshot, approval=approval, manifest=manifest,
                                    payloads=directory / "payloads", **self.signing_options(key, trust))
        self.prepare_pair(directory, public, key, snapshot)
        with patch.object(sys, "argv", ["operator", "verify", str(directory), "--public", str(public),
                                        "--approval", approval, "--trust", trust, "--run", run,
                                        "--feed", str(snapshot)]):
            pipeline.main()
        self.assertEqual(len(list((directory / "files").iterdir())), 18)
        self.assertEqual(len(list((directory / "payloads").iterdir())), 4)
        from tools import promote_images_v5
        archive = f.tmp / "approved.tar"
        with patch.object(sys, "argv", ["operator", "export", "--folder", str(directory), "--key", str(key),
                                       "--public", str(public), "--approval", approval, "--trust", trust,
                                       "--run", run, "--feed", str(snapshot), "--output", str(archive)]):
            promote_images_v5.main()
        with tarfile.open(archive) as tar:
            self.assertTrue(all(p.startswith(("server/", "updater/")) or p in {"report.json", "approval.sig"}
                                for p in tar.getnames()))
