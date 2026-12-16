"""Public stable channel. Native previews require a separate signed manifest."""
import re

STABLE_MAJOR = "3"
PREVIEW_VERSION = "5.0.0.dev1"


def select(release, installed_major=STABLE_MAJOR):
    if not isinstance(release, dict) or release.get("draft") is not False or release.get("prerelease") is not False:
        return "unpublished", None
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not re.fullmatch(r"v\d{1,6}\.\d{1,6}\.\d{1,6}", tag):
        return "unpublished", None
    version = tag[1:]
    if version.split(".")[0] != installed_major or installed_major != STABLE_MAJOR:
        return "migration", None
    name = f"CuckooCue-Compose-{version}.zip"
    url = f"https://github.com/wooo-li/english-listening-community/releases/download/{tag}/{name}"
    assets = release.get("assets")
    if not isinstance(assets, list) or not any(
        isinstance(a, dict) and a.get("state") == "uploaded" and a.get("name") == name
        and a.get("browser_download_url") == url and type(a.get("size")) is int and a["size"] > 0
        for a in assets
    ):
        return "unpublished", None
    return "available", version
