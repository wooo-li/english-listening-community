from pathlib import Path
import re
import tempfile
import unittest

from tools.pages.render_downloads import REPO, render


class DownloadMatrix(unittest.TestCase):
    def test_only_supplied_assets_in_both_languages(self):
        base = f"{REPO}/releases/download/v5.0.0/"
        servers = {
            "index": ["CuckooCue-Server-5.0.0-Windows-x64.exe"],
            "mac": ["CuckooCue-Server-5.0.0-Mac-arm64.dmg"],
            "linux": ["cuckoocue-server_5.0.0_amd64.deb", "cuckoocue-server_5.0.0_arm64.deb",
                      "CuckooCue-Server-Compose-5.0.0.zip"],
            "nas": ["CuckooCue-NAS-Web-Updates.compose.yaml"],
        }
        options = {"index": ["CuckooCue-Speaker-Setup-5.0.0-Windows-x64.exe"],
                   "linux": ["english-listening-receiver_5.0.0_amd64.deb",
                             "english-listening-receiver_5.0.0_arm64.deb"]}
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for include in (True, False):
            matrix = {k: v + (options.get(k, []) if include else []) for k, v in servers.items()}
            names = [n for row in matrix.values() for n in row] + ["CuckooCue-Mac-5.0.0.zip"]
            assets = [dict(state="uploaded", size=1024, digest="sha256:"+"b"*64, name=n, browser_download_url=base+n) for n in names]
            release = dict(tag_name="v5.0.0", draft=False, prerelease=False, assets=assets)
            render(root, release, "https://example.org/", major="5")
            for prefix, suffix in (("", ""), ("zh/", ".zh-CN")):
                for page, files in matrix.items():
                    text = (root / prefix / "install" / f"{page}.html").read_text(encoding="utf-8")
                    self.assertCountEqual(re.findall(r'class="choice" href="([^"]+)"', text),
                                          [base+n for n in files])
                    self.assertIn(f"/blob/v5.0.0/docs/installation-v5{suffix}.md", text)
                    self.assertNotIn("blob/main/validation", text)
            with self.assertRaises(ValueError):
                render(root, release, "https://example.org/")
            with self.assertRaises(ValueError):
                render(root, dict(release, prerelease=True), "https://example.org/", major="5")
