"""Answer device-list refresh requests on the physical host, without playing audio."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


def section(listing, heading):
    for block in listing.split("\n\n"):
        if block.startswith(heading):
            return block.splitlines()[1:]
    return []


def output_present(output, listing):
    """Match the receiver's configured sink against sendspin-cli 1.0.1's output list."""
    if not output or output in {"null", "-", "stdout"}:
        return False
    # The CLI repeats some devices in its input/loopback help.
    listing = listing.partition("Input devices (--input)")[0]
    backend, _, target = output.partition(":")
    if backend in {"coreaudio", "portaudio"}:
        rows = section(listing, ("CoreAudio" if backend == "coreaudio" else "PortAudio") + " output devices on this host")
        matches = 0
        for row in rows:
            match = re.fullmatch(r"\s*(\d+)\s+(.+?)\s+([1-9]\d*) ch\s+[1-9]\d* Hz(\s+\(system default\))?", row)
            if not match:
                continue
            index, name, _, default = match.groups()
            candidates = [index, name.strip()]
            if backend == "portaudio":
                name, api = name.rsplit(None, 1)
                candidates.extend([name.strip(), api + ":" + name.strip()])
            if (not target and default) or target.casefold() in [s.casefold() for s in candidates]:
                matches += 1
        return matches == 1
    if backend in {"pipewire", "pulse"}:
        heading = "PipeWire audio sink nodes" if backend == "pipewire" else "PulseAudio sinks"
        for row in section(listing, heading + " on this host"):
            match = re.fullmatch(r"  ([^\s(]+)(  \(server default\))?", row)
            if match and match[1] not in {"auto_null", "support.null-audio-sink"}:
                if target == match[1] or not target and (backend == "pipewire" or match[2]):
                    return True
        return False
    # ALSA advertises plugins even on hosts with no card. Require a playback
    # PCM and a successfully probed matching entry (or resolved hardware path).
    pcm = output.removeprefix("alsa:")
    cards = Path("/proc/asound/pcm")
    if not cards.exists():
        return False
    hardware = re.findall(r"^(\d+)-(\d+):.*\bplayback [1-9]", cards.read_text(), re.M)
    if not hardware:
        return False
    direct = re.fullmatch(r"(?:plug)?hw:(\d+),(\d+)", pcm)
    if direct:
        return any(tuple(map(int, pair)) == tuple(map(int, direct.groups())) and
                   os.access(f"/dev/snd/pcmC{int(pair[0])}D{int(pair[1])}p", os.W_OK) for pair in hardware)
    rows = section(listing, "ALSA PCMs on this host")
    selected = False
    for row in rows:
        if re.match(r"^  \S", row):
            selected = row.strip() == pcm
        elif selected and re.match(r"\s+rates:\s+\d", row):
            return True
    return False


def cli_output(args, *, timeout=4):
    """A pythonw parent does not prevent a console child from opening a window."""
    return subprocess.check_output(args, encoding="utf-8", errors="replace", timeout=timeout,
                                   stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def check(cli, opts, identity, family=None):
    def run(*args):
        return cli_output([cli, *args])
    status = dict(s.split("=", 1) for s in run("status-kv", *opts).splitlines() if "=" in s)
    if family and (status.get("server_id") != json.loads(family.read_text())["server_id"]
                   or status.get("paired_servers") != "1"):
        return False
    return (status.get("client_id") == identity and status.get("trust") == "paired"
            and output_present(status.get("output"), run("--config", os.devnull, "-l")))


def watch(data, cli, opts, family=None):
    request = data / "host-output-request.json"
    previous = None
    while True:
        try:
            payload = json.loads(request.read_text(encoding="utf-8"))
            nonce, identity = payload["request"], payload["client_id"]
            if re.fullmatch(r"[0-9a-f]{32}", nonce) and nonce != previous:
                try:
                    available = check(cli, opts, identity, family)
                except (OSError, KeyError, ValueError, subprocess.SubprocessError):
                    available = False
                with tempfile.NamedTemporaryFile("w", dir=data, delete=False) as f:
                    json.dump({"request": nonce, "available": available}, f)
                os.replace(f.name, data / "host-output-result.json")
                previous = nonce
        except (OSError, TypeError, KeyError, ValueError):
            pass
        time.sleep(.25)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--cli", required=True)
    parser.add_argument("--port", required=True)
    parser.add_argument("--control-socket")
    parser.add_argument("--family", type=Path)
    args = parser.parse_args()
    opts = ["--port", args.port]
    if args.control_socket:
        opts.extend(["--control-socket", args.control_socket])
    watch(args.data, args.cli, opts, args.family)


if __name__ == "__main__":
    main()
