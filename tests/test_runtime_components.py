"""Local signed release fixtures, no network, Docker service or production keys."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from cuckoocue import paired_feed as feed, runtime_components as runtime, update_protocol as protocol
from tools import native_components, release_gate_v5 as gate, release_pipeline_v5 as pipeline, release_v5
from test_release_transition import response


def spec(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


class RuntimeTests(unittest.TestCase):
    target = "linux-x86_64"
    version = "5.2.0"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.name = protocol.audio_name(self.target)
        self.binary = b"stub"
        self.audio = b"audio"
        self.state = dict(active=None, previous=None)
        self.progress = []
        self.prepare(spec(self.audio))
        self.downloads = self.enterContext(patch.object(runtime.update_network, "urlopen"))
        self.probe = self.enterContext(patch.object(runtime, "probe"))

    def prepare(self, audio):
        self.items = {self.name: audio} if audio else {}
        build = dict(version=self.version)
        native = {t: spec(t.encode()) for t in protocol.NATIVE}
        native[self.target] = spec(self.binary)
        report = dict(build=build, receipt=dict(platform=self.target), components=self.items,
                      updates={protocol.asset_name(self.target): native[self.target]})
        self.inventory = protocol.encoded(dict(schema=1, build=build, mode="stable",
                                               platforms={self.target: report}))
        self.record = dict(schema="cuckoocue.pair/1", channel="stable", version=self.version,
                           issued=1, serial=1, withdrawn=False, inventory=spec(self.inventory)["sha256"],
                           native=native, min_launcher=1, data_format=1, rollback=True,
                           docker=dict(updater=spec(b"worker"), server_index="b"*64))
        self.pair = protocol.select(self.record, self.target)
        self.path = runtime.location(self.root, self.pair.updater)

    def stage(self, *inputs, pins=None):
        self.downloads.side_effect = inputs
        return runtime.stage(self.root, self.record, self.target, self.state,
                             lambda *p: self.progress.append(p), lambda *_: self.items if pins is None else pins)

    def test_over_95_mib_stream_cache_offline_revalidation_and_corruption(self):
        size = 96 * 1024**2
        source = self.root / "component"
        with source.open("wb") as out:
            out.truncate(size)
        self.prepare(gate.file_record(source))
        with source.open("rb") as raw:
            raw.status = 200
            binary = self.stage(response(self.inventory), response(self.binary), raw)
        self.assertEqual(gate.file_record(self.path), self.items[self.name])
        self.assertEqual(self.progress[-1], (size+len(self.binary),)*2)
        self.assertEqual(self.progress, sorted(self.progress))
        self.assertEqual(self.downloads.call_count, 3)
        self.assertTrue(self.downloads.call_args.args[0].full_url.endswith("/"+self.name))
        self.stage(response(self.inventory))
        self.assertEqual(self.downloads.call_count, 4)
        self.assertEqual(runtime.activate(self.root, binary, self.items), self.path)
        self.path.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            runtime.activate(self.root, binary, self.items)
        self.assertEqual(self.downloads.call_count, 4)

    def test_inventory_digest_and_program_pin_required_before_component_download(self):
        with self.assertRaisesRegex(ValueError, "Untrusted"):
            self.stage(response(self.inventory+b" "))
        self.assertEqual(self.downloads.call_count, 1)
        with self.assertRaisesRegex(ValueError, "disagree"):
            self.stage(response(self.inventory), response(self.binary), pins={})
        self.assertEqual(self.downloads.call_count, 3)
        self.probe.assert_not_called()

    def test_component_failure_and_retry_dont_switch_or_touch_active_files(self):
        active = Mock(updater="a"*64)
        previous = Mock(updater="c"*64)
        self.state = dict(active=active, previous=previous)
        for item in (active, previous, Mock(updater="d"*64)):
            path = runtime.location(self.root, item.updater)
            path.parent.mkdir(parents=True)
            path.write_bytes(b"kept")
        with self.assertRaisesRegex(ValueError, "Damaged"):
            self.stage(response(self.inventory), response(self.binary), response(b"wrong"))
        self.assertFalse(self.path.exists())
        self.probe.assert_not_called()
        self.probe.side_effect = subprocess.TimeoutExpired("probe", 8)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.stage(response(self.inventory), response(self.audio))
        self.probe.side_effect = None
        self.stage(response(self.inventory))
        for item in (active, previous):
            self.assertEqual(runtime.location(self.root, item.updater).read_bytes(), b"kept")
        self.assertFalse(runtime.location(self.root, "d"*64).exists())

    def test_low_space_before_downloading_any_program(self):
        with patch.object(shutil, "disk_usage", return_value=Mock(free=runtime.RESERVE+5)):
            with self.assertRaises(OSError):
                self.stage(response(self.inventory))
        self.assertEqual(self.downloads.call_count, 1)

    def test_untrusted_component_paths_and_oversized_metadata(self):
        for bad in ({'../audio': spec(self.audio)}, {self.name: dict(spec(self.audio), url="https://bad")},
                    {self.name: dict(spec(self.audio), size=True)}, {self.name: dict(spec(self.audio), size=2**31)}):
            with self.assertRaises(ValueError):
                protocol.components(self.version, self.target, bad)
        with self.assertRaises(ValueError):
            protocol.components(protocol.BRIDGE, self.target, self.items)
        with self.assertRaises(ValueError):
            protocol.components(self.version, "docker-amd64", self.items)
        with self.assertRaises(ValueError):
            self.stage(response(bytes(65537)))

    @unittest.skipUnless(os.name == "posix", "Requires local symlinks")
    def test_symlink_and_hardlink_substitution(self):
        source = self.root / "good"
        source.write_bytes(self.audio)
        self.path.parent.mkdir(parents=True)
        self.path.symlink_to(source)
        with self.assertRaises(ValueError):
            self.stage(response(self.inventory))
        self.path.unlink()
        self.path.hardlink_to(source)
        with self.assertRaises(ValueError):
            self.stage(response(self.inventory), response(self.binary), response(self.audio))
        self.probe.assert_not_called()
        self.assertEqual(source.read_bytes(), self.audio)

    def test_first_install_copies_a_pinned_component_and_works_without_installer(self):
        binary = self.root / "server"
        binary.write_bytes(self.binary)
        source = self.root / "installer"
        source.write_bytes(self.audio)
        self.assertEqual(runtime.activate(self.root, binary, self.items, bundled=source), self.path)
        source.unlink()
        runtime.activate(self.root, binary, self.items)
        self.assertEqual(self.probe.call_count, 2)
        self.downloads.assert_not_called()

    def test_build_input_requires_checked_pin_and_is_carried_in_sealed_bundle(self):
        tools = self.root / "tools"
        tools.mkdir()
        inputs = self.root / "approved"
        inputs.mkdir()
        pin = tools / "audio-runtime.json"
        pin.write_bytes(protocol.encoded({self.target: self.items[self.name]}))
        source = inputs / self.name
        source.write_bytes(b"wrong")
        with (patch.object(native_components, "ROOT", self.root),
              patch.dict(os.environ, CC_COMPONENT_INPUTS=str(inputs))):
            with self.assertRaises(ValueError):
                native_components.prepare_inputs(self.version, self.target)
            source.write_bytes(self.audio)
            with self.assertRaises(ValueError):
                native_components.prepare_inputs(protocol.BRIDGE, self.target)
            native_components.prepare_inputs(self.version, self.target)
            self.assertEqual((self.root / "components" / self.name).read_bytes(), self.audio)
        report = dict(files={}, images={}, components=self.items)
        path = self.root / "receipt.json"
        path.write_bytes(protocol.encoded(report))
        folder = self.root / "desktop"
        folder.mkdir()
        shutil.copyfile(source, folder / self.name)
        bundle = pipeline.write_bundle(self.root, path, report, source)
        dest = self.root / "unpacked"
        self.assertEqual(pipeline.unpack(bundle, dest), report)
        self.assertEqual(gate.public_files(dict(kits={}, platforms={self.target: report})), self.items)
        self.assertEqual((dest / "files" / self.name).read_bytes(), self.audio)

    def test_build_probe_cannot_leave_files_inside_the_signed_app(self):
        bundle = self.root / "server.app"
        bundle.mkdir()
        file = bundle / runtime.EXECUTABLE
        file.write_bytes(self.audio)
        def writes_on_probe(path):
            self.assertNotEqual(path.parent, bundle)
            (path.parent / "checked").touch()
        with patch.object(runtime, "probe", side_effect=writes_on_probe) as probe:
            release_v5.check_component(file, spec(self.audio), self.root / self.name)
            probe.assert_called_once()
        self.assertEqual(list(bundle.iterdir()), [file])
        self.assertEqual((self.root / self.name).read_bytes(), self.audio)

    def test_empty_component_set_is_supported(self):
        self.prepare(None)
        binary = self.stage(response(self.inventory), response(self.binary))
        self.assertIsNone(runtime.activate(self.root, binary, {}))
        self.assertFalse(self.path.exists())
        self.probe.assert_not_called()
