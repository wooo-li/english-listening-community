"""Inside the offline QEMU guest only. No host paths, network or credentials."""
import json
from pathlib import Path
import secrets
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit
from check_native_service import Catalog, ThreadingHTTPServer, call, ready


def execute(*args):
    return subprocess.check_output(args, text=True, timeout=90).strip()


def main():
    if execute("systemd-detect-virt", "--vm") not in {"qemu", "kvm"} or not Path("/opt/qa/guest").exists():
        raise RuntimeError("Expected a disposable guest")
    state = Path("/root/result.json")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    private = Path("/var/lib/cuckoocue-preview/open.url")
    if not state.exists():
        execute("dpkg", "-i", "/opt/qa/server.deb")
        execute("useradd", "-m", "listener")
        for _ in range(120):
            if private.is_file():
                break
            time.sleep(.5)
        wizard = private.read_text()
        with ThreadingHTTPServer(("127.0.0.1", 0), Catalog) as ma:
            threading.Thread(target=ma.serve_forever, daemon=True).start()
            link = call(wizard+"connect", post={"address": f"127.0.0.1:{ma.server_port}", "separate": "on"}, form=True, code=303)
            callback = parse_qs(urlsplit(link).query)["return_url"][0]
            assert callback == wizard+"callback"
            call(callback+"?code=qa", code=303)
            url = call(wizard, code=303)
            health = ready(url)
            user = dict(username="Preview", password=secrets.token_hex())
            call(url+"auth/setup", post=user, code=201)
            state.write_text(json.dumps(dict(boot=boot, health=health, user=user, url=url)))
            ma.shutdown()
        print("FIRST_BOOT_OK", boot, flush=True)
    else:
        before = json.loads(state.read_text())
        assert before["boot"] != boot
        health = ready(before["url"])
        assert health["instance"] == before["health"]["instance"]
        assert health["version"] == before["health"]["version"]
        call(before["url"]+"auth/login", post=before["user"])
        endpoint = Path("/run/cuckoocue-preview/endpoint.json")
        for _ in range(60):
            if endpoint.exists():
                break
            time.sleep(.5)
        for _ in range(2):
            assert execute("runuser", "-u", "listener", "--", "/usr/lib/cuckoocue-preview/server",
                           "--open-url") == before["url"]
        assert subprocess.call(["runuser", "-u", "listener", "--", "test", "-r", private]) != 0
        print("SECOND_BOOT_OK", boot, health["version"], health["instance"][:12], flush=True)


if __name__ == "__main__":
    main()
