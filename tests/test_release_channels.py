import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from tools.pages.render_downloads import render
from cuckoocue.channels import select, PREVIEW_VERSION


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
