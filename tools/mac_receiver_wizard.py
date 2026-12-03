"""Receiver-only Mac setup. The family server owns plans and schedules."""
import contextlib
import html
import json
import secrets
import subprocess
import threading
from urllib.parse import parse_qs, urlencode, urlsplit

from bind_host_speaker import pairing_base
from mac_speaker_family import FamilyChange


class ReceiverWizard:
    def __init__(self, install, rpc, discover, normalize, configure=None, computer="Mac"):
        if configure is None:
            from mac_host_speaker import configure
        self.configure = configure
        self.computer = computer
        self.install = install
        self.rpc = rpc
        self.discover = discover
        self.normalize = normalize
        self.servers = []
        self.callback = None
        self.change = None
        self.error = None
        self.status = "idle"
        self.name = ""
        self.base = ""
        self.port = 8927

    def translate(self, h):
        def tr(zh, en):
            return h.tr(zh.format(computer=self.computer), en.format(computer=self.computer))
        return tr

    def page(self, h, *, error="", address=""):
        tr = self.translate(h)
        safe = html.escape
        choices = []
        remote_http = False
        for i, (_, (name, base)) in enumerate(self.servers):
            try:
                pairing_base(base)
            except ValueError:
                remote_http = True
                continue
            choices.append(f'<option value="{i}">{safe(name)} · {safe(base)}</option>')
        hint = (tr("发现了仅公布 HTTP 地址的服务。请输入它的 HTTPS 地址，证书须受此 {computer} 信任。",
                   "A discovered service advertises HTTP only. Enter its HTTPS address with a certificate trusted by this {computer}.")
                if remote_http else "")
        saved = self.install.data / "host-speaker.json"
        previous = ""
        if saved.exists():
            previous = ('<p>' + tr("已安装的扬声器", "Installed speaker") + ' · '
                        + safe(json.loads(saved.read_text())["name"]) + '</p>'
                        + '<form method="post" action="receiver-done"><button>'
                        + tr("完成", "Done") + '</button></form>')
        form = '<form method="post" action="receiver-connect">'
        found = (form + '<label>' + tr("家庭 Music Assistant", "Home Music Assistant")
                 + '<select name="server">' + ''.join(choices) + '</select></label> <button>'
                 + tr("连接", "Connect") + '</button></form>') if choices else ""
        return h.reply(200, '<h1>' + tr("将这台 {computer} 用作音箱", "Use this {computer} as a speaker") + '</h1>'
            + '<p>' + tr("计划和定时由家庭熏听服务器管理。接收端在这台 {computer} 登录后自动启动。",
                         "Your home listening server manages plans and schedules. The speaker starts when you log in to this {computer}.") + '</p>'
            + previous + ('<p role="alert">' + error + '</p>' if error else "") + found
            + ('<p>' + hint + '</p>' if hint else "")
            + form + '<label>' + tr("Music Assistant 地址", "Music Assistant address")
            + '<input name="address" required value="' + safe(address, quote=True)
            + '" placeholder="https://music.example.org"></label><details><summary>'
            + tr("高级设置", "Advanced") + '</summary><label>Sendspin '
            + tr("端口", "port") + '<input type="number" min="1" max="65535" name="port" value="'
            + str(self.port) + '"></label></details><button>' + tr("连接此地址", "Connect to this address")
            + '</button></form>')

    def login(self, h, approved):
        path = h.server.prefix + "/receiver-auth-" + secrets.token_urlsafe(24)
        self.callback = (path, approved)
        return h.reply(303, location=self.base + "/login?" + urlencode({
            "return_url": h.server.origin + path, "device_name": "English Listening speaker"}))

    def handle(self, h, path, fields=None):
        prefix = h.server.prefix
        tr = self.translate(h)
        if fields is None and self.callback and path == self.callback[0]:
            _, approved = self.callback
            self.callback = None
            session = parse_qs(urlsplit(h.path).query).get("code", [""])[0]
            if not session:
                return self.page(h, error=tr("未获得授权，请重新连接。", "Authorization missing. Connect again."))
            self.status = "working"
            threading.Thread(target=self.pair, args=(session, approved), daemon=True).start()
            return h.reply(303, location=prefix + "/receiver-progress")
        if path == prefix + "/receiver-progress" and fields is None:
            if self.status == "working":
                return h.reply(200, '<meta http-equiv="refresh" content="1"><h1>'
                    + tr("正在连接扬声器…", "Connecting the speaker…") + '</h1>')
            if self.status == "confirm" and self.change:
                return h.reply(200, '<h1>' + tr("更换家庭 Music Assistant？", "Change home Music Assistant?")
                    + '</h1><p>' + tr("原服务将失去此扬声器的配对权限。", "The previous server will lose its pairing.")
                    + '</p><p>' + html.escape(self.base) + '</p><p>' + tr("原公钥", "Previous public key")
                    + ' · ' + html.escape(self.change.previous) + '</p><p>' + tr("新公钥", "New public key")
                    + ' · ' + html.escape(self.change.candidate) + '</p><form method="post" action="receiver-confirm">'
                    + '<input type="hidden" name="nonce" value="' + self.nonce + '"><button name="choice" value="cancel">'
                    + tr("保留原绑定", "Keep current binding") + '</button> <button name="choice" value="replace">'
                    + tr("确认并重新授权", "Confirm and authorize") + '</button></form>')
            if self.status == "ready":
                h.server.finished = True
                return h.reply(200, '<h1>' + tr("扬声器已就绪", "Speaker ready") + '</h1><p>'
                    + html.escape(self.name) + '</p><p>' + tr(
                        "可关闭此页。在家庭熏听控制页的「计划设置 → 更换设备」中选择这台 {computer}。",
                        "You can close this page. In your home listening controls, choose this {computer} under Plan settings → Change device.") + '</p>')
            if self.error:
                return self.page(h, error=tr(*self.error), address=self.base)
            return self.page(h, error=tr("配对未完成。请检查网络、Sendspin 端口和 MA 管理员授权，然后重试。",
                "Pairing did not finish. Check the network, Sendspin port and MA administrator access, then retry."), address=self.base)
        if self.status == "working":
            return h.reply(409)
        if path == prefix + "/receiver" and fields is None:
            try:
                self.servers = self.discover()
            except (OSError, subprocess.SubprocessError):
                self.servers = []
            return self.page(h)
        if fields is None:
            return h.reply(404)
        if path == prefix + "/receiver-confirm":
            if not self.change or not secrets.compare_digest(fields.get("nonce", [""])[0], self.nonce):
                return h.reply(409)
            choice, self.change = self.change.choice, None
            self.status = "idle"
            if fields.get("choice") == ["replace"]:
                return self.login(h, choice)
            return self.page(h)
        if path == prefix + "/receiver-done" and (self.install.data / "host-speaker.json").is_file():
            h.server.finished = True
            return h.reply(200, tr("可以关闭安装向导。", "You can close the installer."))
        if path != prefix + "/receiver-connect":
            return h.reply(404)
        self.change = self.callback = None
        self.status = "idle"
        expected = None
        if "server" in fields:
            idx = int(fields["server"][0])
            if not 0 <= idx < len(self.servers):
                return h.reply(400)
            expected, (_, address) = self.servers[idx]
        else:
            address = fields.get("address", [""])[0]
        try:
            base = pairing_base(self.normalize(address))
        except ValueError:
            return self.page(h, address=address, error=tr(
                "请输入有效地址。跨机器配对需要 HTTPS，请填写证书受此 {computer} 信任的家庭 Music Assistant 地址。",
                "Enter a valid address. Remote pairing requires the home Music Assistant HTTPS address with a certificate trusted by this {computer}."))
        try:
            port = int(fields.get("port", ["8927"])[0])
            if not 1 <= port <= 65535:
                raise ValueError
            info = self.rpc(base + "/info")
            if not info.get("server_version") or not info.get("server_id") or expected and info["server_id"] != expected:
                raise ValueError
        except (AttributeError, ValueError, RuntimeError, OSError, subprocess.SubprocessError):
            return self.page(h, address=address, error=tr("连接失败，请检查地址、端口和证书。",
                "Connection failed. Check the address, port and certificate."))
        self.base, self.port = base, port
        return self.login(h, None)

    def pair(self, session, approved):
        self.error = None
        api = self.base + "/api"
        try:
            self.rpc(api, session, "players/all", {"return_unavailable": True})
            host = urlsplit(self.base).hostname
            endpoint = (f"[{host}]" if ":" in host else host) + f":{self.port}"
            self.install.data.mkdir(parents=True, mode=0o700, exist_ok=True)
            self.configure(self.install, self.base, endpoint, session, self.rpc,
                           approved=(approved, session) if approved else None, receiver_only=True)
            self.name = json.loads((self.install.data / "host-speaker.json").read_text())["name"]
            self.status = "ready"
        except FamilyChange as change:
            self.change = change
            self.nonce = secrets.token_urlsafe(24)
            self.status = "confirm"
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
            self.error = getattr(exc, "translations", None)
            self.status = "error"
        finally:
            with contextlib.suppress(Exception):
                self.rpc(api, session, "auth/logout")
