"""Finder launcher for the native Mac preview, using an existing Music Assistant."""
import base64
import contextlib
import fcntl
import hashlib
import html
from http.server import HTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from mac_installer import discover_bonjour, household_address, private_json, request
from mac_login import apply_agent
from receiver_http import WizardHandler, manual_base

LABEL = "org.cuckoocue.preview.server"
ROOT = Path.home() / "Library/Application Support/CuckooCue Preview"


def agent(root):
    return dict(ProgramArguments=[str(root / "CuckooCue Server"), "--serve", str(root)],
                WorkingDirectory=str(root), RunAtLoad=True, KeepAlive={"SuccessfulExit": False},
                ThrottleInterval=30, Umask=0o077)


def install(root, base, session, family, docker_ma=False):
    """The short-lived MA session belongs to this callback only."""
    path = root / "config.json"
    token = None
    try:
        if path.exists():
            raise ValueError("Existing installation")
        request(base + "/api", session, "music/playlists/library_items", {"limit": 1})
        with socket.create_server(("0.0.0.0" if family else "127.0.0.1", 0)) as reservation:
            port = reservation.getsockname()[1]
        token = request(base + "/api", session, "auth/token/create", {"name": "CuckooCue Server"})
        if not isinstance(token, str) or not token:
            raise ValueError("Missing token")
        origin = f"http://127.0.0.1:{port}"
        cfg = dict(auth_mode="local", provider_id="builtin", public_url=origin,
                   ma_url=base, ma_token=token, port=port, host="0.0.0.0" if family else "127.0.0.1",
                   timezone=os.path.realpath("/etc/localtime").partition("/zoneinfo/")[2] or "UTC")
        if docker_ma and urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1"):
            cfg["announcement_base_url"] = f"http://host.docker.internal:{port}"
        private_json(root / "settings.json", {"family": family, "new_instance": True, "identity": secrets.token_hex(32)})
        private_json(path, cfg)
    except Exception:
        if token:
            with contextlib.suppress(Exception):
                request(base + "/api", token, "auth/logout")
        raise
    finally:
        with contextlib.suppress(Exception):
            request(base + "/api", session, "auth/logout")


def verified(root):
    cfg = json.loads((root / "config.json").read_text())
    identity = json.loads((root / "settings.json").read_text())["identity"]
    url = cfg["public_url"]
    try:
        health = request(url + "/health")
        if health.get("instance") == hashlib.sha256(identity.encode()).hexdigest() and health.get("status") == "ok":
            return url + "/"
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return None


def start(root):
    binary = root / "CuckooCue Server"
    if not binary.exists():
        temp = binary.with_suffix(".new")
        shutil.copyfile(sys.executable, temp)
        temp.chmod(0o700)
        temp.replace(binary)
    url = verified(root)
    if not url:
        apply_agent(LABEL, agent(root))
        for _ in range(80):
            url = verified(root)
            if url:
                return url
            time.sleep(.25)
        raise RuntimeError("Server not ready")
    return url


class Setup(WizardHandler):
    def path_ok(self):
        return self.headers.get("Host") == urlsplit(self.server.origin).netloc

    def do_GET(self):
        s = self.server
        url = urlsplit(self.path)
        if not self.path_ok():
            return self.reply(404)
        try:
            if url.path == s.prefix + "/callback" and s.pending:
                base, server_id, family, docker_ma = s.pending
                s.pending = None
                code = parse_qs(url.query).get("code", [""])[0]
                if not code or request(base + "/info").get("server_id") != server_id:
                    return self.reply(409, self.tr("请重新连接。", "Please reconnect."))
                install(s.root, base, code, family, docker_ma)
                return self.reply(303, location=s.prefix + "/")
            if url.path != s.prefix + "/":
                return self.reply(404)
            if (s.root / "config.json").exists():
                destination = start(s.root)
                s.finished = True
                return self.reply(303, location=destination)
            s.servers = discover_bonjour()
            options = "".join(f'<option value="{html.escape(base, quote=True)}">{html.escape(name)}</option>'
                              for _, (name, base) in s.servers)
            import listening
            icon = (Path(listening.__file__).parent / "static/icons/cuckoo-terra.svg").read_bytes()
            brand = ('<style>body{background:#faf7ef;color:#3e3028}main{background:#fffcf7;border:1px solid #ded4c2;'
                     'border-radius:20px}h1{display:flex;align-items:center;gap:10px;font-size:1.4rem;margin:0;color:#904735}'
                     '.primary{background:#904735;border:none;padding:.65rem 1.25rem}input{accent-color:#904735}'
                     'input[name=address]{border:1px solid #cbbb9f;border-radius:8px;margin-top:6px}'
                     'p:last-child{font-size:.92rem;color:#69584a}</style><h1><img width="44" height="44" alt="" '
                     'src="data:image/svg+xml;base64,' + base64.b64encode(icon).decode() + '">')
            return self.reply(200, brand + self.tr("布谷铃 · Mac 原生预览版", "CuckooCue · Mac preview") +
                "</h1><p>" + self.tr("连接已有 Music Assistant。布谷铃会在你登录 Mac 后自动启动。",
                "Connect an existing Music Assistant. CuckooCue starts when you log in to this Mac.") +
                '</p><form method="post" action="connect"><label>Music Assistant' +
                '<input name="address" list="servers" required placeholder="http://music-assistant.local:8095"></label>' +
                '<datalist id="servers">' + options + '</datalist><p><label><input type="checkbox" name="family">' +
                self.tr("允许家庭 Wi-Fi 访问", "Allow home Wi-Fi access") +
                '</label></p><p><label><input type="checkbox" name="docker_ma">' +
                self.tr("Music Assistant 在这台 Mac 的 Docker Desktop 中运行", "Music Assistant runs in Docker Desktop on this Mac") +
                '</label></p><p>' + self.tr("其他设备上的 Music Assistant 需要通过家庭网络获取提示音。",
                "Music Assistant on another device needs home network access to fetch announcements.") +
                '</p><button class="primary">' + self.tr("确认连接", "Connect") +
                '</button></form><p>' + self.tr("还没有 Music Assistant？请使用标准 Mac 安装向导。", "Need Music Assistant? Use the standard Mac installer.") + '</p>')
        except (RuntimeError, OSError, ValueError, KeyError, AttributeError, subprocess.SubprocessError):
            return self.reply(503, self.tr("启动失败，请检查地址和端口。", "Startup failed. Check the address and port.") +
                              ' <a href="./">' + self.tr("重试", "Retry") + "</a>")

    def do_POST(self):
        s = self.server
        if not self.path_ok() or self.path != s.prefix + "/connect" or self.headers.get("Origin") != s.origin:
            return self.reply(403)
        try:
            size = int(self.headers["Content-Length"] or "0")
            if not 0 < size <= 2048 or (s.root / "config.json").exists():
                return self.reply(400)
            fields = parse_qs(self.rfile.read(size).decode())
            base = manual_base(fields["address"][0])
            info = request(base + "/info")
            if not info.get("server_id") or not info.get("server_version"):
                raise ValueError("Invalid server")
            s.pending = (base, info["server_id"], "family" in fields, "docker_ma" in fields)
            return self.reply(303, location=base + "/login?" + urlencode({
                "return_url": s.origin + s.prefix + "/callback", "device_name": "CuckooCue Mac"}))
        except (ValueError, OSError, KeyError, subprocess.SubprocessError, AttributeError):
            return self.reply(400, self.tr("未找到 Music Assistant。", "Music Assistant not found.") +
                              ' <a href="./">' + self.tr("重试", "Retry") + "</a>")


def wizard(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / "installer.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with HTTPServer(("127.0.0.1", 0), Setup) as server:
            server.root = root
            server.origin = f"http://127.0.0.1:{server.server_port}"
            server.prefix = "/" + secrets.token_urlsafe(32)
            server.pending = None
            server.finished = False
            server.timeout = 2
            subprocess.run(["/usr/bin/open", server.origin + server.prefix + "/"], check=True)
            end = time.monotonic() + 1200
            while not server.finished and time.monotonic() < end:
                server.handle_request()


def serve(root, updates):
    from listening.__main__ import main
    from cuckoocue.installation import Installation
    Installation.load(root).verify()
    settings = json.loads((root / "settings.json").read_text())
    os.environ.pop("EL_FAMILY_ADDRESS", None)
    os.environ["CC_NATIVE_INSTANCE"] = hashlib.sha256(settings["identity"].encode()).hexdigest()
    def family_probe():
        with contextlib.suppress(OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            return str(household_address())
        return None

    sys.argv = ["CuckooCue Server", "--deployment", "native", "--config", str(root / "config.json")]
    main(family_probe=family_probe if settings["family"] else None, native_updates=updates)
    if updates.handoff:
        raise SystemExit(75)
