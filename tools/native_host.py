"""Shared native installation and service handoff. No desktop-specific imports."""
import base64
import contextlib
import hashlib
import html
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo

from receiver_http import WizardHandler, manual_base


def request(url, token=None, command=None, args=None):
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Invalid address")
    client = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    headers = {"Authorization": "Bearer " + token} if token else {}
    data = None
    if command:
        headers["Content-Type"] = "application/json"
        data = json.dumps(dict(message_id=secrets.token_hex(8), command=command, args=args or {}))
    with contextlib.closing(client(parsed.hostname, parsed.port, timeout=10)) as conn:
        conn.request("POST" if command else "GET", parsed.path or "/", data, headers)
        response = conn.getresponse()
        if not 200 <= response.status < 300:
            raise ValueError("Unexpected response")
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("Oversized reply")
        result = json.loads(raw) if raw else None
        if isinstance(result, dict) and "error_code" in result:
            raise ValueError("MA request failed")
        if isinstance(result, dict) and "message_id" in result and "result" in result:
            return result["result"]
        return result


def private_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        json.dump(value, stream)
        stream.flush()
        os.fsync(stream.fileno())
    Path(stream.name).replace(path)


def recover_setup(root):
    """Only roll forward an exact, journalled first installation."""
    pending = root / "setup.pending"
    if not pending.exists():
        return
    state = json.loads(pending.read_text())
    settings = state["settings"]
    if (settings.get("new_instance") is not True or set(settings) != {"new_instance", "family", "identity"}
            or not isinstance(settings.get("identity"), str) or len(settings["identity"]) != 64):
        raise ValueError("Invalid setup journal")
    parts = [(root / (name + ".json"), state[name]) for name in ("settings", "config")]
    for path, value in parts:
        if path.is_symlink() or (path.exists() and json.loads(path.read_text()) != value):
            raise ValueError("Existing files differ from setup journal")
    if ((root / "listening.sqlite3").exists() or (root / "retired-config.json").exists()
            or (root / "source.json").exists()):
        raise ValueError("Household state already exists")
    for path, value in parts:
        if not path.exists():
            private_json(path, value)
    pending.unlink()


def status(root):
    import sqlite3
    try:
        if (root / "setup.pending").exists():
            return {"error": "setup_pending"}
        for file in ("config.json", "settings.json"):
            if not (root / file).is_file():
                return {"error": "missing_" + file.split(".")[0]}
        return _status(root)
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error, RuntimeError):
        return {"error": "invalid_installation"}


def _status(root):
    """Offline inspection even when the control page cannot start."""
    import sqlite3
    from cuckoocue.installation import Installation
    layout = Installation.load(root).verify()
    with contextlib.closing(sqlite3.connect(layout.database.as_uri() + "?mode=ro", uri=True)) as db:
        values = {k: json.loads(v) for k, v in db.execute(
            "SELECT key,value FROM state WHERE key IN ('native:build','upgrade:job','native:backup','native:trust')")}
    job = values.get("upgrade:job") or {}
    return dict(instance=layout.instance, active=values.get("native:build"),
                phase=job.get("phase"), backup_directory=str(layout.data),
                trust=values.get("native:trust"), backup=values.get("native:backup"))


def install(root, base, session, family, docker_ma=False, *, request=request, timezone):
    ZoneInfo(timezone)
    """The short-lived MA session belongs to this callback only."""
    path = root / "config.json"
    token = None
    try:
        if any((root / name).exists() for name in ("config.json", "settings.json", "setup.pending", "listening.sqlite3")):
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
                   timezone=timezone)
        if docker_ma and urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1"):
            cfg["announcement_base_url"] = f"http://host.docker.internal:{port}"
        private_json(root / "setup.pending", {
            "settings": dict(family=family, new_instance=True, identity=secrets.token_hex(32)),
            "config": cfg})
        token = None  # A durable journal owns this credential until recovery.
        recover_setup(root)
    except Exception:
        if token:
            with contextlib.suppress(Exception):
                request(base + "/api", token, "auth/logout")
        raise
    finally:
        with contextlib.suppress(Exception):
            request(base + "/api", session, "auth/logout")


def verified(root, *, request=request, expected=None):
    cfg = json.loads((root / "config.json").read_text())
    identity = json.loads((root / "settings.json").read_text())["identity"]
    url = cfg["public_url"]
    try:
        health = request(url + "/health")
        if health.get("instance") == hashlib.sha256(identity.encode()).hexdigest() and health.get("status") == "ok" and (
                expected is None or health.get("version") == expected):
            return url + "/"
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return None


class Setup(WizardHandler):
    platform = "Mac"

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
                if not code or self.rpc(base + "/info").get("server_id") != server_id:
                    return self.reply(409, self.tr("请重新连接。", "Please reconnect."))
                self.provision(s.root, base, code, family, docker_ma)
                return self.reply(303, location=s.prefix + "/")
            if url.path != s.prefix + "/":
                return self.reply(404)
            recover_setup(s.root)
            if (s.root / "config.json").exists():
                destination = self.start(s.root)
                s.finished = True
                return self.reply(303, location=destination)
            s.servers = self.discover()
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
            return self.reply(200, brand + self.tr(f"布谷铃 · {self.platform} 原生预览版", f"CuckooCue · {self.platform} preview") +
                "</h1><p>" + self.intro() +
                '</p><form method="post" action="connect"><label>Music Assistant' +
                '<input name="address" list="servers" required placeholder="http://music-assistant.local:8095"></label>' +
                '<datalist id="servers">' + options + '</datalist><p><label><input type="checkbox" name="family">' +
                self.tr("允许家庭 Wi-Fi 访问", "Allow home Wi-Fi access") +
                '</label></p><p><label><input type="checkbox" name="docker_ma">' +
                self.tr("Music Assistant 在本机 Docker Desktop 中运行", "Music Assistant runs in Docker Desktop on this computer") +
                '</label></p><p>' + self.tr("其他设备上的 Music Assistant 需要通过家庭网络获取提示音。",
                "Music Assistant on another device needs home network access to fetch announcements.") +
                '</p><button class="primary">' + self.tr("确认连接", "Connect") +
                '</button></form><p>' + self.tr("还没有 Music Assistant？请使用标准安装向导。", "Need Music Assistant? Use the standard installer.") + '</p>')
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
            info = self.rpc(base + "/info")
            if not info.get("server_id") or not info.get("server_version"):
                raise ValueError("Invalid server")
            s.pending = (base, info["server_id"], "family" in fields, "docker_ma" in fields)
            return self.reply(303, location=base + "/login?" + urlencode({
                "return_url": s.origin + s.prefix + "/callback", "device_name": "CuckooCue " + self.platform}))
        except (ValueError, OSError, KeyError, subprocess.SubprocessError, AttributeError):
            return self.reply(400, self.tr("未找到 Music Assistant。", "Music Assistant not found.") +
                              ' <a href="./">' + self.tr("重试", "Retry") + "</a>")


def serve(root, updates, household_address):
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
