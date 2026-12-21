"""Look up the latest public stable release for the standalone control page."""

import asyncio
import re
import time

import aiohttp
from aiohttp import web

from . import __version__


LATEST_RELEASE = "https://api.github.com/repos/wooo-li/english-listening-community/releases/latest"
STABLE_VERSION = r"(\d+)\.(\d+)\.(\d+)"


def compare_release(installed, latest):
    local = re.fullmatch(STABLE_VERSION + r"(\.dev\d+|a\d+|b\d+|rc\d+)?", installed)
    if not local:
        return "unknown"
    current = tuple(map(int, local.groups()[:3]))
    stable = tuple(map(int, latest.split(".")))
    if stable[0] > current[0]:
        return "migration"
    if current > stable:
        return "ahead"
    if current < stable or local[4]:
        return "new"
    return "current"


def release_handler():
    latest = None
    expires = 0
    checks_completed = 0
    lock = asyncio.Lock()

    async def check(request):
        nonlocal latest, expires, checks_completed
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
                    if not isinstance(data, dict) or data.get("draft") is not False or data.get("prerelease") is not False:
                        raise ValueError("Expected a published stable release")
                    match = re.fullmatch("v" + STABLE_VERSION, str(data.get("tag_name", "")))
                    if not match:
                        raise ValueError("Unrecognized release tag")
                    latest = ".".join(match.groups())
                    expires = time.monotonic() + 6 * 3600
                except (aiohttp.ClientError, TimeoutError, ValueError):
                    latest = None
                    expires = 0
                checks_completed += 1
        return web.json_response({"latest": latest, "status": compare_release(__version__, latest) if latest else "offline"})

    return check
