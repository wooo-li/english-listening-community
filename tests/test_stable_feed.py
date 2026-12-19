"""Disposable keys and a local HTTP response double, never a production endpoint."""
import base64
import hashlib
import io
import json
import platform
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import native_feed as feed
import native_update as update
import sign_native_feed as signer
import pack_native_preview
import test_release_gate_v5 as fixtures

VERSION = signer.gate.VERSION
TARGET = sys.platform + "-" + platform.machine()


class StableFeed(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        directory = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.key, cls.public = directory / "test.key", directory / "test.pem"
        subprocess.run(["openssl", "genrsa", "-out", cls.key, "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", cls.key, "-pubout", "-out", cls.public],
                       check=True, capture_output=True)
        cls.trust = update.digest(cls.public)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "installed"
        self.home.mkdir()
        (self.home / update.BINARY).write_bytes(b"running")
        self.enterContext(patch.object(update, "KEY", self.public))
        self.enterContext(patch.object(update, "__version__", VERSION + ".dev1"))
        self.enterContext(patch.object(feed, "CHANNEL", "stable"))
        self.binary = self.root / "program"
        self.binary.write_bytes(b"test program")
        self.pin = update.digest(self.binary)
        self.receipt = dict(trust=self.trust, platform=TARGET, version=VERSION,
                            channel="stable", payload=self.pin)
        self.now = int(time.time())
        self.current = self.root / "one"
        self.offer = self.issue(self.current)
        self.updates = update.NativeUpdates(self.home, enabled=True)
        self.requests = []
        self.connection = self.enterContext(patch.object(feed.http.client, "HTTPSConnection"))
        self.connection.return_value.getresponse.side_effect = self.response

    def issue(self, folder, previous=None, action="offer", when=None):
        return signer.issue(folder, TARGET, self.key, self.trust, self.receipt, self.binary, previous,
                            action, when or self.now)

    def response(self):
        path = self.connection.return_value.request.call_args.args[1]
        name = path.removeprefix(feed.BASE)
        self.requests.append(name)
        response = io.BytesIO((self.current / name).read_bytes())
        response.status = 200
        return response

    async def status(self):
        return json.loads((await self.updates.latest(None)).body)["status"]

    async def test_current_new_renew_withdraw_and_replay_after_restart(self):
        with patch.object(update, "__version__", VERSION):
            self.assertEqual(await self.status(), "current")
        self.assertEqual(await self.status(), "new")
        self.assertTrue(self.updates.accepts(VERSION))
        self.assertEqual(self.requests, ["offer.json"] * 2)
        renewed = self.issue(self.root / "two", self.offer, "renew", self.now+1)
        self.current = self.root / "two"
        self.assertEqual(update.confirm_stable(self.home, VERSION, self.pin), renewed)
        self.current = self.root / "three"
        withdrawn = self.issue(self.current, renewed, "withdraw", self.now+2)
        self.assertEqual(await self.status(), "withdrawn")
        self.assertFalse(self.updates.accepts(VERSION))
        self.assertFalse(list(self.current.glob("*.bin")))
        self.updates = update.NativeUpdates(self.home, enabled=True)
        self.current = self.root / "two"
        self.assertEqual(await self.status(), "invalid")
        self.assertFalse(self.updates.accepts(VERSION))
        for changes in [dict(withdrawn=False), dict(sha256="f"*64), dict(bytes=9)]:
            with self.assertRaises(ValueError):
                update.remember_stable(self.home, dict(withdrawn, serial=4, **changes))
        self.assertEqual(set(self.requests), {"offer.json"})

    async def test_expiry_wrong_signature_wrong_platform_and_connection_loss(self):
        self.assertEqual(await self.status(), "new")
        with patch.object(feed.time, "time", return_value=self.offer["expires"]):
            self.assertEqual(await self.status(), "invalid")
        self.assertFalse(self.updates.accepts(VERSION))
        self.connection.return_value.getresponse.side_effect = TimeoutError()
        self.assertEqual(await self.status(), "offline")
        self.connection.return_value.getresponse.side_effect = self.response
        self.assertEqual(await self.status(), "new")
        path = self.current / "offer.json"
        packet = json.loads(path.read_bytes())
        path.write_text(json.dumps(dict(packet, signature=base64.b64encode(b"invalid").decode())))
        self.assertEqual(await self.status(), "invalid")
        self.current = self.root / "other"
        other = next(iter(signer.gate.PLATFORMS - {TARGET}))
        signer.issue(self.current, other, self.key, self.trust, dict(self.receipt, platform=other),
                     self.binary, None, "offer", self.now)
        self.assertEqual(await self.status(), "invalid")
        self.assertIsNone(self.updates.offer)
        self.assertEqual(set(self.requests), {"offer.json"})

    async def test_click_downloads_only_pinned_bytes_withdraw_before_switch_preserves_old_slot(self):
        self.assertEqual(await self.status(), "new")
        attempt = "1"*32
        with patch.object(update.subprocess, "check_output", return_value=update.identity(VERSION)):
            update.stage(self.home, VERSION, attempt, self.pin)
        self.assertEqual(self.requests, ["offer.json", "offer.json", self.pin+".bin"])
        folder = update.slot(self.home, attempt)
        self.current = self.root / "withdrawn"
        self.issue(self.current, self.offer, "withdraw")
        with self.assertRaises(ValueError):
            update.confirm_stable(self.home, VERSION, self.pin)
        with self.assertRaises(ValueError):
            update.stage(self.home, VERSION, "2"*32, self.pin)
        self.current = self.root / "one"
        with self.assertRaises(ValueError):
            update.stage(self.home, VERSION, "3"*32, self.pin)
        with self.assertRaises(ValueError):
            update.stage(self.home, VERSION, "4"*32, "local-" + self.pin)
        self.assertEqual(self.requests.count(self.pin+".bin"), 1)
        self.assertEqual((self.home / update.BINARY).read_bytes(), b"running")
        with patch.object(feed.time, "time", return_value=self.offer["expires"]+1):
            self.assertEqual(update.verified_binary(folder, VERSION).read_bytes(), self.binary.read_bytes())
            (folder / update.BINARY).write_bytes(b"test changed")
            with self.assertRaises(ValueError):
                update.verified_binary(folder, VERSION)

    async def test_offline_newer_fix_and_no_reactivation(self):
        self.assertEqual(await self.status(), "new")
        self.current = self.root / "withdrawal"
        withdrawn = self.issue(self.current, self.offer, "withdraw")
        self.assertEqual(await self.status(), "withdrawn")
        self.current = self.root / "still-stopped"
        again = self.issue(self.current, withdrawn, "renew")
        self.assertTrue(again["withdrawn"])
        self.assertEqual(await self.status(), "withdrawn")
        self.current = self.root / "fix"
        version = "5.9999.9999"
        self.receipt.update(version=version)
        with patch.object(signer.gate, "VERSION", version):
            self.issue(self.current, again)
        self.assertEqual(await self.status(), "new")
        self.assertTrue(self.updates.accepts(version))
        self.current = self.root / "withdrawal"
        self.assertEqual(await self.status(), "invalid")

    def test_no_signing_via_preview_no_replacement_or_invalid_lifetime(self):
        with patch.object(subprocess, "check_output") as execute, self.assertRaises(ValueError):
            pack_native_preview.pack(self.binary, self.key, self.root / "legacy", VERSION, channel="stable")
        execute.assert_not_called()
        for change in [dict(serial=True), dict(issued=self.now+301, expires=self.now+301+feed.LIFETIME),
                       dict(expires=self.offer["expires"]+1), dict(withdrawn=1), dict(version="5.0.0rc1"),
                       dict(bytes=feed.STABLE_LIMIT+1)]:
            with self.assertRaises(ValueError):
                feed.check(dict(self.offer, **change), now=self.now)
        self.binary.write_bytes(b"replacement")
        with self.assertRaises(ValueError):
            self.issue(self.root / "changed", self.offer, "renew")
        with self.assertRaises(ValueError):
            self.issue(self.root / "again", self.offer, "offer")

    def test_four_platform_snapshot_approval_and_recovery(self):
        fixture = fixtures.Distribution()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        programs = self.root / "programs"
        programs.mkdir()
        for target, report in fixture.doc["platforms"].items():
            raw = target.encode()
            checksum = hashlib.sha256(raw).hexdigest()
            report["receipt"].update(trust=self.trust, payload=checksum)
            (programs / (checksum+".bin")).write_bytes(raw)
        manifest = self.root / "release.json"
        manifest.write_bytes(signer.gate.encoded(fixture.doc))
        dest = self.root / "snapshot"
        options = dict(initial=True, manifest=manifest, payloads=programs)
        # Only the first stable target can bootstrap without prior history.
        if VERSION != "5.0.0":
            with self.assertRaises(ValueError):
                signer.prepare("offer", self.key, dest, approval=update.digest(manifest), **options)
            return
        with self.assertRaises(ValueError):
            signer.prepare("offer", self.key, dest, approval="a"*64, **options)
        binary = next(programs.glob("*.bin"))
        original = binary.read_bytes()
        binary.write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            signer.prepare("offer", self.key, dest, approval=update.digest(manifest), **options)
        self.assertFalse(dest.exists())
        binary.write_bytes(original)
        signer.prepare("offer", self.key, dest, approval=update.digest(manifest), **options)
        self.assertEqual(len(list(dest.rglob("*.bin"))), 4)
        signer.verify_snapshot(dest, self.public, 48)
        with patch.object(signer.time, "time", return_value=self.now + 6*86400), self.assertRaises(ValueError):
            signer.verify_snapshot(dest, self.public, 48)
        later = self.now + feed.LIFETIME + 30
        with patch.object(signer.time, "time", return_value=later):
            fresh = self.root / "fresh"
            signer.prepare("renew", self.key, fresh, previous=dest)
            signer.prepare("withdraw", self.key, self.root / "stop", previous=fresh)
            signer.verify_snapshot(self.root / "stop", self.public)
            with self.assertRaises(ValueError):
                signer.verify_snapshot(dest, self.public)
        for target in signer.gate.PLATFORMS:
            data = signer.read_previous(fresh, target, self.public, self.trust)
            self.assertEqual(data["serial"], 2)
            self.assertEqual(data["expires"], later+feed.LIFETIME)
            self.assertTrue(signer.read_previous(self.root / "stop", target, self.public, self.trust)["withdrawn"])
        (fresh / "stable" / TARGET / "offer.json").write_bytes((dest / "stable" / TARGET / "offer.json").read_bytes())
        with self.assertRaises(ValueError):
            signer.prepare("renew", self.key, self.root / "mixed", previous=fresh)
        self.assertFalse((self.root / "mixed").exists())
