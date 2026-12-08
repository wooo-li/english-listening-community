import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from listening import first_run


class FirstRunTests(unittest.TestCase):
    def test_manual_address(self):
        self.assertEqual(first_run.endpoint("music.local"), "http://music.local:8095")
        self.assertEqual(first_run.endpoint("http://127.0.0.1:8095"), "http://127.0.0.1:8095")
        for value in ("file:///data/config.json", "http://name:secret@music.local", "http://169.254.1.2",
                      "http://music.local/api", "http://music.local/#fragment"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                first_run.endpoint(value)

    def test_configuration_created_once_and_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "audio").mkdir()
            path = root / "data" / "config.json"
            path.parent.mkdir()
            config = dict(auth_mode="local", ma_url="http://music.local:8095", public_url="http://localhost:19098",
                          provider_id="builtin", ma_token="unit-test", data_dir=str(path.parent), audio_root=str(root / "audio"))
            with patch.object(first_run, "DATA", path.parent), patch.object(first_run, "CONFIG", path):
                first_run.save_config(config)
                with self.assertRaises(FileExistsError):
                    first_run.save_config(dict(config, ma_token="different"))
                self.assertEqual(json.loads(path.read_text()), config)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(list(path.parent.iterdir()), [path])


class WindowsBootstrapTests(unittest.IsolatedAsyncioTestCase):
    def test_browser_addresses(self):
        with patch.dict("os.environ", {"CC_MA_BROWSER_PORT": "50123"}):
            self.assertEqual(first_run.windows_browser_base("http://managed-ma:8095"), "http://127.0.0.1:50123")
            self.assertEqual(first_run.windows_browser_base("http://host.docker.internal:9095"), "http://127.0.0.1:9095")
            self.assertEqual(first_run.windows_browser_base("http://music.local:8095"), "http://music.local:8095")

    async def test_only_local_browser_launched_by_installer_can_request_install(self):
        from aiohttp import web
        from aiohttp.test_utils import make_mocked_request
        key = "a" * 64
        with tempfile.TemporaryDirectory() as tmp, patch.object(first_run, "WINDOWS", True), patch.object(first_run, "REQUESTS", Path(tmp)):
            (Path(tmp) / "launch.key").write_text(key)
            wizard = first_run.Wizard(None)
            def request(path, host="127.0.0.1:50111", headers=None):
                return make_mocked_request("GET", path, headers={"Host":host, **(headers or {})})
            with self.assertRaises(web.HTTPForbidden):
                await wizard.page(request("/"))
            with self.assertRaises(web.HTTPForbidden):
                await wizard.page(request("/launch/" + key, "desktop.local:50111"))
            with self.assertRaises(web.HTTPSeeOther) as launch:
                await wizard.page(request("/launch/" + key + "?lang=zh"))
            self.assertEqual(launch.exception.location, "/?lang=zh")
            response = await wizard.page(request("/manual?lang=zh", headers={"Cookie": "cc_windows_setup="+key}))
            self.assertIn("音乐服务地址", response.text)
