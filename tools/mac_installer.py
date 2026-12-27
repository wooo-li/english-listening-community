"""Finder entry point for connecting a Mac installation to existing Music Assistant."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import fcntl
import hashlib
import html
from ipaddress import IPv4Address, ip_address
from http.server import HTTPServer
import json
import os
from pathlib import Path
import pty
import re
import secrets
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from mac_package_runtime import ROOT, FROZEN, ensure_image, prepare_docker
sys.path.insert(0, str(ROOT))
from listening import __version__
import mac_managed_ma
from mac_receiver_wizard import ReceiverWizard
from receiver_http import WizardHandler, manual_base
import mac_host_speaker

DOCKER = ["docker", "--context", "desktop-linux"]
LOCAL_INFO = ("import json,urllib.request;print(json.dumps(json.load(urllib.request.urlopen("
              "'http://127.0.0.1:8095/info',timeout=2))))")


def output(args, timeout=15):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=timeout).strip()


def request(url, token=None, command=None, args=None):
    # Sensitive headers and payloads travel on stdin, never in process arguments.
    config = "url = " + json.dumps(url) + "\n"
    if token:
        config += "header = " + json.dumps("Authorization: Bearer " + token) + "\n"
    if command:
        payload = {"message_id": secrets.token_hex(8), "command": command, "args": args or {}}
        config += 'header = "Content-Type: application/json"\ndata = ' + json.dumps(json.dumps(payload)) + "\n"
    raw = subprocess.run(["/usr/bin/curl", "-q", "--noproxy", "*", "-fsS", "--max-time", "10",
                          "--proto", "=http,https", "--config", "-"], input=config,
                         text=True, capture_output=True, check=True).stdout
    data = json.loads(raw) if raw else None
    if isinstance(data, dict) and "error_code" in data:
        raise RuntimeError("ma")
    if isinstance(data, dict) and "message_id" in data and "result" in data:
        return data["result"]
    return data


def bonjour(args, pattern, wait, first=False):
    master, slave = pty.openpty()
    try:
        proc = subprocess.Popen(["/usr/bin/dns-sd", *args], stdout=slave, stderr=slave)
    finally:
        os.close(slave)
    try:
        buffer = b""
        end = time.monotonic() + wait
        while time.monotonic() < end and select.select([master], [], [], max(0, end-time.monotonic()))[0]:
            buffer += os.read(master, 16384)
            if first and re.search(pattern, buffer.decode(errors="replace")):
                break
        return re.findall(pattern, buffer.decode(errors="replace"))
    finally:
        proc.terminate()
        proc.wait()
        os.close(master)


def discover():
    servers = {}
    for line in output(DOCKER + ["ps", "--format", "{{.ID}} {{.Image}}"]).splitlines():
        container, image = line.split(maxsplit=1)
        if image.startswith("ghcr.io/music-assistant/server:"):
            with contextlib.suppress(ValueError, OSError, subprocess.SubprocessError):
                info = json.loads(output(DOCKER + ["exec", container, "python", "-c", LOCAL_INFO]))
                base = info["base_url"]
                # A bridge IP advertised by a local container is private to Docker.
                # Prefer the port that Docker Desktop actually published on this Mac.
                published = output(DOCKER + ["inspect", "--format",
                    '{{json (index .NetworkSettings.Ports "8095/tcp")}}', container])
                for binding in json.loads(published) or []:
                    if binding["HostIp"] in ("127.0.0.1", "0.0.0.0", ""):
                        base = "http://127.0.0.1:" + str(int(binding["HostPort"]))
                        break
                servers[info["server_id"]] = (info["name"], base)
    return discover_bonjour(servers)


def discover_bonjour(servers=None):
    servers = {} if servers is None else servers
    ids = bonjour(["-B", "_mass._tcp", "local."],
                  r"\bAdd\s+\d+\s+\d+\s+local\.\s+_mass\._tcp\.\s+([^\r\n]+)[\r\n]", 2)
    def resolve(server_id):
        matches = bonjour(["-L", server_id, "_mass._tcp", "local."],
                          r"can be reached at ([\w.-]+):(\d+)\s", 3, True)
        if matches:
            host, port = matches[0]
            ip = bonjour(["-G", "v4", host], r"\bAdd\s+\d+\s+\d+\s+\S+\s+([\d.]+)\s+\d+", 3, True)
            if ip:
                return server_id, (host.rstrip("."), f"http://{ip[0]}:{port}")
    with ThreadPoolExecutor(max_workers=4) as pool:
        for item in pool.map(resolve, sorted(set(s.strip() for s in ids) - servers.keys())):
            if item:
                servers[item[0]] = item[1]
    return list(servers.items())


def service_base(base):
    """The browser uses the Mac's loopback. A container reaches it via Docker Desktop."""
    url = urlsplit(base)
    try:
        loopback = ip_address(url.hostname).is_loopback
    except ValueError:
        loopback = url.hostname.rstrip(".").lower() == "localhost"
    if loopback:
        return f"{url.scheme}://host.docker.internal" + (f":{url.port}" if url.port else "")
    return base


def household_address():
    # Many Macs have both Wi-Fi and Ethernet, sometimes on different subnets.
    ports = output(["/usr/sbin/networksetup", "-listallhardwareports"])
    wifi = re.search(r"^Hardware Port: (?:Wi-Fi|AirPort)\nDevice: (en\d+)$", ports, re.M)
    if wifi:
        result = subprocess.run(["/usr/sbin/ipconfig", "getifaddr", wifi[1]],
                                text=True, capture_output=True)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    return mac_managed_ma.local_address()


def private_json(path, value):
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(value, indent=2))
    tmp.replace(path)


class Install:
    def __init__(self, directory):
        self.root = directory
        self.data = directory / "data"
        self.audio = directory / "audio"
        self.project = "el-mac-" + hashlib.sha256(os.fsencode(directory)).hexdigest()[:12]
        self.config = self.data / "config.json"
        self.pref = directory / "settings.json"
        self.host_speaker = self.pref.exists() and json.loads(self.pref.read_text()).get("host_speaker", False)
        self.speaker_target = json.loads(self.pref.read_text()).get("speaker_target", "") if self.pref.exists() else ""
        self.family_callback = None
        self.family_change = None
        self.family_nonce = ""
        self.status = "idle"
        self.destination = ""
        self.account_page_opened = False
        self.family_url = ""
        self.qr_data = ""
        self.family_wifi = self.pref.exists() and json.loads(self.pref.read_text()).get("family_wifi", False)

    def authorize(self, base, session, autostart, internal_url=None, provider_id="builtin"):
        if self.host_speaker:
            base = mac_host_speaker.pairing_base(base)
        try:
            request(base + "/api", session, "music/playlists/library_items", {"limit": 1})
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            cfg = json.loads((ROOT / "app-config.example.json").read_text())
            zone = os.path.realpath("/etc/localtime").partition("/zoneinfo/")[2] or "UTC"
            cfg.update(ma_url=internal_url or service_base(base), public_url=f"http://127.0.0.1:{port}",
                       provider_id=provider_id, timezone=zone)
            self.data.mkdir(mode=0o700, exist_ok=True)
            self.audio.mkdir(mode=0o700, exist_ok=True)
            private_json(self.pref, {"autostart": autostart, "family_wifi": self.family_wifi,
                                     "ma_host_url": base, "host_speaker": self.host_speaker})
            token = request(base + "/api", session, "auth/token/create", {"name": "English Listening · " + self.project})
            if not isinstance(token, str) or not token:
                raise RuntimeError("ma")
            cfg["ma_token"] = token
            try:
                private_json(self.config, cfg)
            except OSError:
                with contextlib.suppress(Exception):
                    request(base + "/api", token, "auth/logout")
                raise
        finally:
            with contextlib.suppress(Exception):
                request(base + "/api", session, "auth/logout")

    def provision_ma(self, enabled):
        if self.status == "installing_ma":
            return
        self.status = "installing_ma"

        def run():
            try:
                self.managed_base, self.managed_info = mac_managed_ma.provision(self, enabled)
                self.status = "ma_account"
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                self.status = "error"

        threading.Thread(target=run, daemon=True).start()

    def start(self, approved=None):
        if self.status == "starting":
            return
        self.status = "starting"
        self.account_page_opened = False
        threading.Thread(target=self._start, args=(approved,), daemon=True).start()

    def _start(self, approved=None):
        try:
            cfg = json.loads(self.config.read_text())
            control = cfg["public_url"]
            url = urlsplit(control)
            if url.hostname != "127.0.0.1" or url.scheme != "http" or not url.port:
                raise ValueError("Invalid managed URL")
            pref = json.loads(self.pref.read_text())
            if self.host_speaker and not self.speaker_target and cfg["ma_url"] != mac_managed_ma.INTERNAL_URL:
                try:
                    mac_host_speaker.configured_pairing_base(cfg, pref)
                except ValueError:
                    self.status = "speaker_error"
                    return
            enabled = pref["autostart"]
            env = dict(os.environ, EL_PORT=str(url.port), EL_BIND_ADDRESS="127.0.0.1", PUID=str(os.getuid()),
                       PGID=str(os.getgid()), TZ=cfg["timezone"], DATA_DIR=str(self.data),
                       AUDIO_DIR=str(self.audio), EL_IMAGE=f"ghcr.io/wooo-li/cuckoocue:{__version__}",
                       EL_RESTART_POLICY="unless-stopped" if enabled else "no")
            compose = DOCKER + ["compose", "--env-file", "/dev/null", "-f", str(ROOT / "compose.yaml"),
                                "-p", self.project]
            manifest = self.root / "managed-ma.json"
            if manifest.exists():
                # Apply the managed MA configuration on reopen as well, so an
                # existing installation gets stable ports before speaker setup.
                if getattr(self, "managed_base", None):
                    managed_base, info = self.managed_base, self.managed_info
                else:
                    managed_base, info = mac_managed_ma.provision(self, enabled)
                pref["ma_host_url"] = managed_base
                env.update(mac_managed_ma.compose_env(info))
                compose += ["-f", str(ROOT / "compose.ma-mac.yaml")]
            family_url = ""
            qr_data = ""
            if self.family_wifi:
                address = IPv4Address(household_address())
                if not address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
                    raise ValueError("No household LAN address")
                family_url = f"http://{address}:{url.port}/"
                qr_data = output(["/usr/bin/osascript", "-l", "JavaScript",
                                  str(ROOT / "tools/mac_wifi_qr.js"), family_url])
                env["EL_FAMILY_ADDRESS"] = str(address)
                compose += ["-f", str(ROOT / "compose.mac-wifi.yaml")]
            project_dir = self.root / "update-project"
            with (self.root / "build.log").open("a") as log:
                if FROZEN:
                    env["EL_IMAGE"] = ensure_image(ROOT, log)
                else:
                    lock = ROOT / "release-image.txt"
                    if lock.is_file():
                        env["EL_IMAGE"] = lock.read_text().strip()
                    pin = project_dir / ".env"
                    env["EL_IMAGE"], expected, clear_pin = installer_image(pin, env["EL_IMAGE"])
                    ref = env["EL_IMAGE"]
                    if subprocess.run(DOCKER + ["image", "inspect", ref], stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL).returncode:
                        subprocess.run(DOCKER + ["pull", ref], stdout=log, stderr=log, check=True)
                    version = output(DOCKER + ["run", "--rm", "--network", "none", ref,
                                              "python", "-m", "listening", "--version"])
                    if version != expected:
                        raise RuntimeError("Incorrect release image version")
                    current = subprocess.check_output(compose + ["ps", "-a", "-q", "listening-service"],
                                                      env=env, text=True).strip()
                    if current and output(DOCKER + ["inspect", "-f", "{{.Image}}", current]) != output(
                            DOCKER + ["image", "inspect", "-f", "{{.Id}}", ref]):
                        running = output(DOCKER + ["inspect", "-f", "{{.State.Running}}", current]) == "true"
                        if running:
                            command = DOCKER + ["exec", "-i", current]
                        else:
                            command = DOCKER + ["run", "--rm", "-i", "--network", "none",
                                                "--user", f"{os.getuid()}:{os.getgid()}",
                                                "--volumes-from", current, ref]
                        with (ROOT / "tools/pre_upgrade.py").open() as script:
                            backup = subprocess.run(command + ["python", "-"], stdin=script,
                                                    stdout=log, stderr=log)
                        if backup.returncode == 75:
                            self.status = "upgrade_busy"
                            return
                        backup.check_returncode()
                if not FROZEN:
                    resolved = subprocess.check_output(compose + ["config", "--format", "json"], env=env, text=True)
                    # Preserve literal dollar signs in resolved host paths.
                    model = json.loads(resolved.replace("$", "$$"))
                    model["services"]["listening-service"]["image"] = "${EL_IMAGE:-" + ref + "}"
                    project_dir.mkdir(mode=0o700, exist_ok=True)
                    private_json(project_dir / "compose.yaml", model)
                    if not pin.exists() or clear_pin:
                        pin.write_text("")
                    compose = DOCKER + ["compose", "-p", self.project, "--project-directory", str(project_dir),
                                        "--env-file", str(pin), "-f", str(project_dir / "compose.yaml")]
                    env.pop("EL_IMAGE")
                subprocess.run(compose + ["up", "-d", "--no-build", "--pull", "never", "listening-service"],
                               env=env, stdout=log, stderr=log, check=True)
            deadline = time.monotonic() + 75
            while True:
                try:
                    status = request(control + "/auth/status")
                    break
                except (ValueError, subprocess.SubprocessError):
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.5)
            if family_url:
                request(family_url + "auth/status")
            try:
                mac_host_speaker.update(self, cfg, pref, request, approved=approved)
            except mac_host_speaker.FamilyChange as change:
                self.family_change = change
                self.family_nonce = secrets.token_urlsafe(24)
                self.status = "confirm_family"
                return
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
                self.status = "speaker_error"
                return
            pref["speaker_target"] = self.speaker_target
            pref["host_speaker"] = self.host_speaker
            pref["family_wifi"] = self.family_wifi
            private_json(self.pref, pref)
            self.family_url, self.qr_data = family_url, qr_data
            configure_login(self.project, enabled)
            if not FROZEN:
                install_update_agent(self.project, project_dir)
            self.destination = control + "/"
            if not status["configured"] and getattr(self, "managed_base", None):
                mac_managed_ma.wait_for_renderers(self.managed_base, cfg["ma_token"], request)

            self.status = "ready"
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
            self.status = "error"


def installer_image(pin, packaged):
    """Reopening an older Mac kit must preserve the image accepted by the worker."""
    saved = pin.read_text().strip() if pin.is_file() else ""
    if saved:
        match = re.fullmatch(
            r"EL_IMAGE=(ghcr\.io/wooo-li/cuckoocue:(\d+\.\d+\.\d+)@sha256:[a-f0-9]{64})", saved)
        if not match:
            raise ValueError("Invalid managed image pin")
        if tuple(map(int, match[2].split("."))) >= tuple(map(int, __version__.split("."))):
            return match[1], match[2], False
    return packaged, __version__, bool(saved)


def install_update_agent(project, project_dir):
    from mac_login import apply_agent, docker_login_job
    # LaunchAgents outlive the downloaded ZIP, which the user can discard.
    for name in ("compose_update_worker.py", "pre_upgrade.py", "update_network.py"):
        source = ROOT / "tools" / name
        if name == "update_network.py" and not source.exists():
            source = ROOT / "cuckoocue" / name
        dest = project_dir / name
        temp = dest.with_suffix(".new")
        shutil.copyfile(source, temp)
        temp.replace(dest)
    docker = shutil.which("docker")
    variables = docker_login_job(docker)["EnvironmentVariables"]
    variables["DOCKER_CONTEXT"] = "desktop-linux"
    variables["COMPOSE_PROJECT_NAME"] = project
    apply_agent("org.english-listening." + project + ".update", {
        "ProgramArguments": [sys.executable, str(project_dir / "compose_update_worker.py"), str(project_dir)],
        "EnvironmentVariables": variables, "RunAtLoad": True,
    })


def configure_login(project, enabled):
    # Each installation owns its login job. Existing MA and other projects are untouched.
    from mac_login import apply_agent, docker_login_job
    apply_agent("org.english-listening." + project, docker_login_job(shutil.which("docker")) if enabled else None)


class Handler(WizardHandler):
    def access_checkboxes(self):
        checked = " checked" if self.server.install.family_wifi else ""
        return ('<p><label><input type="checkbox" name="family_wifi"' + checked + '> '
                + self.tr("允许家庭 Wi-Fi 访问", "Allow home Wi-Fi access") + '</label></p>'
                + '<p><label><input type="checkbox" name="host_speaker"'
                + (' checked' if self.server.install.host_speaker else '') + '> '
                + self.tr("将这台 Mac 的扬声器用于熏听（登录后自动就绪）",
                          "Use this Mac’s speaker for listening (starts at login)") + '</label></p>')

    def household_access(self):
        s = self.server
        try:
            configured = request(s.install.destination + "auth/status")["configured"]
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            return self.reply(200, '<meta http-equiv="refresh" content="3"><p>' +
                              self.tr("正在检查家庭账号…", "Checking the household account…") + '</p>')
        if configured is True:
            s.finished = True
            return self.wifi_ready()
        if not s.install.account_page_opened:
            s.install.account_page_opened = True
            with contextlib.suppress(OSError):
                subprocess.Popen([s.opener, s.origin + s.prefix + "/open-controls"])
        return self.reply(200, '<meta http-equiv="refresh" content="3"><h1>' +
            self.tr("先创建家庭账号", "Create your household account first") + '</h1><p>' +
            self.tr("在打开的控制页创建账号，再回到此页。二维码会自动出现。",
                    "Create the account in the control page that opened, then return here. The QR code will appear automatically.") +
            '</p><a href="open-controls" target="_blank" rel="noopener">' +
            self.tr("打开账号设置页", "Open account setup") + '</a>')

    def wifi_ready(self):
        install = self.server.install
        url = html.escape(install.family_url, quote=True)
        title = self.tr("在 iPhone 上打开熏听", "Open English Listening on iPhone")
        return self.reply(200, "<h1>" + title + "</h1><p>" +
            self.tr("连接同一个家庭 Wi-Fi，用相机扫码，在 Safari 中用熏听家庭账号登录。",
                    "Join the same home Wi-Fi, scan with Camera, open in Safari and sign in with your listening account.")
            + '</p><img width="220" height="220" style="background:white;padding:28px;image-rendering:pixelated" alt="'
            + self.tr("熏听控制页二维码", "Listening control page QR code") + '" src="data:image/png;base64,'
            + install.qr_data + '"><p><a href="' + url + '">' + url + '</a></p><p>'
            + self.tr("在控制页点 Safari 的「分享」→「添加到主屏幕」→「添加」。",
                      "From the control page, choose Share → Add to Home Screen → Add in Safari.")
            + '</p><a href="' + html.escape(install.destination, quote=True) + '">'
            + self.tr("在 Mac 上打开控制页", "Open controls on this Mac") + '</a>')

    def path_ok(self):
        return self.headers.get("Host") == urlsplit(self.server.origin).netloc

    def do_GET(self):
        s = self.server
        u = urlsplit(self.path)
        if not self.path_ok() or not u.path.startswith(s.prefix + "/"):
            return self.reply(404)
        try:
            if getattr(s, "role", "server") is None and u.path == s.prefix + "/":
                return self.reply(200, "<h1>" + self.tr("设置这台 Mac", "Set up this Mac")
                    + '</h1><form method="post" action="role"><p><button name="role" value="receiver">'
                    + self.tr("将这台 Mac 用作音箱", "Use this Mac as a speaker") + '</button></p>'
                    + '<p><button name="role" value="server">' + self.tr("设置或打开熏听服务器", "Set up or open a listening server")
                    + '</button></p></form>')
            if getattr(s, "role", "server") == "receiver":
                return s.receiver.handle(self, u.path)
            if getattr(s, "role", "server") != "server":
                return self.reply(404)
            if u.path == s.prefix + "/":
                if s.install.config.exists():
                    return self.reply(200, "<h1>" + self.tr("打开英语熏听", "Open English Listening")
                        + '</h1><form method="post" action="access">' + self.access_checkboxes() + '<button>'
                        + self.tr(f"打开或升级到 {__version__}", f"Open or upgrade to {__version__}") + '</button><details><summary>'
                        + self.tr("更换接收端的 MA 地址", "Change the receiver’s MA address")
                        + '</summary><label>' + self.tr("接收端的 MA 地址（留空跟随熏听服务）",
                            "Receiver’s MA address (leave blank to follow the listening service)")
                        + '<input name="speaker_target" value="' + html.escape(s.install.speaker_target, quote=True)
                        + '"></label></details></form>')
                if (s.install.root / "managed-ma.json").exists():
                    s.install.provision_ma(True)
                    return self.reply(303, location=s.prefix + "/ma-progress")
                s.servers = discover()
                options = "".join(f'<option value="{i}">{html.escape(name)}</option>'
                                  for i, (_, (name, _)) in enumerate(s.servers))
                if not options:
                    return self.reply(200, "<h1>" + self.tr("未找到 Music Assistant", "Music Assistant not found")
                        + '</h1><p>' + self.tr("Music Assistant 帮助熏听找到家里的音箱并播放音频。",
                                                 "Music Assistant finds speakers in your home and plays audio on them.")
                        + '</p><form method="post" action="install-ma"><label><input type="checkbox" name="start" checked>'
                        + self.tr("登录 Mac 后自动启动熏听", "Start English Listening when I log in to my Mac")
                        + '</label>' + self.access_checkboxes() + '<p><button class="primary">' + self.tr("帮我安装", "Install for me")
                        + '</button> <button formaction="manual" name="step" value="open">'
                        + self.tr("手动输入地址", "Enter address manually") + '</button></p></form>'
                        + '<a href="./">' + self.tr("重新查找", "Search again") + '</a>')
                return self.reply(200, "<h1>"+self.tr("连接已有 Music Assistant","Connect to Music Assistant")+"</h1>"
                    '<form method="post" action="connect"><label>'+self.tr("音乐服务","Music service")+
                    '<select name="server">'+options+'</select></label><p><label><input type="checkbox" name="start" checked>'+
                    self.tr("登录 Mac 后自动启动熏听","Start English Listening when I log in to my Mac")+
                    '</label></p>'+self.access_checkboxes()+'<button>'+self.tr("确认连接","Connect")+'</button></form>')
            if u.path == s.prefix + "/open-controls" and s.install.status == "ready":
                return self.reply(303, location=s.install.destination)
            if u.path == s.prefix + "/ma-progress":
                if s.install.status == "installing_ma":
                    return self.reply(200, '<meta http-equiv="refresh" content="1"><h1>' +
                                      self.tr("正在安装 Music Assistant…", "Installing Music Assistant…") + '</h1>')
                if s.install.status == "ma_account":
                    return self.ma_account()
                return self.reply(503, self.tr("安装失败，请检查网络和 Docker 后重试。",
                                               "Installation failed. Check the network and Docker, then retry.")
                                  + ' <a href="./">' + self.tr("重试", "Retry") + '</a>')
            callback = s.install.family_callback
            if callback and s.install.status == "authorizing_family" and u.path == callback[0]:
                s.install.family_callback = None
                s.install.status = "speaker_error"
                choice = callback[1]
                session = parse_qs(u.query).get("code", [""])[0]
                if not session:
                    return self.reply(400, self.tr("新 MA 未授权。", "The new MA was not authorized."))
                api = choice[2] + "/api"
                try:
                    token = request(api, session, "auth/token/create", {"name": "English Listening speaker"})
                    if not isinstance(token, str) or not token:
                        raise ValueError("Missing receiver authorization")
                finally:
                    with contextlib.suppress(Exception):
                        request(api, session, "auth/logout")
                s.install.start((choice, token))
                return self.reply(303, location=s.prefix + "/progress")
            if u.path == s.prefix + "/callback" and s.pending and not s.install.config.exists():
                code = parse_qs(u.query).get("code", [""])[0]
                if not code:
                    return self.reply(400, self.tr("未获得授权。请返回重试。","Authorization missing. Go back and retry."))
                base, enabled = s.pending
                s.pending = None
                s.install.authorize(base, code, enabled)
                s.install.start()
                return self.reply(303, location=s.prefix + "/progress")
            if u.path == s.prefix + "/progress":
                if s.install.status == "ready":
                    if s.install.family_url:
                        return self.household_access()
                    s.finished = True
                    return self.reply(303, location=s.install.destination)
                if s.install.status == "confirm_family":
                    change = s.install.family_change
                    safe = html.escape
                    previous = (self.tr("旧版本未确定", "Unknown legacy binding")
                                if change.previous == "unknown" else change.previous)
                    return self.reply(200, "<h1>" + self.tr("更换接收端的家庭 MA？", "Change the receiver’s home MA?")
                        + "</h1><p>" + self.tr("确认后，原 MA 将失去此扬声器的配对权限。",
                                               "Confirming revokes the previous MA’s pairing with this speaker.")
                        + "</p><p>" + safe(change.base) + "</p><p>" + self.tr("原公钥", "Previous public key")
                        + "<br><code>" + safe(previous) + "</code></p><p>" + self.tr("新公钥", "New public key")
                        + "<br><code>" + safe(change.candidate) + '</code></p><form method="post" action="speaker-family">'
                        + '<input type="hidden" name="nonce" value="' + s.install.family_nonce + '">'
                        + '<button name="choice" value="cancel">' + self.tr("保留原绑定", "Keep current binding")
                        + '</button> <button name="choice" value="replace">' + self.tr("确认重新绑定", "Confirm replacement")
                        + '</button></form>')
                if s.install.status == "speaker_error":
                    return self.reply(503, self.tr(
                        "本机扬声器未就绪。请确认 Sendspin 端口可达。跨机器配对需使用证书受此 Mac 信任的 HTTPS 地址。可返回重试或取消勾选本机扬声器。",
                        "The host speaker is not ready. Check that the Sendspin port is reachable and remote Music Assistant uses trusted HTTPS. Go back to retry or clear the speaker option.")
                        + ' <a href="./">' + self.tr("返回", "Back") + '</a>')
                if s.install.status == "upgrade_busy":
                    return self.reply(409, self.tr("当前正在播放或五分钟内有定时任务，请在本次熏听结束后重试。",
                        "Playback is active or scheduled in the next five minutes. Retry after listening ends.")
                        + ' <a href="./">' + self.tr("返回", "Back") + '</a>')
                if s.install.status == "starting":
                    return self.reply(200, '<meta http-equiv="refresh" content="1"><h1>'+
                                      self.tr("正在启动熏听…","Starting English Listening…")+"</h1>")
                return self.reply(503, self.tr("启动失败，请检查 Docker 后重试。","Could not start. Check Docker and retry.")+
                                  ' <a href="./">'+self.tr("重试","Retry")+'</a>')
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError):
            return self.reply(503, self.tr("连接失败，请确认服务可用后重试。","Connection failed. Check the server and retry.")+' <a href="./">'+self.tr("重试","Retry")+'</a>')
        self.reply(404)

    def manual_page(self, fields, address="", *, error="", name=""):
        prefs = "".join(f'<input type="hidden" name="{key}" value="on">'
                        for key in ("start", "family_wifi", "host_speaker") if key in fields)
        safe = html.escape(address, quote=True)
        if name:
            body = ("<h1>" + self.tr("找到 Music Assistant", "Music Assistant found")
                    + "</h1><p><strong>" + html.escape(name) + "</strong></p><p>" + safe + "</p>"
                    + '<form method="post" action="connect">' + prefs
                    + f'<input type="hidden" name="manual" value="{safe}">'
                    + '<button class="primary">' + self.tr("确认连接", "Connect")
                    + '</button> <button formaction="manual" name="step" value="open">'
                    + self.tr("修改地址", "Edit address") + '</button></form>')
        else:
            body = ("<h1>" + self.tr("手动输入地址", "Enter address manually") + "</h1>"
                    + '<form method="post" action="manual">' + prefs + '<p><label>'
                    + self.tr("Music Assistant 地址", "Music Assistant address")
                    + f'<input type="text" name="address" inputmode="url" autocapitalize="none" spellcheck="false"'
                    + f' placeholder="http://music-assistant.local:8095" value="{safe}" required autofocus></label></p>'
                    + ('<p role="alert">' + error + '</p>' if error else "")
                    + '<button class="primary">' + self.tr("检查地址", "Check address") + '</button></form>')
        return self.reply(200, body + '<p><a href="./">' + self.tr("返回", "Back") + '</a></p>')

    def check_manual(self, fields):
        s = self.server
        s.manual = None
        address = fields.get("address", fields.get("manual", [""]))[0]
        if fields.get("step") == ["open"]:
            return self.manual_page(fields, address)
        try:
            base = manual_base(address)
        except ValueError:
            return self.manual_page(fields, address, error=self.tr("请输入有效的 Music Assistant 地址。",
                                                                   "Enter a valid Music Assistant address."))
        try:
            info = request(base + "/info")
            if (not isinstance(info, dict) or not isinstance(info.get("server_id"), str) or not info["server_id"]
                    or not isinstance(info.get("name"), str) or not info["name"].strip() or not info.get("server_version")):
                raise ValueError("Not Music Assistant")
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
            return self.manual_page(fields, address, error=self.tr("未能连接到该地址的 Music Assistant。请检查地址和端口。",
                "Could not find Music Assistant at this address. Check the address and port."))
        s.manual = (info["server_id"], base)
        return self.manual_page(fields, base, name=info["name"])

    def ma_account(self, error=""):
        return self.reply(200, "<h1>" + self.tr("连接本机 Music Assistant", "Connect local Music Assistant")
            + "</h1><p>" + self.tr("首次安装请创建音乐服务的管理员账号。继续上次安装时请使用原账号。",
                                    "Create an administrator account for the music service, or use the account from an interrupted setup.")
            + '</p><p role="alert">' + error + '</p><form method="post" action="ma-account"><p><label>'
            + self.tr("用户名", "Username") + ' <input name="username" autocomplete="username" required></label></p><p><label>'
            + self.tr("密码（至少 8 位）", "Password (at least 8 characters)")
            + ' <input name="password" type="password" minlength="8" autocomplete="new-password" required></label></p><button>'
            + self.tr("创建并连接", "Create and connect") + '</button></form>')

    def do_POST(self):
        s = self.server
        if not self.path_ok() or self.headers.get("Origin") != s.origin:
            return self.reply(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 1024:
                return self.reply(400)
            fields = parse_qs(self.rfile.read(size).decode())
            role = getattr(s, "role", "server")
            if role is None and self.path == s.prefix + "/role":
                selected = fields.get("role", [""])[0]
                if selected == "receiver":
                    s.role = selected
                    return self.reply(303, location=s.prefix + "/receiver")
                if selected == "server":
                    prepare_server()
                    s.role = selected
                    return self.reply(303, location=s.prefix + "/")
            if role == "receiver":
                return s.receiver.handle(self, self.path, fields)
            if (role != "server" or self.path not in {s.prefix + "/" + name for name in
                    ("connect", "manual", "install-ma", "ma-account", "access", "speaker-family")}
                    or s.install.config.exists() != (self.path in (s.prefix + "/access", s.prefix + "/speaker-family"))):
                return self.reply(403)
            if s.install.status in {"installing_ma", "starting"}:
                return self.reply(409)
            if self.path == s.prefix + "/speaker-family":
                if (s.install.status != "confirm_family" or not s.install.family_change
                        or not secrets.compare_digest(fields.get("nonce", [""])[0].encode(), s.install.family_nonce.encode())):
                    return self.reply(409)
                decision = fields.get("choice", [""])[0]
                if decision not in {"cancel", "replace"}:
                    return self.reply(400)
                approved = s.install.family_change.choice
                s.install.family_change = None
                s.install.family_nonce = ""
                if decision == "cancel":
                    s.install.status = "idle"
                    s.install.speaker_target = json.loads(s.install.pref.read_text()).get("speaker_target", "") if s.install.pref.exists() else ""
                    return self.reply(303, location=s.prefix + "/")
                # A new household supplies its own credential. Never offer the previous
                # MA's API token to the replacement, even if the host URL is identical.
                path = s.prefix + "/speaker-callback-" + secrets.token_urlsafe(24)
                s.install.family_callback = (path, approved)
                s.install.status = "authorizing_family"
                return self.reply(303, location=approved[2] + "/login?" + urlencode({
                    "return_url": s.origin + path, "device_name": "English Listening speaker"}))
            if self.path != s.prefix + "/ma-account":
                s.install.family_wifi = "family_wifi" in fields
                s.install.host_speaker = "host_speaker" in fields
            if self.path == s.prefix + "/manual":
                s.pending = None
                return self.check_manual(fields)
            if self.path == s.prefix + "/access":
                target = fields.get("speaker_target", [""])[0].strip()
                s.install.speaker_target = mac_host_speaker.pairing_base(manual_base(target)) if target else ""
                s.install.family_callback = None
                s.install.start()
                return self.reply(303, location=s.prefix + "/progress")
            if self.path == s.prefix + "/install-ma":
                if s.servers:
                    return self.reply(409)
                s.install.provision_ma("start" in fields)
                return self.reply(303, location=s.prefix + "/ma-progress")
            if self.path == s.prefix + "/ma-account":
                if s.install.status != "ma_account":
                    return self.reply(409)
                username, password = fields.get("username", [""])[0].strip(), fields.get("password", [""])[0]
                if not username or len(password) < 8:
                    return self.ma_account(self.tr("请输入用户名和至少 8 位的密码。",
                                                   "Enter a username and a password of at least 8 characters."))
                try:
                    mac_managed_ma.connect(s.install, s.install.managed_base,
                                           s.install.managed_info, username, password, request)
                except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
                    # Retain only the stage/error type; account data and tokens must stay private.
                    with (s.install.root/"build.log").open("a") as log:
                        print("Music Assistant account:", type(exc).__name__, file=log)
                    return self.ma_account(self.tr("未完成连接，请核对账号后重试。",
                                                   "Could not finish connecting. Check your account and retry."))
                s.install.start()
                return self.reply(303, location=s.prefix + "/progress")
            if "manual" in fields:
                base = fields["manual"][0]
                if not s.manual or s.manual[1] != base:
                    return self.manual_page(fields, base, error=self.tr("请重新检查地址。", "Check the address again."))
                server_id, base = s.manual
            else:
                idx = int(fields["server"][0])
                if not 0 <= idx < len(s.servers):
                    return self.reply(400)
                server_id, (_, base) = s.servers[idx]
            if s.install.host_speaker:
                try:
                    base = mac_host_speaker.pairing_base(base)
                except ValueError:
                    return self.manual_page(fields, base, error=self.tr(
                        "跨机器配对本机扬声器需要 HTTPS。请输入证书受此 Mac 信任的 Music Assistant 地址。",
                        "Pairing with a remote Music Assistant requires HTTPS. Enter its address with a certificate trusted by this Mac."))
            try:
                info = request(base + "/info")
                if not isinstance(info, dict) or info.get("server_id") != server_id:
                    raise ValueError("Service changed")
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                if "manual" in fields:
                    s.manual = None
                    return self.manual_page(fields, base, error=self.tr("服务已更改或离线，请重新检查地址。",
                        "The server changed or is offline. Check the address again."))
                return self.reply(409, self.tr("服务已更改，请重新查找。","Server changed. Restart discovery."))
            s.pending = (base, "start" in fields)
            return self.reply(303, location=base + "/login?" + urlencode({
                "return_url": s.origin+s.prefix+"/callback", "device_name": "English Listening Mac Installer"}))
        except (KeyError, ValueError, OSError, subprocess.SubprocessError):
            return self.reply(503, self.tr("无法连接所选服务。","Cannot connect to the selected server."))


def prepare_server():
    if FROZEN:
        prepare_docker()
    else:
        ctx = json.loads(output(["docker", "context", "inspect", "desktop-linux"]))[0]
        if not ctx["Endpoints"]["docker"]["Host"].startswith("unix:///"):
            sys.exit("Select local Docker Desktop. 请使用本机 Docker Desktop。")
        subprocess.run(DOCKER + ["desktop", "start", "--timeout", "180"], check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=Path.home() / "Library/Application Support/English Listening/standalone")
    args = parser.parse_args()
    os.umask(0o077)
    root = args.directory.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root/"installer.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("The installer is already open. 安装向导已打开。")
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.origin = f"http://127.0.0.1:{server.server_port}"
            server.prefix = "/" + secrets.token_urlsafe(32)
            server.install = Install(root)
            server.role = None
            server.receiver = ReceiverWizard(Install(root / "receiver-only"), request, discover_bonjour, manual_base)
            server.finished = False
            server.servers = []
            server.manual = None
            server.pending = None
            server.timeout = 2
            opener = os.environ.get("EL_BROWSER_OPENER", "/usr/bin/open")
            server.opener = opener
            subprocess.run([opener, server.origin + server.prefix + "/"], check=True)
            while not server.finished:
                server.handle_request()


if __name__ == "__main__":
    main()
