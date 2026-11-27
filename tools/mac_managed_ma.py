"""Provision the Music Assistant owned by one Mac wizard installation."""
import filecmp
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from mac_login import apply_agent

from mac_package_runtime import ROOT, FROZEN
import sys
DOCKER = ["docker", "--context", "desktop-linux"]
INTERNAL_URL = "http://managed-ma:8095"


def local_address():
    routes = subprocess.check_output(["/sbin/route", "-n", "get", "default"], text=True)
    primary = re.search(r"interface:\s+(\w+)", routes)
    interfaces = subprocess.check_output(["/sbin/ifconfig", "-l"], text=True).split()
    names = ([primary[1]] if primary else []) + interfaces
    for name in dict.fromkeys(names):
        if not re.fullmatch(r"en\d+", name):
            continue
        ip = subprocess.run(["/usr/sbin/ipconfig", "getifaddr", name], capture_output=True, text=True)
        if ip.returncode == 0 and ip.stdout.strip():
            return ip.stdout.strip()
    raise RuntimeError("Connect the Mac to the household network")


def compose_env(info):
    return {"MA_LAN_IP": info["address"], "MA_STREAM_PORT": str(info["stream_port"])}


def provision(install, enabled):
    manifest = install.root / "managed-ma.json"
    if not manifest.exists():
        addr = local_address()
        with socket.socket() as probe:
            probe.bind((addr, 0))
            port = probe.getsockname()[1]
        info = {"address": addr, "stream_port": port, "autostart": enabled}
        tmp = manifest.with_suffix(".new")
        tmp.write_text(json.dumps(info))
        tmp.replace(manifest)
    info = json.loads(manifest.read_text())
    install.audio.mkdir(mode=0o700, exist_ok=True)
    env = dict(os.environ, AUDIO_DIR=str(install.audio),
               EL_RESTART_POLICY="unless-stopped" if info["autostart"] else "no")
    compose = DOCKER + ["compose", "--env-file", "/dev/null", "-p", install.project,
                        "-f", str(ROOT/"compose.ma-mac.yaml")]
    env.update(compose_env(info))
    with (install.root/"build.log").open("a") as log:
        subprocess.run(compose + ["up", "-d", "managed-ma"], env=env,
                       stdout=log, stderr=log, timeout=600, check=True)
    def query(*args):
        return subprocess.check_output(compose + list(args), env=env, text=True, timeout=15).strip()
    endpoint = query("port", "managed-ma", "8095")
    if not re.fullmatch(r"127\.0\.0\.1:\d+", endpoint):
        raise RuntimeError("Expected a loopback Music Assistant")
    base = "http://" + endpoint
    # Install before MA loads DLNA so the initial renderer search reaches the LAN.
    container = query("ps", "-q", "managed-ma")
    if not re.fullmatch("[0-9a-f]{12,64}", container):
        raise RuntimeError("Missing managed container")
    folder = install.root/"discovery"
    folder.mkdir(mode=0o700, exist_ok=True)
    changed = False
    for script in ("host.py", "guest.py"):
        src = ROOT/"tools/v2-feasibility/macos-discovery"/script
        dst = folder/script
        if not dst.exists() or dst.read_bytes() != src.read_bytes():
            shutil.copyfile(src, dst)
            changed = True
    label = "org.english-listening." + install.project + ".discovery"
    runner = ["/usr/bin/python3", str(folder/"host.py")]
    if FROZEN:
        # launchd must still work after the installer disk has been ejected.
        helper = folder / "discovery-helper"
        if not helper.exists() or not filecmp.cmp(sys.executable, helper, shallow=False):
            tmp = helper.with_suffix(".new")
            shutil.copy2(sys.executable, tmp)
            tmp.replace(helper)
            changed = True
        runner = [str(helper), "--discover"]
    apply_agent(label, dict(ProgramArguments=runner + [
                "--docker", shutil.which("docker"), "--container", install.project+"-managed-ma-1",
                "--log-file", str(folder/"discovery.log")], RunAtLoad=True,
                KeepAlive=True, ThrottleInterval=5), reload=changed)
    deadline = time.monotonic() + 120
    while True:
        try:
            if local_json(base, "/info").get("server_id"):
                return base, info
        except (OSError, ValueError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("Music Assistant did not become ready")
        time.sleep(.5)


def local_json(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = Request(base+path, data=data, headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({})).open(req, timeout=8) as res:
        return json.load(res)


def wait_for_renderers(base, token, rpc, timeout=30):
    # MA registers devices asynchronously after onboarding. Give replies from
    # the same search time to settle before the controls take their snapshot.
    end = time.monotonic() + timeout
    last_seen = set()
    stable_since = 0
    while time.monotonic() < end:
        try:
            players = rpc(base + "/api", token, "players/all", {"return_unavailable": False})
            ready = {p["player_id"] for p in players if p.get("available") and
                     any(proto.get("protocol_domain") == "dlna" and proto.get("available")
                         for proto in p.get("output_protocols", []))}
            if ready != last_seen:
                last_seen, stable_since = ready, time.monotonic()
            if ready and time.monotonic() - stable_since >= 2:
                return
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            pass
        time.sleep(.5)


def ensure_audio_provider(base, session, rpc):
    """Reuse the music provider for our shared mount, including on a setup retry."""
    def call(command, **args):
        return rpc(base + "/api", session, command, args)

    def await_form(step):
        end = time.monotonic() + 45
        while step.get("type") == "progress":
            if time.monotonic() >= end:
                raise RuntimeError("Music library setup timed out")
            time.sleep(.25)
            step = call("config/flows/get", flow_id=step["flow_id"])
        return step

    domain = "filesystem_local"
    folder = "/media/english"
    for provider in call("config/providers", provider_domain=domain):
        if not provider.get("enabled"):
            continue
        step = await_form(call("config/providers/reconfigure", instance_id=provider["instance_id"]))
        if step.get("type") != "form":
            raise RuntimeError("Cannot inspect local music library")
        try:
            values = {entry["key"]: entry.get("value") or entry.get("default_value")
                      for entry in step["entries"]}
            if values.get("path") == folder and values.get("content_type") == "music":
                return provider["instance_id"]
        finally:
            call("config/flows/abort", flow_id=step["flow_id"])

    step = await_form(call("config/providers/setup", provider_domain=domain))
    if step.get("type") != "form":
        raise RuntimeError("Local music library setup is unavailable")
    step = await_form(call("config/flows/submit", flow_id=step["flow_id"],
                           values={"path": folder, "content_type": "music"}))
    instance = (step.get("result") or {}).get("instance_id")
    if step.get("type") != "finish" or not instance:
        raise RuntimeError("Local music library setup did not finish")
    return instance


def connect(install, base, info, username, password, rpc):
    # Resume onboarding with the same account after interruption, even if the
    # admin was created before the listening-service configuration was written.
    credentials = dict(username=username, password=password, device_name="English Listening Mac")
    try:
        result = local_json(base, "/setup", credentials)
        session = result["token"]
    except HTTPError as err:
        if err.code not in (400, 409):
            raise
        result = rpc(base+"/api", None, "auth/login", dict(credentials, provider_id="builtin"))
        session = result["access_token"]
    try:
        rpc(base+"/api", session, "config/core/save", {"domain": "streams", "values": {
            "publish_ip": info["address"], "bind_port": info["stream_port"]}})
        if not local_json(base, "/info").get("onboard_done"):
            rpc(base+"/api", session, "config/onboard_complete")
        provider_id = ensure_audio_provider(base, session, rpc)
        install.authorize(base, session, info["autostart"], internal_url=INTERNAL_URL, provider_id=provider_id)
    finally:
        # authorize also closes sessions on the existing-server path.
        if not install.config.exists():
            try:
                rpc(base+"/api", session, "auth/logout")
            except (OSError, RuntimeError, subprocess.SubprocessError):
                pass
