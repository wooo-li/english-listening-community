"""Loopback setup and unattended startup for an existing Music Assistant."""
import http.client
from http.server import HTTPServer
import os
from pathlib import Path
import secrets
import socket
import tempfile
import threading
from zoneinfo import ZoneInfo

import native_host as host
from native_update import supervise


def check_protected(binary):
    """Run as the actual service account, never as the installer."""
    import errno
    try:
        with tempfile.NamedTemporaryFile(dir=binary.parent):
            raise RuntimeError("Writable launcher directory")
    except OSError as exc:
        if exc.errno not in (errno.EROFS, errno.EACCES, errno.EPERM):
            raise
    try:
        fd = os.open(binary, os.O_WRONLY)
    except OSError as exc:
        if exc.errno not in (errno.EROFS, errno.EACCES, errno.EPERM, errno.ETXTBSY):
            raise
    else:
        os.close(fd)
        raise RuntimeError("Writable launcher")


def zone():
    if os.name == "nt":
        from tzlocal import get_localzone_name
        return ZoneInfo(get_localzone_name()).key
    for path in (Path("/etc/timezone"), Path("/etc/localtime")):
        try:
            value = (path.read_text().strip() if path.name == "timezone"
                     else str(path.resolve()).partition("/zoneinfo/")[2])
            if value:
                return ZoneInfo(value).key
        except (OSError, ValueError, KeyError):
            continue
    raise ValueError("Configure the system time zone before installation")


def discover():
    import time
    from zeroconf import ServiceBrowser, ServiceStateChange, Zeroconf, IPVersion
    results = {}
    def found(zeroconf, service_type, name, state_change):
        if state_change is ServiceStateChange.Added and len(results) < 32:
            info = zeroconf.get_service_info(service_type, name, timeout=400)
            if info and info.port:
                for ip in info.parsed_addresses(IPVersion.V4Only):
                    results[name] = (name.removesuffix("." + service_type), f"http://{ip}:{info.port}")
                    break
    try:
        with Zeroconf(ip_version=IPVersion.V4Only) as zc:
            browser = ServiceBrowser(zc, "_mass._tcp.local.", handlers=[found])
            time.sleep(1.5)
            browser.cancel()
    except OSError:
        return []
    return sorted(results.items())


def address():
    # Find the primary route without sending traffic.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
    except OSError:
        pass
    for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
        if not item[4][0].startswith("127."):
            return item[4][0]
    return None


def publish(root, url):
    with tempfile.NamedTemporaryFile("w", dir=root, delete=False) as out:
        out.write(url)
        out.flush()
        os.fsync(out.fileno())
    Path(out.name).replace(root / "open.url")


def serve(root, updates):
    host.serve(root, updates, address)


class Setup(host.Setup):
    platform = "Windows" if os.name == "nt" else "Linux"
    rpc = staticmethod(host.request)
    discover = staticmethod(discover)

    def intro(self):
        return self.tr("连接已有 Music Assistant。布谷铃会在开机时自动启动。",
                       "Connect an existing Music Assistant. CuckooCue starts at boot.")

    def provision(self, root, base, code, family, docker_ma):
        host.install(root, base, code, family, docker_ma, timezone=zone())

    def start(self, root):
        import time
        for _ in range(100):
            try:
                found = host.verified(root)
                if found:
                    return found
            except (OSError, ValueError, http.client.HTTPException):
                pass
            time.sleep(0.4)
        raise RuntimeError("Service startup pending")


def public_endpoint():
    if os.name == "nt":
        return Path(os.environ["ProgramData"]) / "CuckooCue Preview Public" / "endpoint.json"
    return Path("/run/cuckoocue-preview/endpoint.json")


def publish_control(root, url, path):
    import hashlib
    import json
    import re
    identity = json.loads((root / "settings.json").read_text())["identity"]
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}/", url):
        raise ValueError("Unexpected local address")
    host.private_json(path, dict(url=url, instance=hashlib.sha256(identity.encode()).hexdigest()))
    if os.name != "nt":
        path.chmod(0o644)


def reopen(path):
    """Validate the configured endpoint as the desktop user before opening it."""
    import json
    import re
    info = json.loads(path.read_text())
    url = info["url"]
    if (not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}/", url)
            or not re.fullmatch("[0-9a-f]{64}", info["instance"])):
        raise ValueError("Invalid control address")
    health = host.request(url + "health")
    if health.get("status") != "ok" or health.get("instance") != info["instance"]:
        raise ValueError("Wrong instance")
    return url


def run(root, *, installed=False):
    root = Path(root).resolve()
    if os.name == "nt":
        os.environ["CC_SERVICE_STOP"] = str(root / "stop.request")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    host.recover_setup(root)
    if not (root / "config.json").exists():
        if (root / "listening.sqlite3").exists() or (root / "settings.json").exists():
            raise ValueError("Incomplete installation. Inspect existing state.")
        server = HTTPServer(("127.0.0.1", 0), Setup)
        def configure():
            server.root = root
            server.origin = f"http://127.0.0.1:{server.server_port}"
            server.prefix = "/" + secrets.token_urlsafe(32)
            server.pending = None
            server.finished = False
            server.timeout = 1
            publish(root, server.origin + server.prefix + "/")
            with server:
                while not server.finished:
                    server.handle_request()

        threading.Thread(target=configure, daemon=True).start()
        import time
        while (root / "setup.pending").exists() or not (root / "config.json").is_file():
            if os.name == "nt" and (root / "stop.request").exists():
                return
            time.sleep(0.25)

    def open_when_ready():
        import time
        while True:
            try:
                url = host.verified(root)
                if url:
                    publish(root, url)
                    if installed:
                        if host.request(url + "auth/status").get("configured") is not True:
                            time.sleep(1)
                            continue
                        publish_control(root, url, public_endpoint())
                    return
            except (OSError, ValueError, http.client.HTTPException):
                pass
            time.sleep(0.5)

    threading.Thread(target=open_when_ready, daemon=True).start()
    supervise(root, serve)
