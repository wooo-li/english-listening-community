"""Provision the Music Assistant owned by one Mac wizard installation."""
import filecmp
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError

from mac_login import apply_agent
from mac_ma_network import compose_env, local_address, local_json, reconcile, save_manifest
from mac_package_runtime import ROOT, FROZEN

INTERNAL_URL = "http://managed-ma:8095"


def managed_settings(install, enabled):
    manifest = install.root / "managed-ma.json"
    if manifest.exists():
        info = json.loads(manifest.read_text())
        if "api_port" in info and "sendspin_port" in info:
            return info
    else:
        addr = local_address()
        with socket.socket() as probe:
            probe.bind((addr, 0))
            port = probe.getsockname()[1]
        info = {"address": addr, "stream_port": port, "autostart": enabled}

    # Older installations already handed these loopback addresses to the user
    # and receiver. Keep them even if Docker has since remapped its random ports.
    pref = json.loads(install.pref.read_text()) if install.pref.exists() else {}
    base = pref.get("ma_host_url", "")
    api = re.fullmatch(r"http://127\.0\.0\.1:(\d+)", base)
    if api:
        info.setdefault("api_port", int(api[1]))
    pin = install.root / "host-speaker" / "family.json"
    if api and pin.exists() and not pref.get("speaker_target"):
        family = json.loads(pin.read_text())
        endpoint = re.fullmatch(r"127\.0\.0\.1:(\d+)", family.get("endpoint", ""))
        if endpoint and family.get("base") == base:
            info.setdefault("sendspin_port", int(endpoint[1]))

    used = {info[key] for key in ("stream_port", "api_port", "sendspin_port") if key in info}
    for key in ("api_port", "sendspin_port"):
        if key not in info:
            while True:
                with socket.socket() as probe:
                    probe.bind(("127.0.0.1", 0))
                    port = probe.getsockname()[1]
                if port not in used:
                    info[key] = port
                    used.add(port)
                    break
    save_manifest(manifest, info)
    return info


def provision(install, enabled):
    managed_settings(install, enabled)
    install.audio.mkdir(mode=0o700, exist_ok=True)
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
    # launchd runs after the installer has closed and the DMG may be ejected.
    compose_file = folder / "compose.ma-mac.yaml"
    shutil.copyfile(ROOT / "compose.ma-mac.yaml", compose_file)
    docker = shutil.which("docker")
    if FROZEN:
        network_runner = [str(helper), "--managed-network"]
    else:
        network_script = folder / "mac_ma_network.py"
        shutil.copyfile(Path(__file__).with_name(network_script.name), network_script)
        network_runner = ["/usr/bin/python3", str(network_script)]
    base, info = reconcile(install.root, docker, compose_file, opening=True)
    apply_agent("org.english-listening." + install.project + ".network", dict(
        ProgramArguments=network_runner + [str(install.root), docker],
        RunAtLoad=True, StartInterval=20))
    return base, info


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
