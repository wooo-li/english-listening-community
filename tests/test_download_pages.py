import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]


class Links(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.urls = []
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.urls.append(dict(attrs)["href"])


class DownloadPagesTest(unittest.TestCase):
    def test_build_site_for_partial_future_release(self):
        tag = "v12.3.4"
        names = ["CuckooCue-Speaker-Setup-12.3.4-Windows-x64.exe", "CuckooCue-Mac-12.3.4.zip",
                 "CuckooCue-NAS.compose.yaml", "CuckooCue-Compose-12.3.4.zip"]
        base = f"https://github.com/wooo-li/english-listening-community/releases/download/{tag}/"
        assets = [{"name": name, "browser_download_url": base + name, "size": 15400, "state": "uploaded"}
                  for name in names]
        pending = "CuckooCue-Setup-12.3.4-Windows-preview.exe"
        assets.append({"name": pending, "state": "starter", "size": 0})
        with tempfile.TemporaryDirectory() as temp:
            release = Path(temp, "release.json")
            release.write_text(json.dumps({"tag_name": tag, "draft": False, "prerelease": False, "assets": assets}))
            out = Path(temp, "site")
            subprocess.run([sys.executable, str(ROOT / "tools/build_pages.py"), str(out),
                            "--release-json", str(release)], check=True)
            for prefix in ["", "zh"]:
                install = out / prefix / "install"
                self.assertIn("install/", Links(out / prefix / "index.html").urls)
                for filename, asset in zip(["index.html", "mac.html", "nas.html", "linux.html"], names):
                    urls = Links(install / filename).urls
                    self.assertEqual({url for url in urls if "/releases/download/" in url}, {base + asset})
                self.assertEqual(Links(install / "mac.html").urls.count(base + names[1]), 2)
                linux = Links(install / "linux.html").urls
                self.assertTrue(any("/blob/v12.3.4/docs/installation" in url and "#" in url for url in linux))
                readme = "README.zh-CN.md" if prefix else "README.md"
                path = ("zh/" if prefix else "") + "install/"
                self.assertIn("https://wooo-li.github.io/english-listening-community/" + path + ")",
                              (ROOT / readme).read_text())
