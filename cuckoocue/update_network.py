"""Network policy for public update files only. No MA traffic or installation retries."""
from contextlib import closing
from contextvars import ContextVar
import base64
import errno
import http.client
import logging
import os
import socket
import ssl
import time
from urllib import request
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit

ATTEMPTS = 3
STAGES = ("release", "kit", "notice", "program", "image")
REASONS = ("timeout", "dns", "network", "proxy", "certificate", "http", "interrupted")
observer = ContextVar("update_network_observer", default=None)
LOG = logging.getLogger("cuckoocue.update")


def compose_kit(version):
    """Shared by the standalone worker and release catalog.

    Older NAS versions select the newest tag with their exact ZIP name.
    Leave 5.1.3 discoverable as the last compatible hop even after 5.2.
    """
    if not version.startswith("5."):
        return f"CuckooCue-Compose-{version}"
    marker = "v" if tuple(map(int, version.split("."))) > (5, 1, 3) else ""
    return f"CuckooCue-Server-Compose-{marker}{version}"


class UpdateError(OSError):
    """Never propagate a URL, response body or proxy credentials to the control page."""
    def __init__(self, stage, reason, attempts):
        self.detail = dict(stage=stage, reason=reason, attempts=attempts)
        super().__init__(stage, reason, attempts)


def valid(detail):
    return (isinstance(detail, dict) and set(detail) == {"stage", "reason", "attempts"}
            and detail["stage"] in STAGES and detail["reason"] in REASONS
            and type(detail["attempts"]) is int and 1 <= detail["attempts"] <= ATTEMPTS)


def proxy_for(host):
    """Use the service account's static system proxy or environment. Respect bypasses."""
    proxies = request.getproxies()
    value = os.environ.get("CC_UPDATE_PROXY") or proxies.get("https") or proxies.get("all")
    if not value or request.proxy_bypass(host):
        return None
    try:
        value = value if "://" in value else "http://" + value
        parsed = urlsplit(value)
        if (parsed.scheme != "http" or not parsed.hostname or parsed.port == 0
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment
                or any(c.isspace() for c in value)):
            raise ValueError
        return value
    except ValueError:
        raise ConnectionError("Invalid update proxy") from None


def classify(exc):
    if isinstance(exc, HTTPError):
        exc.close()
        if exc.code == 407:
            return "proxy", False
        return "http", exc.code in (408, 429, 500, 502, 503, 504)
    if isinstance(exc, URLError):
        exc = exc.reason
    if isinstance(exc, (ssl.SSLEOFError, ssl.SSLZeroReturnError)):
        return "interrupted", True
    if isinstance(exc, ssl.SSLError):
        return "certificate", False
    if isinstance(exc, socket.gaierror):
        return "dns", True
    if isinstance(exc, TimeoutError):
        return "timeout", True
    if isinstance(exc, http.client.IncompleteRead):
        return "interrupted", True
    if isinstance(exc, OSError) and ("Tunnel connection failed" in str(exc)
                                   or str(exc) == "Invalid update proxy"):
        return "proxy", False
    if isinstance(exc, (ConnectionError, http.client.BadStatusLine)) or getattr(exc, "errno", None) in (
            errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN, errno.ETIMEDOUT):
        return "network", True
    return None


def retry(stage, operation):
    """Only wrap a repeatable read or a digest-pinned Docker pull."""
    report = observer.get()
    for number in range(1, ATTEMPTS + 1):
        try:
            result = operation()
        except (OSError, http.client.HTTPException) as exc:
            if isinstance(exc, UpdateError):
                failure = (exc.detail["reason"], False)
            else:
                failure = classify(exc)
            if failure is None:
                if number > 1 and report:
                    report(None)
                raise
            reason, transient = failure
            LOG.warning("update.network stage=%s reason=%s attempt=%d", stage, reason, number)
            error = UpdateError(stage, reason, number)
            if report:
                report(error.detail)
            if not transient or number == ATTEMPTS:
                raise error from None
            time.sleep(number)
        except Exception:
            if number > 1 and report:
                report(None)
            raise
        else:
            if number > 1 and report:
                report(None)
            return result


def connection(host):
    proxy = proxy_for(host)
    if not proxy:
        return http.client.HTTPSConnection(host, timeout=15)
    p = urlsplit(proxy)
    headers = {}
    if p.username is not None:
        auth = (unquote(p.username) + ":" + unquote(p.password or "")).encode()
        headers["Proxy-Authorization"] = "Basic " + base64.b64encode(auth).decode("ascii")
    conn = http.client.HTTPSConnection(p.hostname, p.port or 80, timeout=15)
    conn.set_tunnel(host, 443, headers=headers)
    return conn


def _copy(response, out, maximum, progress, *, exact):
    if response.status != 200:
        raise HTTPError("", response.status, "Update unavailable", {}, None)
    count = 0
    while block := response.read(min(128 * 1024, maximum - count + 1)):
        count += len(block)
        if count > maximum:
            raise ValueError("Oversized update resource")
        out.write(block)
        if progress:
            progress(count, maximum)
    if (exact and count < maximum) or getattr(response, "length", None):
        raise http.client.IncompleteRead(b"")
    return count


def release_download(url, out, size, progress, *, exact=True):
    """Use the existing HTTPS redirect allowlist and proxy policy, including on retries."""
    def read():
        out.seek(0)
        out.truncate()
        req = request.Request(url, headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache"})
        with urlopen(req, timeout=30) as response:
            return _copy(response, out, size, progress, exact=exact)
    return retry("program", read)


def download(host, path, out, maximum, progress=None):
    """A retry always starts at byte zero. Keep signature and hash checks outside."""
    binary = path.endswith(".bin")
    def read():
        out.seek(0)
        out.truncate()
        with closing(connection(host)) as conn:
            conn.request("GET", path, headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache"})
            response = conn.getresponse()
            return _copy(response, out, maximum, progress, exact=binary)
    return retry("program" if binary else "notice", read)


def image_failure(message):
    """Only Docker transport errors are safe to retry. Never log daemon output."""
    text = str(message).lower()
    if "407 proxy" in text or "proxy authentication" in text:
        raise UpdateError("image", "proxy", 1)
    if "certificate" in text or "x509" in text:
        raise UpdateError("image", "certificate", 1)
    if "timeout" in text or "timed out" in text or "deadline exceeded" in text:
        raise TimeoutError
    if "no such host" in text or "temporary failure in name resolution" in text:
        raise socket.gaierror
    if any(word in text for word in ("connection reset", "connection refused", "unexpected eof",
                                     "network is unreachable", "bad gateway", "service unavailable",
                                     "too many requests", "502 ", "503 ", "504 ")):
        raise ConnectionError


class _ReleaseRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        if parsed.scheme != "https" or parsed.netloc not in (
            "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"):
            raise ValueError("Unexpected release redirect")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected:
            redirected.remove_header("Proxy-Authorization")
        return redirected


class _UpdateProxy(request.ProxyHandler):
    # Evaluate bypass rules again on the GitHub asset redirect.
    def __init__(self):
        super().__init__({"https": "unused"})

    def proxy_open(self, req, unused, type_):
        proxy = proxy_for(urlsplit(req.full_url).hostname)
        if proxy:
            return super().proxy_open(req, proxy, type_)


def urlopen(url, timeout):
    return request.build_opener(_UpdateProxy(), _ReleaseRedirect()).open(url, timeout=timeout)
