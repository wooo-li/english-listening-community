"""Bind a paired native Sendspin player to this listening installation."""
import argparse
import ipaddress
import json
import os
import re
from pathlib import Path
import socket
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from listening.host_speaker import queue_owner


def pairing_base(address):
    """Only literal loopback (or localhost) may carry pairing credentials over HTTP."""
    if any(ord(c) <= 32 or ord(c) == 127 or c == chr(92) for c in address):
        raise ValueError("Invalid Music Assistant address")
    api = urlsplit(address)
    if (api.scheme not in {"http", "https"} or not api.hostname or
            api.username is not None or api.password is not None or api.path not in {"", "/"}
            or api.query or api.fragment or "%" in api.netloc):
        raise ValueError("Expected a Music Assistant root URL")
    host = api.hostname
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
            raise ValueError("Invalid Music Assistant host")
        local = host.lower().rstrip(".") == "localhost"
        if local and api.scheme == "http":
            host = "127.0.0.1"
    else:
        local = ip.is_loopback
        host = f"[{ip}]" if ip.version == 6 else str(ip)
    if not local and api.scheme != "https":
        raise ValueError("Remote Music Assistant pairing requires verified HTTPS")
    return f"{api.scheme}://{host}" + (f":{api.port}" if api.port is not None else "")


def bind(data, name, cli, rpc, timeout=75, *, check_peer=None):
    """Prove both ends share an identity and a playable queue before publishing."""
    if not name or not name.isprintable() or len(name) > 128:
        raise ValueError("Invalid host name")
    end = time.monotonic() + timeout
    step = None
    paired_flow = False
    while time.monotonic() < end:
        try:
            status = dict(line.split("=", 1) for line in cli("status-kv").splitlines() if "=" in line)
        except subprocess.SubprocessError:
            time.sleep(.35)
            continue
        identity = status.get("client_id")
        if identity and status.get("connected") == "1":
            if check_peer:
                check_peer(status)
            if status.get("trust") == "paired":
                rows = rpc("players/all", {"return_unavailable": True})
                owner = queue_owner(rows, identity)
                if owner and any(p["player_id"] == owner and p.get("available") for p in rows):
                    queue = rpc("player_queues/get", {"queue_id": owner})
                    if queue and queue.get("queue_id") == owner and queue.get("available", True):
                        with tempfile.NamedTemporaryFile("w", dir=data, delete=False, encoding="utf-8") as f:
                            json.dump({"name": name, "client_id": identity, "player_id": owner}, f)
                        os.replace(f.name, data / "host-speaker.json")
                        return owner
            elif not paired_flow:
                if step is None:
                    # MA registers protocol children before the queue becomes usable.
                    try:
                        player = rpc("players/get", {"player_id": identity})
                    except (RuntimeError, HTTPError, subprocess.CalledProcessError):
                        player = None
                    if player and player.get("player_id") == identity:
                        step = rpc("config/players/setup", {"player_id": identity})
                        # The setup request starts a fresh PIN exchange. Read the local
                        # status again after MA presents its form.
                        time.sleep(.5)
                        continue
                if step:
                    kind = step.get("type")
                    if kind == "progress":
                        step = rpc("config/flows/get", {"flow_id": step["flow_id"]})
                    elif kind == "form" and not step.get("errors"):
                        keys = {entry["key"] for entry in step.get("entries", [])}
                        if "connect_method" in keys:
                            values = {"connect_method": "pair"}
                        elif "pairing_method" in keys:
                            if check_peer:
                                entry = next(e for e in step["entries"] if e["key"] == "pairing_method")
                                options = [o["value"] for o in entry.get("options") or []]
                                method = next((m for m in ("dynamic_pin", "pin") if m in options), None)
                                if not method:
                                    raise RuntimeError("Managed receivers require a session PIN")
                            else:
                                method = "token"
                            values = {"pairing_method": method}
                        elif "pairing_pin" in keys:
                            if check_peer and status.get("pairing_server_id") != status["server_id"]:
                                time.sleep(.35)
                                continue
                            pin = status.get("pairing_code", "")
                            if not re.fullmatch(r"[0-9]{6}", pin):
                                time.sleep(.35)
                                continue
                            values = {"pairing_pin": pin}
                        elif "pairing_token" in keys:
                            if check_peer:
                                raise RuntimeError("Persistent receiver pairing tokens cannot be exported")
                            token = cli("pair-token").strip()
                            if not token.startswith("SP:"):
                                raise RuntimeError("Unexpected pairing response")
                            values = {"pairing_token": token}
                        else:
                            raise RuntimeError("Unsupported Music Assistant pairing form")
                        step = rpc("config/flows/submit", {"flow_id": step["flow_id"], "values": values})
                    elif kind in {"create_entry", "complete", "finish"} or step.get("reason") == "already_paired":
                        paired_flow = True
                    else:
                        raise RuntimeError("Music Assistant did not complete pairing")
        time.sleep(.35)
    raise RuntimeError("Host speaker pairing timed out")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Listening service data directory on this host")
    parser.add_argument("--ma-url", required=True, help="Address accessible from this host")
    parser.add_argument("--cli", default="sendspin-cli")
    parser.add_argument("--port", type=int, default=8928)
    parser.add_argument("--control-socket", help="Native player control socket, if not the default")
    parser.add_argument("--name", default=socket.gethostname())
    args = parser.parse_args()
    if sys.platform == "darwin" and (args.data.resolve().parent / "host-speaker").is_dir():
        parser.error("Use the local Mac installer to pair or replace this managed receiver. 请在 Mac 安装向导中确认换绑。")
    config = json.loads((args.data / "config.json").read_text())
    try:
        base = pairing_base(args.ma_url)
    except ValueError as exc:
        parser.error(str(exc))
    # Pairing and bearer credentials are scoped to the explicitly chosen server.
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context()), NoRedirect())
    def rpc(cmd, fields):
        payload = json.dumps(dict(message_id="bind", command=cmd, args=fields)).encode()
        req = Request(base + "/api", data=payload, headers={"Content-Type": "application/json",
                      "Authorization": "Bearer "+config["ma_token"]})
        with opener.open(req, timeout=12) as response:
            value = json.load(response)
        if isinstance(value, dict) and "error_code" in value:
            raise RuntimeError("Music Assistant request failed")
        return value["result"] if isinstance(value, dict) and "message_id" in value else value

    cli = shutil.which(args.cli)
    if not cli:
        parser.error("Cannot find the native Sendspin player")
    opts = ["--port", str(args.port)]
    if args.control_socket:
        opts.extend(["--control-socket", args.control_socket])
    from install_output_probe import install
    from host_output_probe import cli_output
    bind(args.data, args.name, lambda cmd: cli_output([cli, cmd, *opts], timeout=5), rpc)
    install(args.data, cli, args.port, args.control_socket)
    print("Host speaker bound / 本机扬声器已绑定")


if __name__ == "__main__":
    main()
