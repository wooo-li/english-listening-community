"""Offline upgrade through the v5.1.2 fixed launcher with disposable signed programs."""
import importlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from cuckoocue import paired_feed as feed, update_protocol as protocol, update_network as network
from cuckoocue.update_state import Journal
from cuckoocue import paired_launcher, runtime_components as runtime
from test_paired_adapters import LocalHost
from listening.cutover import JOB
from cuckoocue import channels
from tools import build_paired_worker, paired_release
import test_paired_update as fixtures


def response(contents):
    stream = io.BytesIO(contents)
    stream.status = 200
    return stream


class ReleaseTransition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Factory(fixtures.PairedUpdate):
            pass
        Factory.setUpClass()
        cls.addClassCleanup(Factory.doClassCleanups)
        cls.signer = Factory
        cls.key = Factory.public
        cls.start = Factory.offer("5.1.2", 1)
        cls.bridge = Factory.offer("5.1.3", 2, cls.start)
        cls.future = Factory.offer("5.2.0", 3, cls.bridge)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.record = protocol.verified(self.future, self.key)

    def test_release_asset_is_fixed_and_retries_start_at_zero(self):
        for target in sorted(protocol.NATIVE | protocol.CONTAINERS):
            nas = target in protocol.CONTAINERS
            raw = (("worker" if nas else target) + "5.2.0").encode()
            progress = []
            root = self.root / target
            root.mkdir()
            with (patch.object(network, "urlopen", side_effect=[response(raw[:2]), response(raw)]) as get,
                  patch.object(network.time, "sleep"), patch.object(feed, "fetch", side_effect=AssertionError)):
                path = feed.cache(root, self.record, target, progress=lambda *x: progress.append(x))
                self.assertEqual(get.call_count, 2)
                self.assertEqual(get.call_args.args[0].full_url,
                                 "https://github.com/wooo-li/english-listening-community/releases/download/"
                                 f"v5.2.0/CuckooCue-Update-{'nas' if nas else target}.bin")
                self.assertEqual(path.read_bytes(), raw)
                self.assertEqual(progress, [(2, len(raw)), (len(raw), len(raw))])
                feed.cache(root, self.record, target)
                self.assertEqual(get.call_count, 2)

    def test_corrupt_or_oversized_never_installed_and_no_git_fallback(self):
        for raw in (b"worker5.2.1", b"worker5.2.0!"):
            with (patch.object(network, "urlopen", return_value=response(raw)) as get,
                  patch.object(feed, "fetch", side_effect=AssertionError), self.assertRaises(ValueError)):
                feed.cache(self.root, self.record, "docker-arm64")
            get.assert_called_once()
            self.assertFalse(list(self.root.rglob("worker.pyz")))
        for url in ("http://github.com/a", "https://evil.invalid/a", "https://github.com.evil.invalid/a"):
            with self.assertRaises(ValueError):
                network._ReleaseRedirect().redirect_request(None, None, 302, "", {}, url)

    def test_old_boot_verifier_cannot_accept_large_files_even_on_another_platform(self):
        large = dict(self.record["native"])
        large["linux-x86_64"] = dict(large["linux-x86_64"], size=protocol.GIT_LIMIT + 1)
        with self.assertRaises(ValueError):
            protocol.validate(dict(self.record, native=large))
        with self.assertRaises(ValueError):
            protocol.validate(dict(self.record, native=large, min_launcher=2))

    def test_portable_worker_from_release_is_probed_before_pinned_image_pull(self):
        from test_paired_adapters import worker
        root = Path(__file__).resolve().parents[1]
        version = self.record["version"]
        archive = build_paired_worker.build(root, version)
        docker = dict(self.record["docker"], updater=dict(size=len(archive), sha256=fixtures.sha(archive)))
        packet = self.signer.sign(dict(self.record, docker=docker), self.bridge)
        ledger = Journal(self.root / "state", self.key, "docker-arm64", "household")
        ledger.initialize(self.bridge)
        instance = object.__new__(worker.PairedWorker)
        instance.root = self.root
        instance.job = dict(id="test", version=version)
        instance.exchange = Mock()
        instance.ledger = ledger
        real_command = worker.command
        events = []

        def command(*args, **kwargs):
            if args[0] == "docker":
                self.assertEqual(args[-1], feed.image(instance.pair))
                events.append("inspect")
                return "image"
            events.append("identity")
            return real_command(*args, **kwargs)

        with (patch.object(feed, "fetch", side_effect=lambda name, limit, out: out.write(packet)),
              patch.object(network, "urlopen", return_value=response(archive)) as download,
              patch.object(worker, "command", side_effect=command),
              patch.object(worker, "pull_image", side_effect=lambda pair, progress: events.append(pair.server))):
            instance.notice = feed.refresh(ledger)
            instance.pair = protocol.select(instance.notice, ledger.target)
            instance.pull(feed.image(instance.pair))
            self.assertTrue(download.call_args.args[0].full_url.endswith("/CuckooCue-Update-nas.bin"))
            self.assertEqual(events, ["identity", docker["server_index"], "inspect"])
            self.assertEqual(ledger.recover().version, "5.1.3")

    def test_next_release_and_withdrawal_only_publish_metadata(self):
        files = self.root / "files"
        files.mkdir()
        for target in protocol.NATIVE | {"docker-amd64"}:
            prefix = target if target in protocol.NATIVE else "worker"
            (files / protocol.asset_name(target)).write_bytes((prefix+"5.2.0").encode())
        previous = self.root / "old"
        (previous / "versions").mkdir(parents=True)
        (previous / "versions/5.1.3.json").write_bytes(self.bridge)
        (previous / "latest.json").write_bytes(self.bridge)
        (previous / "release.json").write_bytes(self.bridge)
        body = protocol.encoded(self.record)
        directory = self.root / "next" / "paired"
        with patch.object(paired_release, "reviewed", return_value=body):
            paired_release.prepare(self.root, self.key, self.signer.key, directory,
                                   3, 1003, fixtures.sha(body), previous)
            self.assertEqual(paired_release.current(directory), self.future)
            self.assertEqual({p.name for p in directory.iterdir()}, {"versions", "release.json"})
            self.assertEqual((directory / "versions/5.1.3.json").read_bytes(), self.bridge)
            self.assertEqual((previous / "latest.json").read_bytes(), self.bridge)
            stopped = self.root / "withdrawn" / "paired"
            notice = paired_release.withdrawal(directory, self.key)
            paired_release.withdraw(directory, self.key, self.signer.key, stopped, fixtures.sha(notice))
            self.assertTrue(protocol.verified(paired_release.current(stopped), self.key)["withdrawn"])
            self.assertEqual({p.name for p in stopped.iterdir()}, {"versions", "release.json"})

    def test_component_corruption_after_staging_restores_program_and_component_offline(self):
        target = "linux-x86_64"
        ledger = Journal(self.root / "paired.sqlite3", self.key, target, "home")
        host = LocalHost(self.root, {})
        self.addCleanup(host.db.close)
        requirements = {}
        original_start = host.start

        def start(pair, program):
            runtime.activate(self.root, program, requirements[pair.version])
            return original_start(pair, program)

        host.start = start
        previous = self.bridge
        with patch.object(runtime, "probe") as probe:
            for serial, version in enumerate(("5.2.0", "5.2.1"), 3):
                binary = (target+version).encode()
                audio = ("audio"+version).encode()
                items = {protocol.audio_name(target): dict(size=len(audio), sha256=fixtures.sha(audio))}
                requirements[version] = items
                build = dict(version=version)
                report = dict(build=build, receipt=dict(platform=target), components=items,
                              updates={protocol.asset_name(target): dict(size=len(binary), sha256=fixtures.sha(binary))})
                raw = protocol.encoded(dict(schema=1, mode="stable", build=build, platforms={target: report}))
                packet = self.signer.offer(version, serial, previous, inventory=fixtures.sha(raw))
                previous = packet
                record = protocol.verified(packet, self.key)
                pair = protocol.select(record, target)
                if serial == 3:
                    ledger.initialize(packet)
                    path = feed.program(self.root, pair)
                    path.parent.mkdir(parents=True)
                    path.write_bytes(binary)
                    component = runtime.location(self.root, pair.updater)
                    component.parent.mkdir(parents=True)
                    component.write_bytes(audio)
                    continue
                ledger.observe(packet)
                with patch.object(network, "urlopen", side_effect=[response(raw), response(binary), response(audio)]):
                    runtime.stage(self.root, record, target, ledger.status(), None, lambda *_: items)
                job = dict(id="test", attempt="trial", version=version, phase="switching")
                ledger.prepare(job, pair, "verified backup")
                host.db.set(JOB, dict(job, committed="trial"))
                runtime.location(self.root, pair.updater).write_bytes(b"damaged")
            with patch.object(network, "urlopen", side_effect=AssertionError):
                paired_launcher.switch(ledger, host, activate=True)
                self.assertEqual(host.job()["phase"], "rolled_back")
                paired_launcher.switch(ledger, host)
            self.assertEqual(host.started, ["5.2.0", "5.2.0"])
            self.assertEqual(probe.call_args.args, (component,))
            self.assertEqual(host.db.get("plan:3"), {"position": 9})

    def test_original_512_launcher_switches_both_hops_and_rolls_back(self):
        # Exercise the exact, immutable parent. A shallow source export may omit its commit.
        revision = "b6d6a2bd0bd7ab4921ccdd91c7c4e4ea2939a378"
        root = Path(__file__).resolve().parents[1]
        if subprocess.run(["git", "cat-file", "-e", revision], cwd=root, capture_output=True).returncode:
            if os.environ.get("CUCKOOCUE_REQUIRE_512_BASELINE") == "1":
                self.fail("Missing v5.1.2 launcher baseline in CI checkout")
            self.skipTest("v5.1.2 source history required")
        package = self.root / "original_512"
        package.mkdir()
        (package / "__init__.py").touch()
        modules = ("paired_launcher", "update_state", "update_network", "update_protocol", "paired_feed", "channels")
        for name in modules:
            path = "cuckoocue/" + name + ".py"
            (package / (name+".py")).write_bytes(subprocess.check_output(
                ["git", "show", revision+":"+path], cwd=root))
        with patch.object(sys, "path", [str(self.root), *sys.path]):
            original = importlib.import_module("original_512.paired_launcher")
            old = importlib.import_module("original_512.update_state")
            old_channels = importlib.import_module("original_512.channels")
        # Docker discovers the latest compatible kit independently of the worker.
        releases = []
        for version in ("5.2.0", "5.1.3", "5.1.2"):
            name = channels.kit(version) + ".zip"
            asset = dict(name=name, digest="sha256:"+"f"*64, size=1024, state="uploaded",
                         browser_download_url=f"{fixtures.gate.REPO}/releases/download/v{version}/{name}")
            releases.append(dict(tag_name="v"+version, assets=[asset], prerelease=False, draft=False))
        self.assertEqual(old_channels.select(releases, "5"), ("available", "5.1.3"))
        self.assertEqual(channels.select(releases, "5"), ("available", "5.2.0"))
        for target in sorted(protocol.NATIVE | protocol.CONTAINERS):
            with self.subTest(target=target):
                self.replay(original, old, target)

    def replay(self, original, old, target):
        root = self.root / target
        root.mkdir()
        journal = old.Journal(root / "paired.sqlite3", self.key, target, "home")
        legacy = original.feed
        nas = target in protocol.CONTAINERS
        prefix = "worker" if nas else target
        binary = root / "bootstrap"
        binary.write_bytes((prefix+"5.1.2").encode())
        ref = legacy.image(legacy.protocol.select(legacy.protocol.verified(self.start, self.key), target)) if nas else None
        bridge = legacy.protocol.select(legacy.protocol.verified(self.bridge, self.key), target)
        files = {"versions/5.1.2.json": self.start, "latest.json": self.bridge,
                 "files/"+bridge.updater+".bin": (prefix+"5.1.3").encode()}
        host = LocalHost(root, {})
        self.addCleanup(host.db.close)

        def switch(ledger, record, attempt, phase):
            job = dict(id=attempt, attempt=attempt, phase="switching", version=record["version"])
            selector = legacy.protocol if ledger is journal else protocol
            ledger.prepare(job, selector.select(record, target), "backup")
            host.db.set(JOB, dict(job, committed=attempt))
            original.switch(journal, host, activate=True)
            self.assertEqual(host.job()["phase"], phase)
            original.switch(journal, host)
            self.assertEqual(host.db.get("plan:3"), {"position": 9})

        with patch.object(legacy, "fetch", side_effect=lambda name, limit, out, *args: out.write(files[name])):
            legacy.enroll(journal, "5.1.2", binary, ref=ref)
            record = legacy.refresh(journal)
            legacy.cache(root, record, target)
            switch(journal, record, "bridge", "done")
        self.assertEqual(journal.recover().version, "5.1.3")
        ledger = Journal(journal.path, self.key, target, "home")
        with patch.object(feed, "fetch", side_effect=lambda name, limit, out, *args: out.write({"release.json": self.future}[name])):
            record = feed.refresh(ledger)
        with patch.object(network, "urlopen", return_value=response((prefix+"5.2.0").encode())):
            feed.cache(root, record, target)
        host.fail.add("5.2.0")
        switch(ledger, record, "fault", "rolled_back")
        self.assertEqual(journal.recover().version, "5.1.3")
        host.fail.clear()
        with patch.object(network, "urlopen", return_value=response((prefix+"5.2.0").encode())):
            feed.cache(root, record, target)
        switch(ledger, record, "retry", "done")
        self.assertEqual(journal.recover().version, "5.2.0")
