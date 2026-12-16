"""Assemble GitHub Pages and check the links against the files readers will get."""
import argparse
import json
from html.parser import HTMLParser
from pathlib import Path
import shutil
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pages.render_downloads import render

ROOT = Path(__file__).resolve().parents[1]
SITE_URL = "https://wooo-li.github.io/english-listening-community/"
REPO_FILES = "https://github.com/wooo-li/english-listening-community/blob/main/"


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


def build(destination, release):
    shutil.copytree(ROOT / "site", destination)
    assets = destination / "assets"
    assets.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "listening/static/icons/favicon.svg", assets / "favicon.svg")
    for lang, source in (("en", "en/mobile-plans.png"), ("zh", "mobile-plans.png")):
        shutil.copyfile(ROOT / "docs/assets/user-guide" / source, assets / f"{lang}-plans.png")

    render(destination, release, SITE_URL)
    pages = {path: Page(path) for path in destination.rglob("*.html")}
    for path, page in pages.items():
        relative = path.relative_to(destination).as_posix()
        for link in page.links:
            url, fragment = urldefrag(urljoin(SITE_URL + relative, link))
            url = url.split("?", 1)[0]
            if url.startswith(REPO_FILES):
                target = ROOT / unquote(url.removeprefix(REPO_FILES))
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
