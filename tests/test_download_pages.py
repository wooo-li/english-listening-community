import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser

from tools.pages.render_downloads import platform_choices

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
                 "CuckooCue-NAS-Web-Updates.compose.yaml", "CuckooCue-Compose-12.3.4.zip"]
        base = f"https://github.com/wooo-li/english-listening-community/releases/download/{tag}/"
        assets = [{"name": name, "browser_download_url": base + name, "size": 15400, "state": "uploaded"}
                  for name in names]
        manual = "CuckooCue-NAS.compose.yaml"
        assets.append({"name": manual, "browser_download_url": base + manual, "size": 611, "state": "uploaded"})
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
                for filename, roles in [("index.html", ["speaker"]), ("mac.html", ["brand", "speaker"]),
                                        ("linux.html", ["brand", "speaker"]), ("nas.html", ["brand"])]:
                    html = (install / filename).read_text()
                    self.assertEqual(html.count('class="choice"'), len(roles))
                    for role in set(roles):
                        self.assertEqual(html.count(f'class="glyph {role}-glyph"'), roles.count(role))
                linux = Links(install / "linux.html").urls
                report = "linux-speaker-installer.zh-CN.md" if prefix else "linux-speaker-installer.md"
                self.assertIn("https://github.com/wooo-li/english-listening-community/blob/main/validation/" + report, linux)
                self.assertIn("install/linux.html", Links(out / prefix / "index.html").urls)
                self.assertTrue(any("/blob/v12.3.4/docs/installation" in url and "#" in url for url in linux))
                readme = "README.zh-CN.md" if prefix else "README.md"
                path = ("zh/" if prefix else "") + "install/"
                self.assertIn("https://wooo-li.github.io/english-listening-community/" + path + ")",
                              (ROOT / readme).read_text())

    def test_linux_speaker_packages_match_release_and_cpu(self):
        catalog = json.loads((ROOT / "tools/pages/downloads.json").read_text())["Linux"]
        for language in ("zh", "en"):
            for arches in (("amd64",), ("arm64",), ("amd64", "arm64")):
                with self.subTest(language=language, arches=arches):
                    names = [f"english-listening-receiver_12.3.4_{arch}.deb" for arch in arches]
                    stale = "english-listening-receiver_12.3.3_amd64.deb"
                    assets = {name: {"browser_download_url": "/" + name, "size": 15360}
                              for name in [*names, stale]}
                    html = platform_choices(catalog, assets, "12.3.4", language, "/guide")
                    for name in names:
                        self.assertIn(f'href="/{name}"', html)
                    self.assertNotIn(stale, html)
                    self.assertNotIn('href="/guide#', html)
