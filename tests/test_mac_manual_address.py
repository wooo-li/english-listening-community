"""Addresses the Mac wizard can use in the browser and the listening container."""
import sys
import unittest
from pathlib import Path

if sys.platform == "win32":
    raise unittest.SkipTest("macOS installer needs Unix sockets and file locking")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from mac_installer import manual_base, service_base


class ManualAddressTests(unittest.TestCase):
    def test_normalizes_web_addresses_and_bare_hosts(self):
        for raw, expected in {
            " music.local ": "http://music.local:8095",
            "192.0.2.1:8100": "http://192.0.2.1:8100",
            "https://music.example/": "https://music.example",
            "http://localhost:8120/#/discover": "http://localhost:8120",
            "[::1]:8120": "http://[::1]:8120",
        }.items():
            with self.subTest(raw=raw):
                self.assertEqual(manual_base(raw), expected)

    def test_invalid_input_is_not_used_as_an_endpoint(self):
        for raw in ("", "file:///etc", "http://user:pw@host", "http://host:0", "http://host:65536",
                    "http://bad host", "http://host/path", "http://host/?token=x", "http://host:",
                    "http://host\\other", "http://{a,b}.local", "http://[::1%bad]"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                manual_base(raw)

    def test_container_maps_only_loopback(self):
        for host in ("127.0.0.1", "localhost", "[::1]"):
            self.assertEqual(service_base(f"http://{host}:58222"), "http://host.docker.internal:58222")
        self.assertEqual(service_base("https://music.local:443"), "https://music.local:443")
