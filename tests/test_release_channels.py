import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from tools.pages.render_downloads import render
from cuckoocue.channels import select
from tools.release_v5 import PREVIEW_VERSION


def release(version="3.0.11"):
    tag = "v" + version
    name = f"CuckooCue-Compose-{version}.zip"
    url = f"https://github.com/wooo-li/english-listening-community/releases/download/{tag}/{name}"
    return dict(tag_name=tag, draft=False, prerelease=False,
                assets=[dict(state="uploaded", size=32, name=name, browser_download_url=url)])


class Channels(unittest.TestCase):
    def test_pages_and_offer_agree(self):
        valid = release()
        self.assertEqual(select(valid), ("available", "3.0.11"))
        self.assertEqual(select(valid, "5"), ("migration", None))
        for bad in [release("5.0.0"), release(PREVIEW_VERSION), dict(valid, assets=[]),
                    dict(valid, prerelease=True), dict(valid, draft=True),
                    dict(valid, assets=release("3.0.9")["assets"])]:
            with self.subTest(tag=bad["tag_name"]), TemporaryDirectory() as tmp:
                self.assertIsNone(select(bad)[1])
                with self.assertRaises(ValueError):
                    render(Path(tmp), bad, "https://example.org/")
                self.assertFalse(list(Path(tmp).iterdir()))

    def test_official_worker_cannot_select_native_preview(self):
        from unittest.mock import patch
        from tools import compose_update_worker as worker
        with patch.object(worker, "urlopen") as fetch, self.assertRaises(ValueError):
            worker.published_target("5.0.0")
        fetch.assert_not_called()

    def test_mixed_channels_and_legacy_collision(self):
        from cuckoocue.channels import kit
        def modern(v):
            info = release(v)
            asset = info["assets"][0]
            asset["digest"] = "sha256:" + "a"*64
            for name in ("name", "browser_download_url"):
                asset[name] = asset[name].replace("CuckooCue-Compose-" + v, kit(v))
            return info
        broken = modern("5.0.12")
        broken["assets"].extend(release("5.0.12")["assets"])
        self.assertIsNone(select(broken, "5")[1])
        releases = [broken, release("3.0.10"), modern("5.0.9"), dict(modern("5.0.14"), prerelease=True),
                    dict(modern("5.0.13"), draft=True), modern("5.0.10"), release("3.0.9")]
        for major, version in [("3", "3.0.10"), ("5", "5.0.10")]:
            with self.subTest(major=major), TemporaryDirectory() as tmp:
                self.assertEqual(select(releases, major), ("available", version))
                render(Path(tmp), releases, "https://example.org/", major=major)
                for prefix in ("", "zh"):
                    page = (Path(tmp) / prefix / "install/linux.html").read_text()
                    self.assertIn("/v" + version + "/" + kit(version) + ".zip", page)
                    self.assertNotIn("/v5.0.12/", page)

    def test_compose_zip_marker_after_bridge_is_consistent_on_both_pages(self):
        from cuckoocue.channels import kit
        self.assertEqual(kit("5.1.3"), "CuckooCue-Server-Compose-5.1.3")
        self.assertEqual(kit("5.1.4"), "CuckooCue-Server-Compose-v5.1.4")
        item = release("5.2.0")
        asset = item["assets"][0]
        asset.update(name=kit("5.2.0")+".zip", digest="sha256:"+"b"*64)
        asset["browser_download_url"] = asset["browser_download_url"].replace(
            "CuckooCue-Compose-5.2.0.zip", asset["name"])
        with TemporaryDirectory() as tmp:
            render(Path(tmp), item, "https://example.org/", major="5")
            for prefix in ("", "zh"):
                page = (Path(tmp) / prefix / "install/linux.html").read_text(encoding="utf-8")
                self.assertIn(asset["browser_download_url"], page)

    def test_standalone_worker_uses_same_channel_and_digest(self):
        import hashlib
        import io
        import json
        from unittest.mock import patch
        from zipfile import ZipFile
        from tools import compose_update_worker as worker
        from cuckoocue.channels import kit
        version = "5.0.1"
        name = kit(version)
        target = worker.IMAGE + ":" + version + "@sha256:" + "e" * 64
        buf = io.BytesIO()
        with ZipFile(buf, "w") as archive:
            archive.writestr(name + "/release-image.txt", target)
        data = buf.getvalue()
        info = release(version)
        asset = info["assets"][0]
        asset.update(name=name + ".zip", size=len(data), digest="sha256:" + hashlib.sha256(data).hexdigest())
        asset["browser_download_url"] = asset["browser_download_url"].replace("Cue-Compose-", "Cue-Server-Compose-")
        index = [release("3.8.9"), info, release("5.1.0")]
        self.assertEqual(select(index, "5")[1], version)
        with patch.object(worker, "urlopen", side_effect=[io.BytesIO(json.dumps(index).encode()), io.BytesIO(data)]):
            self.assertEqual(worker.published_target(version, "5"), target)
        with patch.object(worker, "urlopen") as fetch, self.assertRaises(ValueError):
            worker.published_target("3.8.9", "5")
        fetch.assert_not_called()
