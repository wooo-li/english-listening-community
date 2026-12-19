"""Public stable channel. Native previews require a separate signed manifest."""
import re

STABLE_MAJOR = "3"


def kit(version):
    return f"CuckooCue-{'Server-' if version.startswith('5.') else ''}Compose-{version}"


def newest(releases, major=STABLE_MAJOR):
    """Pick a complete release within one maintenance line, irrespective of Latest."""
    if not isinstance(releases, list):
        return releases
    candidates = {}
    for release in releases:
        status, version = select(release, major)
        if status == "available":
            candidates[tuple(map(int, version.split(".")))] = release
    return candidates[max(candidates)] if candidates else None


def select(release, installed_major=STABLE_MAJOR):
    if isinstance(release, list):
        release = newest(release, installed_major)
    if not isinstance(release, dict) or release.get("draft") is not False or release.get("prerelease") is not False:
        return "unpublished", None
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not re.fullmatch(r"v\d{1,6}\.\d{1,6}\.\d{1,6}", tag):
        return "unpublished", None
    version = tag[1:]
    if version.split(".")[0] != installed_major or installed_major not in {"3", "5"}:
        return "migration", None
    name = kit(version) + ".zip"
    url = f"https://github.com/wooo-li/english-listening-community/releases/download/{tag}/{name}"
    assets = release.get("assets")
    if not isinstance(assets, list):
        return "unpublished", None
    matching = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
    if len(matching) != 1:
        return "unpublished", None
    asset = matching[0]
    if (asset.get("state") != "uploaded" or asset.get("browser_download_url") != url
            or type(asset.get("size")) is not int or asset["size"] <= 0):
        return "unpublished", None
    if installed_major == "5":
        if (asset["size"] > 2_000_000 or not re.fullmatch("sha256:[a-f0-9]{64}", str(asset.get("digest")))
                or any(isinstance(a, dict) and str(a.get("name")).startswith("CuckooCue-Compose-") for a in assets)):
            return "unpublished", None
    return "available", version
