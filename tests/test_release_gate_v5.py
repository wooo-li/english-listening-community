from copy import deepcopy
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from cuckoocue.channels import select
from tools import build_pages, compose_update_worker as worker, release_gate_v5 as gate
from tools.release_v5 import PLAN, ROOT, VERSION, WEB


def record(name):
    return dict(size=len(name), sha256=hashlib.sha256(name.encode()).hexdigest())


def signed_v500_history(directory, key, trust):
    """Original time-limited wire format, signed only with a disposable test key."""
    for target in gate.PLATFORMS:
        folder = directory / "stable" / target
        folder.mkdir(parents=True)
        payload = target.encode()
        checksum = hashlib.sha256(payload).hexdigest()
        (folder / (checksum + ".bin")).write_bytes(payload)
        system, machine = target.split("-", 1)
        body = gate.encoded(dict(version="5.0.0", channel="stable", deployment="native",
                                 identity=f"cuckoocue-stable/{system}/{machine}/1/5.0.0/{trust}",
                                 min_launcher=1, serial=1, issued=1000, expires=1000+7*86400,
                                 sha256=checksum, bytes=len(payload), withdrawn=False))
        signature = subprocess.check_output(["openssl", "dgst", "-sha256", "-sign", key], input=body)
        (folder / "offer.json").write_bytes(gate.encoded(dict(
            manifest=base64.b64encode(body).decode(), signature=base64.b64encode(signature).decode())))
    return directory


class Distribution(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.prepare(VERSION)

    def prepare(self, version):
        self.build = dict(version=version, run="123-1", commit="a"*40, tree="b"*40)
        self.trust = "c"*64
        self.reports = {}
        for target in gate.PLATFORMS:
            name = PLAN[target].format(version=version)
            receipt = dict(commit=self.build["commit"], tree=self.build["tree"], version=version,
                           channel="stable", trust=self.trust, platform=target, installer=name,
                           payload=record(target)["sha256"], **record(name))
            files = {n: record(n) for n in gate.files_for(target, version)}
            images = {}
            if target in gate.LINUX:
                for role in gate.ROLES:
                    images[role] = dict(digest=gate.digest((target+role).encode()), size=19,
                                        mediaType="application/vnd.oci.image.manifest.v1+json",
                                        platform=dict(os="linux", architecture=gate.LINUX[target]))
            self.reports[target] = dict(mode="stable", build=dict(self.build), receipt=receipt,
                                        files=files, images=images)
            if gate.release_updates(version):
                self.reports[target]["updates"] = {gate.protocol.asset_name(target): record(target)}
                if target in gate.LINUX:
                    from tools.build_paired_worker import build
                    worker = build(ROOT, version)
                    self.reports[target]["updates"][gate.WORKER_ASSET] = dict(
                        size=len(worker), sha256=hashlib.sha256(worker).hexdigest())
        self.kits = {n: record(n) for n in [WEB, gate.MANUAL, gate.compose_kit(version)+".zip"]}
        self.notes = (ROOT / f"docs/release-notes/{version}.md").read_text(encoding="utf-8")
        self.doc = gate.assemble(self.reports, self.build, self.kits, self.notes, trust=self.trust, version=version)
        self.raw = gate.encoded(self.doc)
        files = gate.public_files(self.doc)
        files[gate.MANIFEST] = dict(size=len(self.raw), sha256=gate.digest(self.raw)[7:])
        self.release = dict(tag_name="v"+version, draft=False, prerelease=False, body=self.notes,
                            assets=[dict(name=n, size=item["size"], digest="sha256:"+item["sha256"],
                                         state="uploaded", id=i, browser_download_url=(
                                             f"{gate.REPO}/releases/download/v{version}/{n}"))
                                    for i, (n, item) in enumerate(files.items(), 1)])

    def verify(self, release):
        gate.verify_release(release, self.raw, self.build["commit"], self.build["tree"], self.trust)

    def test_all_attachments_are_mandatory_and_unique(self):
        self.verify(self.release)
        for item in self.release["assets"]:
            with self.subTest(file=item["name"]), self.assertRaises(ValueError):
                self.verify(dict(self.release, assets=[a for a in self.release["assets"] if a != item]))
            for key, value in (("size", 0), ("digest", "sha256:"+"9"*64),
                               ("browser_download_url", "https://example.org"), ("state", "starter")):
                assets = [dict(a, **{key: value}) if a == item else a for a in self.release["assets"]]
                with self.subTest(file=item["name"], key=key), self.assertRaises(ValueError):
                    self.verify(dict(self.release, assets=assets))
        with self.assertRaises(ValueError):
            self.verify(dict(self.release, assets=self.release["assets"]*2))
        for key, value in (("prerelease", True), ("draft", True), ("tag_name", "v5.0.1rc1"), ("body", "Short")):
            with self.assertRaises(ValueError):
                self.verify(dict(self.release, **{key: value}))

    def test_release_updates_are_bound_to_installer_and_portable_worker(self):
        names = {a["name"] for a in self.release["assets"] if a["name"].endswith(".bin")}
        self.assertEqual(names, {gate.protocol.asset_name(t) for t in gate.PLATFORMS} | {gate.WORKER_ASSET})
        for name in (gate.WORKER_ASSET, gate.protocol.asset_name("linux-aarch64")):
            reports = deepcopy(self.reports)
            reports["linux-aarch64"]["updates"][name]["sha256"] = "f"*64
            with self.subTest(name=name), self.assertRaises(ValueError):
                gate.validate(reports, self.build, trust=self.trust)

    def test_no_mixed_builds_or_substitutions(self):
        for section, key, value in [
                ("build", "tree", "d"*40), ("build", "run", "123-2"), ("receipt", "trust", "e"*64),
                ("receipt", "version", "3.0.11"), ("receipt", "commit", "f"*40), ("receipt", "size", 100),
                ("receipt", "channel", "candidate"), ("receipt", "sha256", "2"*64),
                ("receipt", "platform", "darwin-arm64"), ("receipt", "installer", "wrong.deb"),
                ("images", "updater", self.reports["linux-aarch64"]["images"]["updater"]),
                ("images", "server", self.reports["linux-x86_64"]["images"]["updater"])]:
            reports = deepcopy(self.reports)
            reports["linux-x86_64"][section][key] = value
            with self.subTest(section=section, key=key), self.assertRaises(ValueError):
                gate.validate(reports, self.build, trust=self.trust)
        for target in gate.PLATFORMS:
            reports = deepcopy(self.reports)
            del reports[target]
            with self.assertRaises(ValueError):
                gate.validate(reports, self.build, trust=self.trust)
        for report in self.reports.values():
            report["mode"] = "rehearsal"
        with self.assertRaises(ValueError):
            gate.validate(self.reports, self.build, trust=self.trust)
        with self.assertRaises(ValueError):
            gate.assemble(self.reports, self.build, self.kits, "## English")

    def test_pages_keep_the_published_tag_while_the_next_release_is_private(self):
        # Use the previous documented release as input, independent of the Pages pin.
        order = gate.protocol.version_order
        published = max(
            (note.stem for note in (ROOT / "docs/release-notes").glob("5.*.*.md")
             if order(note.stem) < order(VERSION)),
            key=order,
        )
        self.assertEqual(build_pages.PUBLISHED_STABLE, published)
        upcoming = self.release
        self.prepare(published)
        release, raw = self.release, self.raw
        tag = json.dumps(dict(sha=self.build["commit"], commit=dict(tree=dict(sha=self.build["tree"]))))
        site = self.tmp / "published"
        with patch.dict("os.environ", {"V5_UPDATE_KEY_SHA256": self.trust}):
            with patch.object(build_pages.subprocess, "check_output", side_effect=[tag, raw]):
                build_pages.build(site, [dict(upcoming, draft=True), release])
            # Never fall back to the prior release if the new public one is damaged.
            with self.assertRaises(ValueError):
                build_pages.site_release([release, dict(upcoming, assets=[])])
            with patch.object(build_pages.subprocess, "check_output", side_effect=[tag, raw]), self.assertRaises(ValueError):
                build_pages.site_release([dict(release, assets=release["assets"] + release["assets"][:1])])
        for prefix in ("", "zh"):
            self.assertIn(f"/blob/v{published}/docs/installation-v5", (site / prefix / "index.html").read_text())
            self.assertIn(f"/download/v{published}/", (site / prefix / "install/index.html").read_text())
        with self.assertRaises(ValueError):
            gate.verify_release(release, raw, self.build["commit"], self.build["tree"], self.trust)

    def test_site_promotion_needs_independent_approval_and_all_files(self):
        from test_release_channels import release
        candidates = [release(), dict(self.release, draft=True), dict(self.release, prerelease=True)]
        with patch.dict("os.environ", {"V5_UPDATE_KEY_SHA256": ""}):
            self.assertEqual(build_pages.site_release(candidates)[1], "3")
            with self.assertRaises(ValueError):
                build_pages.build(self.tmp / "unapproved", candidates + [self.release])
        self.assertFalse((self.tmp / "unapproved").exists())
        tag = json.dumps(dict(sha=self.build["commit"], commit=dict(tree=dict(sha=self.build["tree"]))))
        with patch.dict("os.environ", {"V5_UPDATE_KEY_SHA256": self.trust}):
            with patch.object(build_pages.subprocess, "check_output", side_effect=[tag, self.raw]):
                build_pages.build(self.tmp / "site", candidates + [self.release])
            missing = self.release["assets"][1:]
            with patch.object(build_pages.subprocess, "check_output", side_effect=[tag, self.raw]), self.assertRaises(ValueError):
                build_pages.build(self.tmp / "bad", candidates + [dict(self.release, assets=missing)])
            with self.assertRaises(ValueError):
                build_pages.site_release(candidates)
        self.assertFalse((self.tmp / "bad").exists())
        for prefix in ("", "zh"):
            text = (self.tmp / "site" / prefix / "index.html").read_text(encoding="utf-8")
            self.assertIn(f"/blob/v{VERSION}/docs/installation-v5", text)
            suffix = ".zh-CN" if prefix else ""
            self.assertIn(f"/blob/v{VERSION}/docs/migration{suffix}.md", text)
            self.assertNotIn("Install on Mac.command", text)
            guide = f"upgrade-from-5.0{suffix}.md"
            steps = (ROOT / "docs" / guide).read_text(encoding="utf-8")
            for page, section in (("index", "Windows"), ("mac", "Mac"), ("linux", "Linux"), ("nas", "NAS")):
                html = (self.tmp / "site" / prefix / "install" / f"{page}.html").read_text()
                self.assertIn(f"/blob/main/docs/{guide}#{section.lower()}", html)
                self.assertIn(f"## {section}\n", steps)
            for name in ("README" + suffix, "docs/installation-v5" + suffix,
                         "docs/USER_GUIDE" if prefix else "docs/USER_GUIDE.en"):
                self.assertIn(guide, (ROOT / f"{name}.md").read_text(encoding="utf-8"))

    def test_checker_and_worker_reject_same_invalid_targets_before_fetch(self):
        asset, = [a for a in self.release["assets"] if a["name"].endswith(".zip")]
        for assets in ([asset, asset], [asset, dict(asset, name=f"CuckooCue-Compose-{VERSION}.zip")],
                       [dict(asset, digest=None)], [dict(asset, digest="invalid")], [dict(asset, size=True)],
                       [dict(asset, size=2_000_001)], [dict(asset, state="starter")]):
            release = dict(self.release, assets=assets)
            self.assertEqual(select([release], "5"), ("unpublished", None))
            with patch.object(worker, "urlopen", return_value=io.BytesIO(json.dumps([release]).encode())) as fetch:
                with self.assertRaises(ValueError):
                    worker.published_target(VERSION, "5")
                fetch.assert_called_once()
