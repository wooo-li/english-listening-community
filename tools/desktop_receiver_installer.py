"""Double-click receiver setup for a Windows or Linux desktop."""
import contextlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
import webbrowser

from desktop_receiver import DesktopInstall
from mac_receiver_wizard import ReceiverWizard
from receiver_http import WizardHandler, manual_base


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def ma_request(url, token=None, command=None, args=None):
    request = Request(url)
    if command:
        request.data = json.dumps(dict(message_id=secrets.token_hex(8), command=command, args=args or {})).encode()
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", "Bearer " + token)
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=10) as response:
        value = json.load(response)
    if isinstance(value, dict) and "error_code" in value:
        raise RuntimeError("MA declined the request")
    return value["result"] if isinstance(value, dict) and "message_id" in value and "result" in value else value


def discover():
    if not shutil.which("avahi-browse"):
        return []
    result = subprocess.run(["avahi-browse", "-rtp", "_mass._tcp"], capture_output=True,
                            text=True, timeout=4)
    servers = {}
    for line in result.stdout.splitlines():
        fields = line.split(";")
        if len(fields) >= 9 and fields[0] == "=" and fields[2] == "IPv4":
            servers[fields[3]] = (fields[6], "http://" + fields[7] + ":" + fields[8])
    return list(servers.items())


class WizardServer(ThreadingHTTPServer):
    def __init__(self, address, handler):
        self.route_lock = threading.Lock()
        super().__init__(address, handler)


class Handler(WizardHandler):
    timeout = 15

    def route(self, fields=None):
        s = self.server
        path = urlsplit(self.path).path
        if self.headers.get("Host") != urlsplit(s.origin).netloc or not path.startswith(s.prefix + "/"):
            return self.reply(404)
        if path == s.prefix + "/" and fields is None:
            return self.reply(200, '<h1>' + self.tr("设置熏听", "Set up English Listening")
                + '</h1><form method="post" action="role"><label><input type="checkbox" name="receiver" required> '
                + self.tr("仅安装接收端", "Install receiver only") + '</label><p>'
                + self.tr("让家庭服务器使用这台电脑的扬声器。接收端将在登录时启动。",
                          "Use this computer’s speaker with your home server. The receiver starts at login.")
                + '</p><button>' + self.tr("继续", "Continue") + '</button></form>')
        if path == s.prefix + "/role" and fields is not None and fields.get("receiver") == ["on"]:
            s.selected = True
            return self.reply(303, location=s.prefix + "/receiver")
        if not s.selected:
            return self.reply(403)
        try:
            return s.wizard.handle(self, path, fields)
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
            return self.reply(400, self.tr("未能完成这一步，请返回检查地址后重试。",
                                          "This step could not finish. Go back, check the address and retry."))

    def do_GET(self):
        with self.server.route_lock:
            self.route()

    def do_POST(self):
        if self.headers.get("Origin") != self.server.origin:
            return self.reply(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 4096:
                raise ValueError
            fields = parse_qs(self.rfile.read(size).decode())
        except ValueError:
            return self.reply(400)
        with self.server.route_lock:
            self.route(fields)


@contextlib.contextmanager
def setup_lock(root):
    with (root / "setup.lock").open("a+b") as f:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main():
    os.umask(0o077)
    home = Path(os.environ["LOCALAPPDATA"]) if os.name == "nt" else Path(
        os.environ.get("XDG_DATA_HOME", Path.home()/".local/share"))
    root = home / "english-listening" / "receiver"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    entry = root / "installer-url"
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(setup_lock(root))
        except OSError:
            if entry.exists():
                webbrowser.open(entry.read_text())
                return
            raise
        s = stack.enter_context(WizardServer(("127.0.0.1", 0), Handler))
        s.origin = f"http://127.0.0.1:{s.server_port}"
        s.prefix = "/" + secrets.token_urlsafe(32)
        install = DesktopInstall(root, Path(__file__).resolve().parent)
        s.wizard = ReceiverWizard(install, ma_request, discover, manual_base, install.configure,
                                  "Windows PC" if os.name == "nt" else "Linux PC")
        s.selected = s.finished = False
        s.timeout = 2
        url = s.origin + s.prefix + "/"
        entry.write_text(url)
        stack.callback(entry.unlink, missing_ok=True)
        webbrowser.open(url)
        deadline = time.monotonic() + 1800
        while True:
            with s.route_lock:
                if s.finished or (s.wizard.status != "working" and time.monotonic() >= deadline):
                    break
            s.handle_request()


if __name__ == "__main__":
    main()
