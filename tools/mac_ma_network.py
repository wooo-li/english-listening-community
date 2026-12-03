"""Maintain the LAN stream address of a wizard-owned Music Assistant on Mac."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import ProxyHandler, Request, build_opener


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
    return {"MA_LAN_IP": info["address"], "MA_STREAM_PORT": str(info["stream_port"]),
            "MA_API_PORT": str(info["api_port"]), "MA_SENDSPIN_PORT": str(info["sendspin_port"])}


def local_json(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = Request(base+path, data=data, headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({})).open(req, timeout=8) as res:
        return json.load(res)


def save_manifest(path, info):
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(info))
    tmp.replace(path)


def update_streams(base, token, info):
    body = json.dumps({"message_id": "managed-network", "command": "config/core/save",
                       "args": {"domain": "streams", "values": {
                           "publish_ip": info["address"], "bind_port": info["stream_port"]}}}).encode()
    req = Request(base + "/api", data=body, headers={"Content-Type": "application/json",
                                                     "Authorization": "Bearer " + token})
    with build_opener(ProxyHandler({})).open(req, timeout=20) as res:
        raw = res.read()
    if raw:
        reply = json.loads(raw)
        if isinstance(reply, dict) and reply.get("error_code"):
            raise RuntimeError("MA rejected the stream address update")


def reconcile(root, docker, compose_file, *, opening=False):
    manifest = root / "managed-ma.json"
    info = json.loads(manifest.read_text())
    address = local_address()
    base = "http://127.0.0.1:" + str(info["api_port"])
    changed = address != info["address"] or info.get("network_update_pending", False)
    if not opening and not changed:
        return base, info

    project = "el-mac-" + hashlib.sha256(os.fsencode(root)).hexdigest()[:12]
    cli = [docker, "--context", "desktop-linux"]
    name = project + "-managed-ma-1"
    if not opening:
        # Respect an intentionally stopped service. A stale host-IP bind error
        # at login can leave Docker unable to start the managed container.
        raw = subprocess.check_output(cli + ["inspect", "--format", "{{json .State}}", name],
                                      text=True, stderr=subprocess.DEVNULL, timeout=8)
        state = json.loads(raw)
        failed_bind = info["autostart"] and "assign requested address" in state.get("Error", "").lower()
        if not state["Running"] and not failed_bind:
            return base, info

    if changed and not info.get("network_update_pending"):
        info["network_update_pending"] = True
        save_manifest(manifest, info)
    desired = dict(info, address=address)
    env = dict(os.environ, AUDIO_DIR=str(root / "audio"),
               EL_RESTART_POLICY="unless-stopped" if info["autostart"] else "no", **compose_env(desired))
    compose = cli + ["compose", "--env-file", "/dev/null", "-p", project, "-f", str(compose_file)]
    args = ["up", "-d", "--no-deps"]
    if not opening:
        args.extend(["--pull", "never"])
    with (root / "build.log").open("a") as log:
        subprocess.run(compose + args + ["managed-ma"], env=env, stdout=log, stderr=log, timeout=600, check=True)
    endpoint = subprocess.check_output(cli + ["port", name, "8095/tcp"], text=True, timeout=10).strip()
    if "http://" + endpoint != base:
        raise RuntimeError("Unexpected managed MA loopback port")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            server_id = local_json(base, "/info").get("server_id")
            if server_id:
                break
        except (OSError, ValueError):
            pass
        time.sleep(.5)
    else:
        raise RuntimeError("Managed MA did not become ready")
    if info.get("server_id", server_id) != server_id:
        raise RuntimeError("The managed MA identity has changed")
    config = root / "data/config.json"
    if changed and config.exists():
        cfg = json.loads(config.read_text())
        if cfg["ma_url"] != "http://managed-ma:8095":
            raise RuntimeError("Expected this installation's managed MA")
        update_streams(base, cfg["ma_token"], desired)
    desired["server_id"] = server_id
    desired.pop("network_update_pending", None)
    if desired != info:
        save_manifest(manifest, desired)
    return base, desired


def main():
    root = Path(sys.argv[1]).resolve()
    with (root / "installer.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        reconcile(root, sys.argv[2], root / "discovery/compose.ma-mac.yaml")


if __name__ == "__main__":
    main()
