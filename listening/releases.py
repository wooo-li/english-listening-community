"""Look up the latest public stable release for the standalone control page."""

import re
import time

from . import __version__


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
    if current > stable:
        return "ahead"
    if current < stable or local[4]:
        return "new"
    return "current"


def container_release(data, installed, *, more_pages=False):
    from cuckoocue.channels import select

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


async def lookup(session):
    import asyncio
    from urllib.error import HTTPError
    from urllib.parse import urlsplit

    import aiohttp
    from cuckoocue import update_network as network

    # Keep proxy selection scoped to this one public URL. Never change the MA session.
    for attempt in range(1, network.ATTEMPTS + 1):
        try:
            proxy = await asyncio.to_thread(network.proxy_for, urlsplit(LATEST_RELEASE).hostname)
            async with session.get(LATEST_RELEASE, timeout=aiohttp.ClientTimeout(total=5),
                                   headers={"Accept": "application/vnd.github+json"},
                                   proxy=proxy, allow_redirects=False) as response:
                if response.status != 200:
                    raise HTTPError("", response.status, "Release check failed", {}, None)
                return await response.json(), "next" in response.links
        except (aiohttp.ClientError, OSError) as exc:
            if isinstance(exc, aiohttp.ClientSSLError):
                reason, transient = "certificate", False
            elif isinstance(exc, aiohttp.ClientHttpProxyError):
                reason, transient = "proxy", False
            elif isinstance(exc, aiohttp.ClientConnectorDNSError):
                reason, transient = "dns", True
            elif isinstance(exc, aiohttp.ClientProxyConnectionError):
                reason, transient = "proxy", True
            else:
                reason, transient = network.classify(exc) or ("network", isinstance(
                    exc, (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError)))
            if not transient or attempt == network.ATTEMPTS:
                raise network.UpdateError("release", reason, attempt) from None
            await asyncio.sleep(attempt)


def release_handler():
    import asyncio
    import aiohttp
    from cuckoocue import update_network as network
    from aiohttp import web

    latest = None
    reason = "offline"
    problem = None
    expires = 0
    checks_completed = 0
    lock = asyncio.Lock()

    async def check(request):
        nonlocal latest, expires, checks_completed, reason, problem
        observed = checks_completed
        async with lock:
            # Concurrent requests share a lookup, including a manual refresh.
            if observed == checks_completed and (request.method == "POST" or time.monotonic() >= expires):
                problem = None
                try:
                    data, more = await lookup(request.app["session"])
                    reason, latest = container_release(data, __version__, more_pages=more)
                    expires = time.monotonic() + 6 * 3600 if latest else 0
                except network.UpdateError as exc:
                    reason, latest, expires, problem = "offline", None, 0, exc.detail
                except (aiohttp.ClientError, TimeoutError, ValueError):
                    reason, latest = "offline", None
                    expires = 0
                checks_completed += 1
        return web.json_response({**({"network": problem} if problem else {}), "latest": latest, "status": compare_release(__version__, latest) if latest else reason})

    return check
