"""Forward live responses only to a renderer search socket owned by this MA."""
import base64
import fcntl
import os
from pathlib import Path
import select
import socket
import struct
import sys
import time

GROUP = "239.255.255.250"
TARGET = "urn:schemas-upnp-org:device:MediaRenderer:1"


def owns_port(port):
    # The official MA image runs mass as PID 1. Docker host networking shares
    # the UDP table with other containers, but not this process's file descriptors.
    sockets = set()
    for fd in Path("/proc/1/fd").iterdir():
        try:
            sockets.add(os.readlink(fd))
        except FileNotFoundError:
            continue
    with open("/proc/net/udp") as table:
        next(table)
        for row in table:
            fields = row.split()
            if int(fields[1].split(":")[1], 16) == port and f"socket:[{fields[9]}]" in sockets:
                return True
    return False


def run():
    if Path("/proc/1/comm").read_text().strip() != "mass":
        sys.exit("Expected the Music Assistant server container")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("", 1900))
        local_ips = set()
        for _, interface in socket.if_nameindex():
            try:
                packed = fcntl.ioctl(listener, 0x8915, struct.pack("256s", interface.encode()))[20:24]
                listener.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(GROUP) + packed)
                local_ips.add(socket.inet_ntoa(packed))
            except OSError:
                continue
        print("ready", flush=True)
        while True:
            readable, _, _ = select.select([listener, sys.stdin], [], [])
            if sys.stdin in readable:
                return  # Docker client disconnected.
            packet, peer = listener.recvfrom(8192)
            if peer[0] not in local_ips or not packet.startswith(b"M-SEARCH * HTTP/1.1"):
                continue
            headers = dict(line.split(b":", 1) for line in packet.lower().splitlines()[1:] if b":" in line)
            if headers.get(b"st", b"").strip() != TARGET.lower().encode() or not owns_port(peer[1]):
                continue
            start = time.monotonic()
            print("search", flush=True)
            line = sys.stdin.readline()
            if not line:
                return
            if line.strip() and time.monotonic() - start < 4 and owns_port(peer[1]):
                for item in line.split():
                    listener.sendto(base64.b64decode(item, validate=True), peer)
                print("forwarded", flush=True)


if __name__ == "__main__":
    run()
