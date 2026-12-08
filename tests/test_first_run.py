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

    async def test_windows_download_wait_page_and_failure_in_each_language(self):
        from aiohttp.test_utils import make_mocked_request
        with tempfile.TemporaryDirectory() as directory, patch.object(first_run, "WINDOWS", True), \
                patch.object(first_run, "REQUESTS", Path(directory)), patch.object(first_run, "IDENTITY", Path(directory) / "not-yet-created"):
            root = Path(directory)
            key = "b" * 64
            (root / "launch.key").write_text(key)
            wizard = first_run.Wizard(None)
            def request(lang):
                return make_mocked_request("GET", "/wait?lang=" + lang, headers={
                    "Host": "127.0.0.1:50111", "Cookie": "cc_windows_setup=" + key})
            snapshot = root / "music-progress"
            for lang, progress, hint, failed in [
                ("zh", "正在下载 Music Assistant", "暂时没有新的进度", "安装窗口点「重试」"),
                ("en", "Downloading Music Assistant", "No new progress yet", "select Retry in the installer"),
            ]:
                with self.subTest(lang=lang):
                    snapshot.write_text("download 12500000 132 61")
                    page = (await wizard.page(request(lang))).text
                    for text in (progress, "12.5 MB", "2:12", hint, "3;url=/wait"):
                        self.assertIn(text, page)
                    snapshot.write_text("download 0 218 218 756228121")
                    page = (await wizard.page(request(lang))).text
                    self.assertIn("756.2 MB", page)
                    self.assertIn("Docker", page)
                    self.assertNotIn("（0%）" if lang == "zh" else "(0%)", page)
                    self.assertNotIn(hint, page)
                    snapshot.write_text("download 3100 221 0 756228121")
                    page = (await wizard.page(request(lang))).text
                    self.assertIn("4 kB", page)
                    self.assertIn("&lt;1%", page)
                    snapshot.write_text("download 40600000 297 0 756228121")
                    page = (await wizard.page(request(lang))).text
                    for text in ("40.6 /", "756.2 MB", "5%", "4:57"):
                        self.assertIn(text, page)
                    snapshot.write_text("download 40600000 297 0 0")
                    self.assertNotIn("%）" if lang == "zh" else "%)", (await wizard.page(request(lang))).text)
                    snapshot.write_text("not an event")
                    self.assertIn("3;url=/wait", (await wizard.page(request(lang))).text)
                    (root / "failed").touch()
                    page = (await wizard.page(request(lang))).text
                    self.assertIn(failed, page)
                    self.assertNotIn("3;url=/wait", page)
                    (root / "failed").unlink()
