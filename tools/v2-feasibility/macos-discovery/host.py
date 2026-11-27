"""Answer a local MA renderer query using fresh discovery on Mac LAN interfaces."""
import argparse
import base64
import contextlib
import ipaddress
from pathlib import Path
import re
import select
import socket
import subprocess
import logging
from logging.handlers import RotatingFileHandler
import time
from urllib.parse import urlsplit


GROUP = "239.255.255.250"
TARGET = "urn:schemas-upnp-org:device:MediaRenderer:1"
QUERY = (f"M-SEARCH * HTTP/1.1\r\nHOST: {GROUP}:1900\r\n"
         f'MAN: "ssdp:discover"\r\nMX: 1\r\nST: {TARGET}\r\n\r\n').encode()


def discover(expected_udn):
    responses = {}
    # The installer already verified this device. Follow its UDN across IP changes.
    interfaces = subprocess.check_output(["/sbin/ifconfig", "-a"], text=True, timeout=2)
    with contextlib.ExitStack() as stack:
        networks = {}
        for block in re.split(r"(?m)(?=^\S)", interfaces):
            if not re.match(r"en\d+:", block):
                continue
            for addr, mask in re.findall(r"\binet ([\d.]+) netmask (0x[0-9a-f]+)", block):
                s = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                try:
                    s.bind((addr, 0))
                    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(addr))
                    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
                    s.sendto(QUERY, (GROUP, 1900))
                except OSError:
                    continue
                networks[s] = ipaddress.ip_network((addr, bin(int(mask, 16)).count("1")), strict=False)
        end = time.monotonic() + 2.5
        while networks and time.monotonic() < end:
            ready, _, _ = select.select(list(networks), [], [], max(0, end - time.monotonic()))
            for s in ready:
                packet, (peer, _) = s.recvfrom(16384)
                if not packet.startswith(b"HTTP/1.1 200 ") or ipaddress.ip_address(peer) not in networks[s]:
                    continue
                headers = dict(line.split(":", 1) for line in packet.decode("latin1").splitlines()[1:] if ":" in line)
                headers = {k.lower(): v.strip() for k, v in headers.items()}
                udn = headers.get("usn", "").lower().split("::")[0]
                if (headers.get("st", "").lower() != TARGET.lower() or not re.fullmatch(r"uuid:[\w.-]{1,120}", udn)
                        or (expected_udn and udn != expected_udn)):
                    continue
                try:
                    url = urlsplit(headers.get("location", ""))
                    if url.scheme == "http" and url.hostname == peer and url.username is None and url.password is None:
                        responses[udn] = packet
                        if expected_udn:
                            return [packet]
                except ValueError:
                    continue
    return list(responses.values())


def main():
    parser = argparse.ArgumentParser()
    for arg in ("docker", "container"):
        parser.add_argument("--" + arg, required=True)
    parser.add_argument("--udn", default="")
    parser.add_argument("--log-file", type=Path)
    args = parser.parse_args()
    log_file = args.log_file or Path.home() / "Library/Logs/English Listening/ma-discovery.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_file, maxBytes=262144, backupCount=1)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger = logging.getLogger("ma-discovery")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    guest = Path(__file__).with_name("guest.py").read_text()
    command = [args.docker, "--context", "desktop-linux", "exec", "-i", args.container,
               "python", "-u", "-c", guest]
    # Normal restarts can finish in seconds. Back off when Docker remains stopped.
    delay = 0.25
    while True:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True) as proc:
            try:
                for line in proc.stdout:
                    event = line.strip()
                    if event == "ready":
                        logger.info("Listening for local MA renderer searches")
                        delay = 0.25
                    elif event == "search":
                        responses = discover(args.udn.lower())
                        logger.info("Local MA search: %s", "speaker responded" if responses else "no matching LAN reply")
                        proc.stdin.write(" ".join(base64.b64encode(r).decode() for r in responses) + "\n")
                        proc.stdin.flush()
                    elif event == "forwarded":
                        logger.info("Forwarded live speaker response to local MA")
            except (OSError, subprocess.TimeoutExpired) as err:
                logger.info("Reconnecting after %s", type(err).__name__)
                proc.terminate()
        time.sleep(delay)
        delay = min(15, delay * 2)


if __name__ == "__main__":
    main()
