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

import native_feed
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


def check_fresh_or_owned(root):
    # A permit from a preview trial cannot enable a stable scheduler.
    if any((root / name).exists() for name in ("activation.json", "source.json", "retired-config.json")):
        raise ValueError("Unsupported migration directory")
    path = root / "settings.json"
    if path.exists() and json.loads(path.read_text()).get("handoff"):
        raise ValueError("Unsupported transfer identity")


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
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error, RuntimeError, subprocess.SubprocessError):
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
    result = dict(instance=layout.instance, active=values.get("native:build"),
                  phase=job.get("phase"), backup_directory=str(layout.data),
                  trust=values.get("native:trust"), backup=values.get("native:backup"))
    if (root / "paired.sqlite3").exists():
        import native_paired
        pair = native_paired.journal(root).status()
        result.update(server=pair["active"].version, updater=pair["active"].version,
                      selection=pair["phase"], active=None)
    elif (root / "paired.enabled").exists():
        raise ValueError("Missing release selection")
    return result


def install(root, base, session, family, docker_ma=False, *, request=request, timezone):
    ZoneInfo(timezone)
    """The short-lived MA session belongs to this callback only."""
    path = root / "config.json"
    token = None
    try:
        check_fresh_or_owned(root)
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


def control_url(url, instance, *, rpc, expected=None):
    """Desktop shortcuts only open a healthy, matching local installation."""
    import re
    if (not isinstance(url, str) or not isinstance(instance, str)
            or not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}/", url)
            or not 0 < urlsplit(url).port <= 65535
            or not re.fullmatch(r"[a-f0-9]{64}", instance)):
        raise ValueError("Invalid control address")
    health = rpc(url + "health")
    if (not isinstance(health, dict) or health.get("status") != "ok"
            or health.get("instance") != instance
            or (expected is not None and health.get("version") != expected)):
        raise ValueError("Wrong instance")
    return url


def verified(root, *, request=request, expected=None):
    cfg = json.loads((root / "config.json").read_text())
    identity = json.loads((root / "settings.json").read_text())["identity"]
    url = cfg["public_url"]
    try:
        return control_url(url + "/", hashlib.sha256(identity.encode()).hexdigest(),
                           rpc=request, expected=expected)
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return None


def existing_household(address, rpc=request):
    """Only probe a literal home address. Never forward setup credentials."""
    from ipaddress import ip_address
    import re
    base = manual_base(address if "://" in address else "http://" + address)
    parsed = urlsplit(base)
    ip = ip_address(parsed.hostname)
    if not ip.is_loopback and (not ip.is_private or ip.is_link_local or ip.is_unspecified
                               or ip.is_reserved or ip.is_multicast):
        raise ValueError("Enter a local household address")
    if not parsed.port:
        base += ":19098"
    health = rpc(base + "/health")
    if (not isinstance(health, dict) or health.get("status") != "ok"
            or not re.fullmatch(r"[35]\.\d+\.\d+(?:\.dev\d+|rc[1-9]\d{0,3})?", str(health.get("version")))):
        raise ValueError("Unknown service")
    auth = rpc(base + "/auth/status")
    if not isinstance(auth, dict) or auth.get("configured") is not True or auth.get("setup_available") is not False:
        raise ValueError("Not a configured household")
    return base + "/"


def local_household():
    try:
        return existing_household("127.0.0.1:19098")
    except (ValueError, OSError, http.client.HTTPException):
        return None


class InstallationBusy(RuntimeError):
    """Leave a household playing on its current version."""


class Setup(WizardHandler):
    detect = staticmethod(local_household)

    def choices(self):
        tr = self.tr
        base = "https://wooo-li.github.io/english-listening-community/"
        download = base + tr("zh/install/", "install/")
        if self.platform == "Linux":
            download += "linux.html"
        speaker = "" if self.platform == "Mac" and native_feed.CHANNEL != "preview" else (
            '<details><summary>' + tr("仅让这台电脑当音箱", "Use this computer as a speaker") +
            '</summary><p>' + tr("保留原来的家庭服务，只安装扬声器。", "Keep your current home server and install the speaker only.") +
            '</p><a href="' + download + '">' + tr("查看扬声器安装包", "Find a speaker installer") + ' ↗</a></details>')
        local = self.server.household
        hint = (tr("本机已有家庭，请先打开查看。", "A household is running here. Open it first.") if local else
                tr("输入家庭控制页的局域网 IP 和端口。", "Enter the home control page’s local IP address and port."))
        return (
            '<style>details{padding:.85rem 0;border-top:1px solid #e5dccd}summary,a{font-weight:600;color:#904735}'
            'summary{cursor:pointer}summary+form{margin-top:.65rem}input[name=address]{box-sizing:border-box;width:100%}'
            'button{margin-top:.6rem}a{display:inline-block}main{margin:4vh auto}p{margin:.6rem 0}'
            '@media(max-width:560px){main{margin:8px;padding:1rem}}</style>'
            '<p>' + tr("家里已装过布谷铃？请打开已有家庭，以保留计划和进度。",
                       "Already using CuckooCue? Open your household to keep your plans and progress.") + '</p>'
            '<details' + (' open' if local else '') + '><summary>' +
            tr("打开已有家庭", "Open an existing household") + '</summary><form method="post" action="open">'
            '<label>' + hint + '<input name="address" required placeholder="127.0.0.1:19098" value="' +
            ('127.0.0.1:19098' if local else '') + '"></label><button class="primary">' +
            tr("检查并打开", "Check and open") + '</button></form></details>'
            + speaker +
            '<details' + ('' if local else ' open') + '><summary>' +
            tr("创建新家庭", "Create a new household") + '</summary>')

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
            s.household = self.detect()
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
            help_text = (self.tr("还没有 Music Assistant？请使用标准安装向导。", "Need Music Assistant? Use the standard installer.")
                         if native_feed.CHANNEL == "preview" else
                         self.tr("请先安装 Music Assistant，再回到这里连接。", "Set up Music Assistant first, then return here to connect."))
            return self.reply(200, brand + self.tr(f"布谷铃 · {self.platform} 原生预览版", f"CuckooCue · {self.platform} preview") +
                "</h1>" + self.choices() + "<p>" + self.intro() +
                '</p><form method="post" action="connect"><label>Music Assistant' +
                '<input name="address" list="servers" required placeholder="http://music-assistant.local:8095"></label>' +
                '<datalist id="servers">' + options + '</datalist><p><label><input type="checkbox" name="family">' +
                self.tr("允许家庭 Wi-Fi 访问", "Allow home Wi-Fi access") +
                '</label></p><p><label><input type="checkbox" name="docker_ma">' +
                self.tr("Music Assistant 在本机 Docker Desktop 中运行", "Music Assistant runs in Docker Desktop on this computer") +
                '</label></p><p>' + self.tr("其他设备上的 Music Assistant 需要通过家庭网络获取提示音。",
                "Music Assistant on another device needs home network access to fetch announcements.") +
                '</p><p><label><input required type="checkbox" name="separate">' +
                self.tr("创建独立家庭，使用新的计划和进度。", "Start a separate household with new plans and progress.") +
                '</label></p>' +
                '<button class="primary">' + self.tr("确认连接", "Connect") +
                '</button></form><p>' + help_text + '</p></details>')
        except InstallationBusy:
            return self.reply(409, self.tr("收听正在进行或即将开始。请在收听结束后重试。",
                                           "Listening is active or about to start. Try again after listening.") +
                              ' <a href="./">' + self.tr("重试", "Retry") + "</a>")
        except (RuntimeError, OSError, ValueError, KeyError, AttributeError, subprocess.SubprocessError):
            return self.reply(503, self.tr("启动失败，请检查地址和端口。", "Startup failed. Check the address and port.") +
                              ' <a href="./">' + self.tr("重试", "Retry") + "</a>")

    def do_POST(self):
        s = self.server
        if not self.path_ok() or self.path not in (s.prefix + "/connect", s.prefix + "/open") or self.headers.get("Origin") != s.origin:
            return self.reply(403)
        try:
            size = int(self.headers["Content-Length"] or "0")
            if not 0 < size <= 2048 or (s.root / "config.json").exists():
                return self.reply(400)
            fields = parse_qs(self.rfile.read(size).decode())
            if self.path == s.prefix + "/open":
                s.pending = None
                try:
                    destination = existing_household(fields["address"][0])
                except (ValueError, KeyError, OSError, http.client.HTTPException):
                    return self.reply(400, self.tr("未找到已设置的家庭，请检查地址。", "No configured household found. Check the address.") +
                                      ' <a href="./">' + self.tr("重试", "Retry") + "</a>")
                return self.reply(303, location=destination)
            s.pending = None
            if fields.get("separate") != ["on"]:
                return self.reply(409, self.tr("请先确认要创建独立家庭。", "Confirm the separate household first."))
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
    if getattr(sys, "frozen", False):
        from native_build import AUDIO
        if AUDIO:
            from cuckoocue.audio_engine.bundled import activate
            activate(Path(sys._MEIPASS), AUDIO)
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
