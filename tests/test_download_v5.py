from pathlib import Path
import re
import tempfile
import unittest

from tools.pages.render_downloads import REPO, render
from tools.release_v5 import VERSION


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
                    self.assertNotIn("upgrade-from-5.0", text)
                    warning = "已有 3.x 家庭" if prefix else "Already on 3.x?"
                    guide = f"/blob/v5.0.0/docs/migration{suffix}.md"
                    self.assertLess(text.index(warning), text.index(guide))
                    self.assertLess(text.index(guide), text.index('class="choice"'))
            with self.assertRaises(ValueError):
                render(root, release, "https://example.org/")
            with self.assertRaises(ValueError):
                render(root, dict(release, prerelease=True), "https://example.org/", major="5")

    def test_legacy_upgrade_links_reach_a_warning_in_the_target_tag(self):
        root = Path(__file__).resolve().parents[1]
        for zh in (False, True):
            name = "installation.zh-CN.md" if zh else "installation.md"
            heading = "## 数据保存与升级" if zh else "## Persistence and upgrades"
            legacy = (root / "docs" / name).read_text(encoding="utf-8")
            warning = legacy.split(heading + "\n\n")[1].split("\n")[0]
            for token in ("3.x", "5.x", "installation-v5", "请勿" if zh else "do not"):
                self.assertIn(token, warning)
            self.assertNotIn("github.io/english-listening-community/install/", legacy)
            self.assertNotIn("github.io/english-listening-community/zh/install/", legacy)
            guide = (root / "docs" / name.replace("installation", "installation-v5")).read_text(encoding="utf-8")
            for token in ("## 更新与恢复" if zh else "## Updates and recovery", "CuckooCue Server",
                          "/var/lib/cuckoocue-server`", "_v5_updates", "3.x", "5.x",
                          "./data/v5/config.json", "CuckooCueServer", "org.cuckoocue.server.plist",
                          "cuckoocue-server.service", "english-listening-receiver.service"):
                self.assertIn(token, guide)

    def test_legacy_bridge_to_release_notes_and_bilingual_guides(self):
        root = Path(__file__).resolve().parents[1]
        notes = (root / f"docs/release-notes/{VERSION}.md").read_text(encoding="utf-8")
        for suffix, manual, heading in (("", "USER_GUIDE.en.md", "3.x data migration"),
                                        (".zh-CN", "USER_GUIDE.md", "3.x 数据迁移")):
            self.assertIn(f"### {heading}", notes)
            self.assertIn(f"/blob/v{VERSION}/docs/migration{suffix}.md", notes)
            for path in (root / f"README{suffix}.md", root / "docs" / manual):
                text = path.read_text(encoding="utf-8")
                for name in ("installation-v5", "migration"):
                    self.assertIn(f"{name}{suffix}.md", text)
