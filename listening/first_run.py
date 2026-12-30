"""First boot for graphical Linux/NAS installations. Never mounts the Docker socket."""
import asyncio
import contextlib
import html
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import time
from urllib.parse import urlencode, urlsplit

from aiohttp import ClientSession, ClientTimeout, web
from zeroconf import IPVersion, ServiceBrowser, ServiceListener, Zeroconf

from cuckoocue.platform import CONTAINER
from listening.config import Config, _url
from listening.setup_library import ensure_audio_provider

DATA = CONTAINER.data_dir
CONFIG = CONTAINER.config_file
IDENTITY = Path("/run/cuckoocue/server-id")
PORT = 19098
WINDOWS = os.environ.get("CC_DESKTOP") == "windows"
LOCAL_MA = "http://managed-ma:8095" if WINDOWS else "http://127.0.0.1:8095"
REQUESTS = Path("/run/cuckoocue-requests")
MA_KIT = Path(__file__).parent / "Music-Assistant.compose.yaml"


def lan_host(host):
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return (host == "localhost" or host.endswith(".local") or "." not in host) and all(
            char.isalnum() or char in ".-" for char in host)
    return addr.is_private and not (addr.is_link_local or addr.is_unspecified or addr.is_multicast)


def endpoint(raw):
    raw = raw.strip()
    if "://" not in raw:
        raw = "http://" + raw
        if urlsplit(raw).port is None:
            raw += ":8095"
    base = _url(raw, "MA", root=True)
    if not lan_host(urlsplit(base).hostname):
        raise ValueError("local network address required")
    return base


async def request_json(client, url, payload=None, token=None, *, timeout=8):
    headers = {"Authorization": "Bearer " + token} if token else {}
    async with client.request("POST" if payload is not None else "GET", url, json=payload,
                              headers=headers, allow_redirects=False, timeout=ClientTimeout(total=timeout)) as resp:
        if resp.status != 200:
            raise ValueError("Music Assistant rejected request")
        data = await resp.json(content_type=None)
    if isinstance(data, dict) and ("error_code" in data or data.get("success") is False):
        raise ValueError("Music Assistant rejected request")
    return data


async def rpc(client, base, token, command, args=None):
    data = await request_json(client, base + "/api", {
        "message_id": secrets.token_hex(8), "command": command, "args": args or {}}, token,
        timeout=120 if command.startswith("config/") else 30)
    return data["result"] if isinstance(data, dict) and "result" in data and "message_id" in data else data


async def info(client, base):
    data = await request_json(client, base + "/info")
    if not isinstance(data, dict) or not data.get("server_id") or not data.get("server_version"):
        raise ValueError("Music Assistant information unavailable")
    return data


class Discovery(ServiceListener):
    def __init__(self):
        self.addresses = set()

    def add_service(self, zc, kind, name):
        record = zc.get_service_info(kind, name, timeout=900)
        if record:
            for host in record.parsed_addresses(IPVersion.V4Only):
                if lan_host(host):
                    self.addresses.add(f"http://{host}:{record.port}")

    update_service = add_service

    def remove_service(self, zc, kind, name):
        pass


def discover():
    listener = Discovery()
    with Zeroconf(ip_version=IPVersion.V4Only) as zc:
        browser = ServiceBrowser(zc, "_mass._tcp.local.", listener)
        time.sleep(1.6)
        browser.cancel()
    return sorted(listener.addresses)


def windows_candidates():
    # The host resolves DNS-SD on the household network outside Docker Desktop.
    addresses = ["http://host.docker.internal:8095"]
    try:
        for value in (REQUESTS / "discovered.txt").read_text(encoding="utf-8-sig").splitlines()[:32]:
            with contextlib.suppress(ValueError):
                addresses.append(endpoint(value))
    except OSError:
        pass
    return addresses


def windows_music_progress(zh):
    """Read the native installer's language-neutral progress snapshot."""
    try:
        snapshot = REQUESTS / "music-progress"
        if time.time() - snapshot.stat().st_mtime > 30:
            return ("请确认 Windows 安装向导仍然开着，再等待新的进度。"
                    if zh else "Check that the Windows installer is still open, then wait for an update.")
        values = snapshot.read_text(encoding="ascii").split()
        stage, size, elapsed, quiet = values[:4]
        total = int(values[4]) if len(values) == 5 else 0
        size, elapsed, quiet = int(size), int(elapsed), int(quiet)
        if min(size, elapsed, quiet) < 0:
            return None
        label = {
            "prepare": ("正在准备 Music Assistant", "Preparing Music Assistant"),
            "download": ("正在下载 Music Assistant", "Downloading Music Assistant"),
            "start": ("正在启动 Music Assistant", "Starting Music Assistant"),
        }[stage][0 if zh else 1]
    except (OSError, ValueError, KeyError):
        return None
    parts = [label]
    if stage == "download" and size == 0:
        if total > 0:
            parts.append(("预计 " if zh else "Estimated size: ") + f"{total / 1_000_000:.1f} MB")
        parts.append("正在等待 Docker 报告下载量" if zh else "Waiting for Docker to report downloaded bytes")
    elif stage == "download" and total > 0 and size <= total:
        percent = 100 * size // total
        received = f"{(size + 999) // 1000} kB" if size < 100_000 else f"{size / 1_000_000:.1f}"
        amount = received + " / " + ("预计 " if zh else "est. ") + f"{total / 1_000_000:.1f} MB"
        share = f"{percent}%" if percent else "<1%"
        parts.append(f"已下载 {amount}（{share}）" if zh else f"Downloaded {amount} ({share})")
    elif size:
        amount = f"{(size + 999) // 1000} kB" if size < 100_000 else f"{size / 1_000_000:.1f} MB"
        parts.append(("已下载 " if zh else "Downloaded ") + amount)
    parts.append(("已用时 " if zh else "Elapsed ") + f"{elapsed // 60}:{elapsed % 60:02d}")
    if quiet >= 60 and (stage != "download" or size > 0):
        parts.append("暂时没有新的进度。若一直没有变化，请检查网络和 Docker Desktop 的代理设置。"
                     if zh else "No new progress yet. If this continues, check your connection and Docker Desktop proxy settings.")
    return " · ".join(parts)


def windows_browser_base(base):
    parsed = urlsplit(base)
    if parsed.hostname == "managed-ma":
        return "http://127.0.0.1:" + os.environ["CC_MA_BROWSER_PORT"]
    if parsed.hostname == "host.docker.internal":
        return f"{parsed.scheme}://127.0.0.1:{parsed.port or (443 if parsed.scheme == 'https' else 80)}"
    return base


def save_config(config):
    with tempfile.NamedTemporaryFile(mode="w", dir=DATA, delete=False) as out:
        try:
            json.dump(config, out)
            out.flush()
            os.fsync(out.fileno())
            Config.load(Path(out.name))
            os.link(out.name, CONFIG)  # First successful installation wins.
        finally:
            Path(out.name).unlink(missing_ok=True)


class Wizard:
    def __init__(self, client):
        self.client = client
        self.sessions = {}
        self.finished = asyncio.Event()
        self.install_lock = asyncio.Lock()

    def session(self, req):
        now = time.monotonic()
        self.sessions = {k: v for k, v in self.sessions.items() if now - v["seen"] < 1800}
        key = req.cookies.get("cc_first_run")
        if key not in self.sessions:
            if len(self.sessions) >= 128:
                raise web.HTTPServiceUnavailable()
            key = secrets.token_urlsafe(32)
            self.sessions[key] = {"csrf": secrets.token_urlsafe(32)}
        state = self.sessions[key]
        state["seen"] = now
        return key, state

    async def finish(self, req, state, token, managed=False):
        base = state["base"]
        long_token = None
        async with self.install_lock:
            try:
                if CONFIG.exists():
                    raise ValueError("Already installed")
                provider = "builtin"
                if managed:
                    loop = asyncio.get_running_loop()
                    def call(url, session, command, args=None):
                        task = rpc(self.client, base, session, command, args)
                        return asyncio.run_coroutine_threadsafe(task, loop).result(125)
                    if WINDOWS and os.environ.get("CC_STREAM_IP"):
                        await rpc(self.client, base, token, "config/core/save", {"domain": "streams", "values": {
                            "publish_ip": os.environ["CC_STREAM_IP"], "bind_port": int(os.environ["CC_STREAM_PORT"])}})
                    if not (await info(self.client, base)).get("onboard_done"):
                        await rpc(self.client, base, token, "config/onboard_complete")
                    provider = await asyncio.to_thread(ensure_audio_provider, base, token, call)
                await rpc(self.client, base, token, "music/playlists/library_items", {"limit": 1})
                long_token = await rpc(self.client, base, token, "auth/token/create", {"name": "CuckooCue"})
                if not isinstance(long_token, str) or not long_token:
                    raise ValueError("Missing token")
                await rpc(self.client, base, long_token, "music/playlists/library_items", {"limit": 1})
                public = str(req.url.origin())
                if not WINDOWS and urlsplit(public).hostname in ("localhost", "127.0.0.1") and base != LOCAL_MA:
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                        probe.connect((urlsplit(base).hostname, urlsplit(base).port or 80))
                        public = f"http://{probe.getsockname()[0]}:{PORT}"
                save_config(dict(auth_mode="local", host="0.0.0.0", port=PORT, ma_url=base,
                                 ma_token=long_token, provider_id=provider, public_url=public,
                                 timezone=state.get("timezone") or "UTC"))
                (DATA / ".onboarding").unlink(missing_ok=True)
                self.finished.set()
            except Exception:
                if isinstance(long_token, str):
                    with contextlib.suppress(Exception):
                        await rpc(self.client, base, long_token, "auth/logout")
                raise
            finally:
                with contextlib.suppress(Exception):
                    await rpc(self.client, base, token, "auth/logout")

    async def page(self, req):
        host = req.url.host
        if not host or not lan_host(host):
            raise web.HTTPForbidden()
        if WINDOWS:
            if host != "127.0.0.1":
                raise web.HTTPForbidden()
            launch_key = (REQUESTS / "launch.key").read_text().strip()
            if len(launch_key) < 32:
                raise web.HTTPServiceUnavailable()
            if req.path.startswith("/launch/") and secrets.compare_digest(req.path[8:], launch_key):
                redirect = web.HTTPSeeOther(location="/?lang=" + ("zh" if req.query.get("lang") == "zh" else "en"))
                redirect.set_cookie("cc_windows_setup", launch_key, httponly=True, samesite="Lax")
                raise redirect
            if not secrets.compare_digest(req.cookies.get("cc_windows_setup", ""), launch_key):
                raise web.HTTPForbidden(text="请从开始菜单打开布谷铃。 Open CuckooCue from the Start menu.")
        key, state = self.session(req)
        lang = req.query.get("lang")
        if lang in ("zh", "en"):
            state["lang"] = lang
        zh = state.get("lang", req.headers.get("Accept-Language", "en")[:2]) == "zh"
        T = lambda cn, en: cn if zh else en
        def button(path, name):
            return f'<button formaction="{path}">{name}</button>'
        def field(name, label, kind="text", value=""):
            return f'<label>{label}<input name="{name}" type="{kind}" value="{html.escape(value, quote=True)}" required></label>'
        async def owned():
            expected = IDENTITY.read_text().strip()
            details = await info(self.client, LOCAL_MA)
            if not expected or details["server_id"] != expected:
                raise ValueError("Managed instance unavailable")
            return details

        route = req.path
        msg = ""
        body = ""
        refresh = ""
        if req.method == "POST":
            values = await req.post()
            if req.headers.get("Origin") != str(req.url.origin()) or values.get("csrf") != state["csrf"]:
                raise web.HTTPForbidden()
            from zoneinfo import ZoneInfo
            with contextlib.suppress(ValueError, KeyError):
                zone = str(values.get("timezone") or "UTC")
                ZoneInfo(zone)
                state["timezone"] = zone
        try:
            if route == "/":
                async def check(base):
                    try:
                        return base, await info(self.client, base)
                    except Exception:
                        return base, None
                try:
                    candidates = await asyncio.to_thread(discover)
                except OSError:
                    candidates = []
                if WINDOWS:
                    candidates.extend(windows_candidates())
                matches = {}
                for base, data in await asyncio.gather(*(check(b) for b in [LOCAL_MA, *candidates])):
                    if data:
                        matches.setdefault(data["server_id"], (base, data))
                title = T("连接家庭音乐服务", "Connect your home music service")
                msg = T("Music Assistant 帮你找到播放列表和音箱。", "Music Assistant connects your playlists and speakers.")
                state["choices"] = {}
                for server_id, (base, data) in matches.items():
                    if base == LOCAL_MA and (not data.get("onboard_done") or (DATA / ".onboarding").exists()):
                        with contextlib.suppress(OSError, ValueError):
                            await owned()
                            body += button("/managed", T("继续新装音乐服务", "Continue music service setup"))
                            continue
                    state["choices"][server_id] = base
                    body += '<button formaction="/connect" name="server" value="'+html.escape(server_id,quote=True)+'">'+T("连接", "Connect")+' · '+html.escape(str(data.get("name") or base))+'</button>'
                if not matches:
                    msg += T(" 没有自动找到服务。", " No service was found.")
                if all(base != LOCAL_MA for base, _ in matches.values()):
                    body += button("/install", T("帮我安装", "Install for me"))
                body += button("/manual", T("手动输入地址", "Enter address manually"))
            elif route == "/manual":
                title = T("输入已有服务的地址", "Enter the existing service address")
                body = field("address", T("音乐服务地址", "Music service address"), value=state.get("manual","")) + button("/connect", T("检查并连接", "Check and connect"))
            elif route == "/connect" and req.method == "POST":
                if "address" in values:
                    state["manual"] = str(values["address"])
                    base = endpoint(state["manual"])
                    if WINDOWS and urlsplit(base).hostname in ("localhost", "127.0.0.1"):
                        base = base.replace(urlsplit(base).hostname, "host.docker.internal", 1)
                else:
                    base = state["choices"][values["server"]]
                data = await info(self.client, base)
                if "address" not in values and data["server_id"] != values["server"]:
                    raise ValueError("Service identity changed")
                state.update(base=base, identity=data["server_id"], nonce=secrets.token_urlsafe(32))
                browser_base = base if urlsplit(base).hostname not in ("localhost","127.0.0.1") else f"{req.scheme}://{req.url.host}:{urlsplit(base).port or 8095}"
                if WINDOWS:
                    browser_base = windows_browser_base(base)
                location = browser_base + "/login?" + urlencode({
                    "return_url": str(req.url.origin())+"/callback/"+state["nonce"], "device_name": "CuckooCue"})
                raise web.HTTPSeeOther(location=location, headers={"Referrer-Policy":"no-referrer"})
            elif route.startswith("/callback/") and req.method == "GET":
                if not state.get("nonce") or route != "/callback/"+state.pop("nonce"):
                    raise web.HTTPForbidden()
                if (await info(self.client, state["base"]))["server_id"] != state["identity"]:
                    raise ValueError("Service identity changed")
                await self.finish(req, state, req.query["code"])
                title, refresh = T("正在打开布谷铃…", "Opening CuckooCue…"), READY_SCRIPT
            elif route in ("/install", "/wait"):
                desktop = (os.environ.get("CC_DESKTOP") == "1" and req.remote in ("127.0.0.1", "::1"))
                desktop = desktop or WINDOWS
                requests = REQUESTS
                if desktop and route == "/install" and req.method == "POST":
                    if WINDOWS:
                        (requests / "music-progress").unlink(missing_ok=True)
                    (requests / "failed").unlink(missing_ok=True)
                    (requests / "install-music").touch(mode=0o600)
                    raise web.HTTPSeeOther(location="/wait")
                title = T("安装 Music Assistant", "Install Music Assistant")
                msg = (T("将在这台电脑上安装音乐服务。", "Install the music service on this computer.") if desktop else
                       T("下载部署文件，在 NAS 容器管理器中导入为另一个应用。部署后回到此页。", "Download this file and import it as a separate app in your NAS container manager. Return here after deploying."))
                if route == "/wait":
                    try:
                        await owned()
                    except Exception:
                        if desktop and (requests / "failed").exists():
                            if WINDOWS:
                                msg = T("音乐服务未能启动。请检查网络和 Docker Desktop 的代理设置，再回到安装窗口点「重试」。",
                                        "The music service could not start. Check your connection and Docker Desktop proxy settings, then select Retry in the installer.")
                            else:
                                raise ValueError("Deployment failed")
                        else:
                            refresh = '<meta http-equiv="refresh" content="3;url=/wait">'
                            msg = (windows_music_progress(zh) if WINDOWS else None) or T(
                                "正在等待这台主机的新服务就绪…", "Waiting for the new service on this host…")
                    else:
                        raise web.HTTPSeeOther(location="/managed")
                else:
                    link = "/Music-Assistant.compose.yaml"
                    body = (button("/install", T("帮我安装","Install for me")) if desktop else
                            f'<a class="action" href="{link}">'+T("下载音乐服务部署文件","Download music service file")+'</a> <a href="/wait">'+T("已部署，继续","Continue after deployment")+'</a>')
            elif route == "/managed":
                await owned()
                title = T("设置音乐服务管理员", "Set up the music service administrator")
                msg = T("中断后可用同一组账号继续。", "If setup was interrupted, enter the same credentials to resume.")
                body = field("username",T("管理员用户名","Admin username")) + field("password",T("管理员密码","Admin password"),"password") + button("/enroll", T("创建并连接","Create and connect"))
            elif route == "/enroll" and req.method == "POST":
                await owned()
                state["base"] = LOCAL_MA
                (DATA / ".onboarding").touch(mode=0o600)
                creds = {k:str(values[k]) for k in ("username","password")}
                creds["device_name"] = "CuckooCue"
                try:
                    result = await request_json(self.client, LOCAL_MA+"/setup", creds)
                    token = result["token"]
                except ValueError:
                    result = await rpc(self.client, LOCAL_MA, None, "auth/login", dict(creds,provider_id="builtin"))
                    token = result["access_token"]
                await self.finish(req,state,token,managed=True)
                title, refresh = T("正在打开布谷铃…", "Opening CuckooCue…"), READY_SCRIPT

            else:
                raise web.HTTPNotFound()
        except web.HTTPException:
            raise
        except Exception:
            title = T("设置尚未完成", "Setup is incomplete")
            msg = T("请检查音乐服务地址、账号及服务状态，然后重试。", "Check the music service address, credentials and availability, then retry.")
            back = {"/connect":"/manual","/enroll":"/managed","/managed":"/wait"}.get(route,"/")
            body = '<a href="'+back+'">'+T("返回重试","Go back and retry")+'</a>'
        language_link = "en" if zh else "zh"
        language_path = route if route in ("/","/manual","/install","/wait","/managed") else "/"
        page = TEMPLATE.format(lang="zh-CN" if zh else "en", refresh=refresh, title=title, msg=html.escape(msg), body=body,
                               csrf=state["csrf"],brand=T("布谷铃 · CuckooCue","CuckooCue"),
                               preference=("zh-Hans" if zh else "en") if "lang" in state else "", language_link=language_path+"?lang="+language_link,language=T("English","简体中文"))
        response = web.Response(text=page,content_type="text/html",headers={"Cache-Control":"no-store","Referrer-Policy":"same-origin",
            "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"})
        response.set_cookie("cc_first_run",key,httponly=True,samesite="Lax",secure=req.secure)
        return response


# Keep the waiting page on screen while the same port hands over to the controls.
READY_SCRIPT = """<script>history.replaceState(null,'','/');
async function ready(){try{const r=await fetch('/auth/status',{cache:'no-store'});
if(typeof (await r.json()).configured==='boolean'){location.replace('/');return;}}catch{}
setTimeout(ready,750);}setTimeout(ready,750);</script>"""

TEMPLATE = """<!doctype html><html lang="{lang}"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">{refresh}
<title>{title} · CuckooCue</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#f8f5ed;color:#372d25;font:17px/1.5 system-ui}}
main{{max-width:40rem;margin:6vh auto;padding:clamp(1rem,4vw,2rem);background:#fffdf8;border:1px solid #ddd2c1;border-radius:16px}}
header{{display:flex;align-items:center;justify-content:space-between;color:#954b35}}h1{{font-size:1.65rem}}form{{display:grid;gap:.8rem}}
input,button,.action{{font:inherit;padding:.65rem .85rem;border:1px solid #d4c6b4;border-radius:8px}}input{{width:100%}}
button,.action{{background:#954b35;color:white;text-align:center;cursor:pointer}}button[formaction="/manual"]{{background:transparent;color:#8d442f}}a{{color:#8d442f}}label{{display:grid;gap:.25rem}}</style>
<main><header><strong>{brand}</strong><a href="{language_link}">{language}</a></header><h1>{title}</h1><p>{msg}</p>
<form method=post><input type=hidden name=csrf value="{csrf}"><input type=hidden id=tz name=timezone>{body}</form></main>
<script>if ('{preference}') try {{ localStorage.setItem('english-listening.locale','{preference}') }} catch {{}};document.querySelector('#tz').value=Intl.DateTimeFormat().resolvedOptions().timeZone</script></html>"""


async def run():
    DATA.mkdir(exist_ok=True)
    if CONFIG.exists():
        return
    async with ClientSession(timeout=ClientTimeout(total=8)) as client:
        wizard = Wizard(client)
        app = web.Application(client_max_size=8192)
        app.router.add_get("/health", lambda _: web.json_response({"status":"setup"}))
        app.router.add_get("/Music-Assistant.compose.yaml",lambda _:web.FileResponse(MA_KIT,headers={
            "Content-Disposition":'attachment; filename="Music-Assistant.compose.yaml"'}))
        app.router.add_route("*","/{rest:.*}",wizard.page)
        runner = web.AppRunner(app,access_log=None)
        await runner.setup()
        await web.TCPSite(runner,"0.0.0.0",PORT).start()
        await wizard.finished.wait()
        await asyncio.sleep(1)
        await runner.cleanup()


if __name__ == "__main__":
    from listening import __version__
    from cuckoocue.container_home import household
    if not CONFIG.exists():
        # Do not advertise setup readiness or connect MA with a broken image.
        from listening.app import check_system_audio
        try:
            check_system_audio()
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    with household(DATA, wizard=True) if __version__.startswith("5.") else contextlib.nullcontext():
        asyncio.run(run())
    os.execv(sys.executable,[sys.executable,"-m","listening","--config",str(CONFIG)])
