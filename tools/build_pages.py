"""Assemble GitHub Pages and check the links against the files readers will get."""
import argparse
import json
from html.parser import HTMLParser
from pathlib import Path
import shutil
import os
import re
import subprocess
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.pages.render_downloads import render
from tools.release_gate_v5 import MANIFEST, VERSION, check, verify_assets, verify_release

ROOT = Path(__file__).resolve().parents[1]
SITE_URL = "https://wooo-li.github.io/english-listening-community/"
REPO_FILES = "https://github.com/wooo-li/english-listening-community/blob/main/"


# While the next build is in review, Pages must still validate the published
# version. Advance this pin when preparing the next release line.
PUBLISHED_STABLE = "5.0.1"


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.links = []
        self.ids = set()
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if value and key in {"href", "src"}:
                self.links.append(value)
            if value and key == "id":
                self.ids.add(value)


def site_release(releases, rehearsal=None):
    rows = releases if isinstance(releases, list) else [releases]
    stable = [r for r in rows if r.get("draft") is False and r.get("prerelease") is False
              and re.fullmatch(r"v5[.][0-9]+[.][0-9]+", str(r.get("tag_name")))]
    if not stable:
        check(rehearsal is None and not os.getenv("V5_UPDATE_KEY_SHA256"), "Missing stable 5.x release")
        return releases, "3"
    # Do not silently select an older version if the newest one is incomplete.
    latest = max(stable, key=lambda r: tuple(map(int, r["tag_name"][1:].split("."))))
    tag = latest["tag_name"]
    version = tag[1:]
    check(version == VERSION or (rehearsal is None and version == PUBLISHED_STABLE),
          "Unexpected 5.x version")
    if rehearsal is not None:
        check(rehearsal["mode"] == "rehearsal", "Not a rehearsal")
        verify_assets(latest, rehearsal)
    else:
        trust = os.getenv("V5_UPDATE_KEY_SHA256")
        check(trust and re.fullmatch("[0-9a-f]{64}", trust), "Stable update key has not been approved")
        asset, = [a for a in latest["assets"] if a["name"] == MANIFEST]
        check(type(asset["id"]) is int and 0 < asset["size"] <= 65536, "Invalid manifest metadata")
        repo = "repos/wooo-li/english-listening-community"
        commit = json.loads(subprocess.check_output(["gh", "api", repo + "/commits/" + tag]))
        raw = subprocess.check_output(["gh", "api", "-H", "Accept: application/octet-stream",
                                       repo + "/releases/assets/" + str(asset["id"])])
        verify_release(latest, raw, commit["sha"], commit["commit"]["tree"]["sha"], trust, version=version)
    return latest, "5"


def native_intro(path, zh, tag):
    text = path.read_text(encoding="utf-8")
    start, end = "<!-- installation -->", "<!-- /installation -->"
    migration = f'https://github.com/wooo-li/english-listening-community/blob/{tag}/docs/migration{".zh-CN" if zh else ""}.md'
    intro = (f'<p>已有 3.x 家庭？请保留原安装，先看<a href="{migration}">迁移指南</a>。</p>'
             '<ol><li>第一次安装，请先准备好 Music Assistant。家里只需一台布谷铃服务器。</li>'
             '<li>在 Windows、Apple 芯片 Mac 或 Ubuntu 上安装 CuckooCue Server，按向导连接音乐服务。'
             '使用 NAS 时，把部署文件导入容器管理器，再打开主机的 19098 端口。</li>'
             '<li>创建家庭账号，选择播放列表和音箱，设好每周安排。其他家人直接打开共享的控制页即可。</li></ol>'
             if zh else
             f'<p>Already on 3.x? Keep your installation and read the <a href="{migration}">migration guide</a>.</p>'
             '<ol><li>Set up Music Assistant first. You only need one CuckooCue server per household.</li>'
             '<li>Install CuckooCue Server on Windows, an Apple silicon Mac or Ubuntu and connect to Music Assistant. '
             'On a NAS, import the deployment file in your container manager and open port 19098 on the host.</li>'
             '<li>Create a household account, choose a playlist and speaker, and set your weekly schedule. '
             'Other family members can open the shared control page.</li></ol>')
    check(text.count(start) == text.count(end) == 1, "Missing homepage installation section")
    text = text.split(start)[0] + intro + text.split(end)[1]
    path.write_text(text.replace("/blob/main/docs/installation", f"/blob/{tag}/docs/installation-v5"),
                    encoding="utf-8")


def build(destination, release, *, rehearsal=None):
    release, major = site_release(release, rehearsal)
    shutil.copytree(ROOT / "site", destination)
    assets = destination / "assets"
    assets.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "listening/static/icons/favicon.svg", assets / "favicon.svg")
    for lang, source in (("en", "en/mobile-plans.png"), ("zh", "mobile-plans.png")):
        shutil.copyfile(ROOT / "docs/assets/user-guide" / source, assets / f"{lang}-plans.png")

    if major == "5":
        native_intro(destination / "index.html", False, release["tag_name"])
        native_intro(destination / "zh/index.html", True, release["tag_name"])
    render(destination, release, SITE_URL, major=major)
    pages = {path: Page(path) for path in destination.rglob("*.html")}
    if major == "5":
        expected = {a["browser_download_url"] for a in release["assets"]
                    if a["name"].endswith((".exe", ".dmg", ".deb", ".zip", "Web-Updates.compose.yaml"))}
        for prefix in ("", "zh"):
            directory = destination / prefix / "install"
            links = [url for path, page in pages.items() if path.parent == directory
                     for url in page.links if "/releases/download/" in url]
            check(len(expected) == len(links) and set(links) == expected
                  and sum(p.parent == directory for p in pages) == 4, "Incomplete 5.x download pages")
    # Validate the staged tag's guides before they are publicly reachable.
    tag_files = REPO_FILES.replace("/main/", "/" + release["tag_name"] + "/") if major == "5" else ""
    for path, page in pages.items():
        relative = path.relative_to(destination).as_posix()
        for link in page.links:
            url, fragment = urldefrag(urljoin(SITE_URL + relative, link))
            url = url.split("?", 1)[0]
            if url.startswith(REPO_FILES):
                target = ROOT / unquote(url.removeprefix(REPO_FILES))
            elif major == "5" and url.startswith(tag_files):
                target = ROOT / unquote(url.removeprefix(tag_files))
            elif url.startswith(SITE_URL):
                target = destination / unquote(url.removeprefix(SITE_URL))
                if target.is_dir():
                    target = target / "index.html"
                if fragment and target in pages and unquote(fragment) not in pages[target].ids:
                    raise ValueError(f"{relative}: missing anchor in {link}")
            elif not urlsplit(link).netloc and url.startswith("https://wooo-li.github.io/"):
                raise ValueError(f"{relative}: link outside the project site: {link}")
            else:
                continue
            if not target.is_file():
                raise ValueError(f"{relative}: missing file for {link}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new directory for the checked site")
    parser.add_argument("--release-json", required=True, type=Path, help="GitHub releases/latest response")
    args = parser.parse_args()
    build(args.destination, json.loads(args.release_json.read_text(encoding="utf-8")))
