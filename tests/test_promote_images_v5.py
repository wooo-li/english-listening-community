from pathlib import Path
import subprocess
import tarfile
import unittest
from unittest.mock import patch

import test_release_pipeline_v5 as fixtures
from tools import promote_images_v5 as promo, release_gate_v5 as gate, release_pipeline_v5 as pipeline
from tools.release_v5 import ROOT, VERSION


class ImagePromotion(unittest.TestCase):
    def test_only_explicit_protected_job_can_push(self):
        workflow = (ROOT / ".github/workflows/promote-images-v5.yml").read_text()
        for text in ("workflow_dispatch:", "refs/heads/main", "inputs.commit == github.sha",
                     "environment: v5-build", "packages: write", "github.token", "contents: read",
                     "persist-credentials: false", "python3 -m tools.promote_images_v5 publish"):
            self.assertIn(text, workflow)
        for text in ("push:", "pull_request:", "secrets.", "contents: write", "docker build", "release create"):
            self.assertNotIn(text, workflow)
        env = dict(GITHUB_REPOSITORY=pipeline.REPOSITORY, GITHUB_REF="refs/heads/main",
                   GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_SHA="a"*40, COMMIT="a"*40, ASSET_ID="1")
        with patch.object(promo, "revision", return_value="a"*40), patch.object(subprocess, "run") as run:
            for key in env:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    promo.promote({**env, key: "invalid"})
            run.assert_not_called()

    def test_local_signature_and_both_layouts_are_required(self):
        case = fixtures.Pipeline()
        case.setUp()
        self.addCleanup(case.doCleanups)
        f = case.f
        key, public = f.tmp / "key", f.tmp / "public"
        subprocess.run(["openssl", "genrsa", "-out", key, "2048"], capture_output=True, check=True)
        subprocess.run(["openssl", "rsa", "-in", key, "-pubout", "-out", public], capture_output=True, check=True)
        trust = pipeline.anchor(public)
        reports, inputs = case.make_inputs(f.tmp, trust)
        doc = gate.assemble(reports, f.build, f.kits, f.notes, trust=trust)
        for role in gate.ROLES:
            pipeline.layout(f.tmp / role, doc["images"][role], f.build, role,
                            {a: inputs[t] for t, a in gate.LINUX.items()})
        files = f.tmp / "files"
        files.mkdir()
        raw = gate.encoded(doc)
        (files / gate.MANIFEST).write_bytes(raw)
        (f.tmp / "server" / "do-not-export").write_text("unrelated")
        archive = f.tmp / "promotion.tar"
        promo.bundle(f.tmp, doc, key, archive)
        with tarfile.open(archive) as tar:
            self.assertTrue(all(m.isreg() and (m.name in {"approval.sig", "report.json"} or
                                m.name.startswith(("server/", "updater/"))) for m in tar))
            self.assertNotIn("server/do-not-export", tar.getnames())
        sha = gate.file_record(archive)["sha256"]
        approved = gate.digest(raw)[7:]
        dest = f.tmp / "new"
        with patch.object(pipeline, "reference", return_value=f.build), patch.object(pipeline, "notes", return_value=f.notes):
            self.assertEqual(promo.verify_archive(archive, dest, sha, approved, public, trust), doc)
            with self.assertRaises(ValueError):
                promo.verify_archive(archive, dest, "0"*64, approved, public, trust)
            with self.assertRaises(ValueError):
                promo.authorize(raw, "0"*64, public, dest / "approval.sig", trust)
            with self.assertRaises(ValueError):
                promo.authorize(raw, approved, public, dest / "approval.sig", "0"*64)
            changed = gate.encoded(dict(doc, mode="rehearsal"))
            with self.assertRaises(subprocess.CalledProcessError):
                promo.authorize(changed, gate.digest(changed)[7:], public, dest / "approval.sig", trust)
            with patch.object(pipeline, "reference", return_value=dict(f.build, commit="b"*40)):
                with self.assertRaises(ValueError):
                    promo.authorize(raw, approved, public, dest / "approval.sig", trust)
            with tarfile.open(archive) as tar:
                offset = next(m.offset_data for m in tar if m.name == "updater/index.json")
            with archive.open("r+b") as out:
                out.seek(offset)
                out.write(b"!")
            with self.assertRaises(ValueError):
                promo.verify_archive(archive, f.tmp / "corrupt", gate.file_record(archive)["sha256"],
                                     approved, public, trust)

    def test_precheck_both_tags_and_safe_partial_retry(self):
        doc = dict(images={role: dict(digest=gate.digest(role.encode())) for role in gate.ROLES})
        exact = [doc["images"][role]["digest"] for role in gate.ROLES]
        for states, count in (([None, None], 2), (exact, 0), ([exact[0], None], 1), ([None, "other"], -1)):
            with self.subTest(states=states), patch.object(promo, "remote_digest", side_effect=states), \
                    patch.object(subprocess, "run") as run, patch.object(pipeline, "verify_registry") as verify:
                if count == -1:
                    with self.assertRaises(ValueError):
                        promo.publish(Path("images"), doc, "auth")
                    run.assert_not_called()
                    verify.assert_not_called()
                    continue
                promo.publish(Path("images"), doc, "auth")
                self.assertEqual(run.call_count, count)
                verify.assert_called_once_with(doc)
                for call in run.call_args_list:
                    self.assertEqual(call.args[0][:4], ["skopeo", "copy", "--all", "--preserve-digests"])
                if count:
                    self.assertEqual(run.call_args.args[0][-1], "docker://"+promo.IMAGE+"updater-"+VERSION)

    def test_lookup_errors_do_not_authorize_push(self):
        with patch.object(subprocess, "run") as run:
            for error in (b"access denied", b"timeout", b"unauthorized"):
                run.return_value = subprocess.CompletedProcess([], 1, stderr=error)
                with self.assertRaises(ValueError):
                    promo.remote_digest("ref", "auth")
            run.return_value = subprocess.CompletedProcess([], 1, stderr=b"manifest unknown")
            self.assertIsNone(promo.remote_digest("ref", "auth"))
            run.return_value = subprocess.CompletedProcess([], 0, stdout=b"exact bytes")
            self.assertEqual(promo.remote_digest("ref", "auth"), gate.digest(b"exact bytes"))
