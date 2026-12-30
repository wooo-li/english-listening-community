"""Exercise only a fresh, isolated preview in a disposable CI guest."""
from contextlib import closing, ExitStack
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from urllib.parse import urlencode, urlsplit, parse_qs


class Catalog(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_json(dict(server_id="test", server_version="2.10.9"))

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if data.get("command") == "auth/token/create":
            self.send_json("fixture")
        else:
            self.send_json([])

    def send_json(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


def call(url, *, post=None, form=False, code=200):
    parts = urlsplit(url)
    assert parts.scheme == "http" and parts.hostname == "127.0.0.1"
    headers = {"Origin": "http://" + parts.netloc, "X-Requested-With": "EnglishListening"}
    body = None
    if post is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        body = urlencode(post) if form else json.dumps(post)
    with closing(http.client.HTTPConnection("127.0.0.1", parts.port, timeout=55)) as conn:
        conn.request("GET" if body is None else "POST", parts.path + ("?" + parts.query if parts.query else ""),
                     body, headers)
        response = conn.getresponse()
        assert response.status == code, (response.status, code)
        return response.getheader("Location") if code == 303 else response.read()


def ready(url):
    for _ in range(100):
        try:
            data = json.loads(call(url + "health"))
            if data.get("status") == "ok" and data["instance"]:
                if int(data["version"].split(".")[1]) >= 2:
                    if data.get("audio_engine") is not True or not data.get("audio_runtime"):
                        raise RuntimeError("Native audio engine unavailable after installation")
                return data
        except (OSError, AssertionError, http.client.HTTPException):
            pass
        time.sleep(.5)
    raise RuntimeError("Preview not ready")


def main(path, package, candidate=None):
    if (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or not package.is_file()):
        raise RuntimeError("Use a disposable GitHub-hosted preview runner")
    windows_name = "CuckooCueServerRC" if candidate else "CuckooCuePreview"
    linux_name = "cuckoocue-server-rc" if candidate else "cuckoocue-preview"
    wizard = path.read_text().strip()
    assert len(urlsplit(wizard).path) == 45
    with ThreadingHTTPServer(("127.0.0.1", 0), Catalog) as ma, ExitStack() as stack:
        thread = threading.Thread(target=ma.serve_forever)
        thread.start()
        stack.callback(thread.join)
        stack.callback(ma.shutdown)
        link = call(wizard + "connect", post={"address": f"127.0.0.1:{ma.server_port}", "separate": "on"}, form=True, code=303)
        callback = parse_qs(urlsplit(link).query)["return_url"][0]
        assert callback == wizard + "callback"
        call(callback + "?code=temporary", code=303)
        control = call(wizard, code=303)
        before = ready(control)
        if candidate:
            assert before["version"] == candidate
        account = {"username": "Preview", "password": secrets.token_hex(16)}
        call(control + "auth/setup", post=account, code=201)
        restart = (["powershell.exe", "-NoProfile", "-Command", f"Restart-Service {windows_name}"]
                   if sys.platform == "win32" else ["systemctl", "restart", linux_name])
        subprocess.run(restart, check=True, timeout=90)
        after = ready(control)
        assert (before["instance"], before["version"]) == (after["instance"], after["version"])
        call(control + "auth/login", post=account)
        print("Verified onboarding, household login and same native instance across service restart")
        if sys.platform == "win32":
            reinstall = [str(package.resolve()), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
        else:
            # A failed main process must recover without an interactive desktop.
            unit = linux_name + ".service"
            def pid():
                return int(subprocess.check_output(["systemctl", "show", "-p", "MainPID", "--value", unit]))
            old_pid = pid()
            assert old_pid > 1
            subprocess.run(["systemctl", "kill", "--kill-whom=main", "--signal=SIGKILL", unit], check=True)
            for _ in range(90):
                if pid() not in (0, old_pid):
                    break
                time.sleep(.5)
            else:
                raise RuntimeError("No automatic restart after crash")
            assert ready(control)["instance"] == before["instance"]
            reinstall = ["dpkg", "-i", str(package.resolve())]
        subprocess.run(reinstall, check=True, timeout=150)
        recovered = ready(control)
        assert (before["instance"], before["version"]) == (recovered["instance"], recovered["version"])
        call(control + "auth/login", post=account)
        print("Verified same household account and instance after package reinstall")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
