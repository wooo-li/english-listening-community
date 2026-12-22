"""Look up the latest public stable release for the standalone control page."""

import asyncio
import re
import time

import aiohttp
from aiohttp import web

from . import __version__
from cuckoocue.channels import select


LATEST_RELEASE = "https://api.github.com/repos/wooo-li/english-listening-community/releases?per_page=100"
STABLE_VERSION = r"(\d+)\.(\d+)\.(\d+)"


def compare_release(installed, latest):
    local = re.fullmatch(STABLE_VERSION + r"(\.dev\d+|a\d+|b\d+|rc\d+)?", installed)
    if not local:
        return "unknown"
    current = tuple(map(int, local.groups()[:3]))
    candidate = re.fullmatch(STABLE_VERSION + r"rc([1-9][0-9]{0,3})", latest)
    if candidate:
        if not local[4] or not local[4].startswith("rc"):
            return "unknown"
        other = tuple(map(int, candidate.groups()))
        here = (*current, int(local[4][2:]))
        return "new" if here < other else "current" if here == other else "ahead"
    stable = tuple(map(int, latest.split(".")))
    if stable[0] > current[0]:
        return "migration"
    if current > stable:
        return "ahead"
    if current < stable or local[4]:
        return "new"
    return "current"


def container_release(data, installed, *, more_pages=False):
    major = installed.split(".")[0]
    status, latest = select(data, major)
    # A public 5.x tag with an incomplete kit must keep the package warning.
    # Only a complete release listing can establish that 5.x hasn't shipped.
    if major != "5" or status != "unpublished" or more_pages or not isinstance(data, list):
        return status, latest
    for item in data:
        if not isinstance(item, dict) or not isinstance(item.get("tag_name"), str):
            return status, latest
        if item.get("draft") is True or item.get("prerelease") is True:
            continue
        if re.fullmatch(r"v5\.\d+\.\d+", item["tag_name"]):
            return status, latest
    return "prerelease", None


def release_handler():
    latest = None
    reason = "offline"
    expires = 0
    checks_completed = 0
    lock = asyncio.Lock()

    async def check(request):
        nonlocal latest, expires, checks_completed, reason
        observed = checks_completed
        async with lock:
            # Concurrent requests share a lookup, including a manual refresh.
            if observed == checks_completed and (request.method == "POST" or time.monotonic() >= expires):
                try:
                    async with request.app["session"].get(
                        LATEST_RELEASE, timeout=aiohttp.ClientTimeout(total=5),
                        headers={"Accept": "application/vnd.github+json"}, allow_redirects=False,
                    ) as response:
                        response.raise_for_status()
                        data = await response.json()
                    reason, latest = container_release(data, __version__, more_pages="next" in response.links)
                    expires = time.monotonic() + 6 * 3600 if latest else 0
                except (aiohttp.ClientError, TimeoutError, ValueError):
                    reason, latest = "offline", None
                    expires = 0
                checks_completed += 1
        return web.json_response({"latest": latest, "status": compare_release(__version__, latest) if latest else reason})

    return check
