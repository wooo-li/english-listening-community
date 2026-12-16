"""Offline rehearsal for explicitly parked local desktop installations.

This module never starts, stops or changes a container or a system service.
Only the caller can authorize the eventual manual cutover.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit

import native_migration as move
from receiver_http import manual_base


def identify(item, platform):
    projects = {"windows": "cuckoocue-windows", "linux": "cuckoocue"}
    project = projects[platform]
    labels = item["Config"]["Labels"]
    marker = "CC_DESKTOP=windows" if platform == "windows" else "CC_DESKTOP=1"
    if (labels.get("com.docker.compose.project") != project
            or labels.get("com.docker.compose.service") != "listening-service"
            or marker not in item["Config"]["Env"]
            or item["State"]["Status"] != "exited"
            or item["HostConfig"]["RestartPolicy"]["Name"] != "no"):
        raise ValueError("Expected the stopped desktop Server with restart disabled")
    volumes = {"/data": project + "_data", "/media/english":
               "cuckoocue-windows_audio" if platform == "windows" else "cuckoocue-wizard-audio"}
    for dest, name in volumes.items():
        mounts = [m for m in item["Mounts"] if m["Destination"] == dest]
        if (len(mounts) != 1 or mounts[0]["Type"] != "volume" or mounts[0].get("Name") != name
                or any(m["Destination"].startswith(dest + "/") for m in item["Mounts"])):
            raise ValueError("Nonstandard or nested volume")
    if platform == "windows":
        mappings = item["HostConfig"]["PortBindings"]["19098/tcp"]
        if len(mappings) != 1 or mappings[0]["HostIp"] != "127.0.0.1":
            raise ValueError("Unexpected Windows port binding")
        port = int(mappings[0]["HostPort"])
    else:
        if item["HostConfig"]["NetworkMode"] != "host":
            raise ValueError("Expected Linux host networking")
        port = 19098
    if not 1 <= port <= 65535 or not re.fullmatch("[0-9a-f]{64}", item["Id"]):
        raise ValueError("Unexpected container identity")
    return dict(platform=platform, id=item["Id"], port=port, volumes=volumes,
                finished=item["State"]["FinishedAt"], restart="no", running=False)


class ParkedVolumes:
    def __init__(self, platform, container):
        if platform not in {"windows", "linux"} or not re.fullmatch("[0-9a-f]{64}", container):
            raise ValueError("Provide an explicit desktop platform and full local container ID")
        self.platform, self.container = platform, container

    def registry(self):
        # One owner per fixed set of desktop volumes, even after container recreation.
        base = Path(os.environ["ProgramData"]) if os.name == "nt" else Path("/var/lib")
        root = base / "cuckoocue-desktop-handoff"
        if root.is_symlink() or root.is_junction():
            raise ValueError("Invalid handoff directory")
        root.mkdir(mode=0o700, exist_ok=True)
        return root

    def docker(self, *args):
        endpoint = ("npipe:////./pipe/dockerDesktopLinuxEngine" if self.platform == "windows"
                    else "unix:///var/run/docker.sock")
        env = {k: v for k, v in os.environ.items() if not k.startswith("DOCKER_")}
        return subprocess.check_output(["docker", "--host", endpoint, *args], text=True, env=env,
                                       encoding="utf-8", timeout=600).strip()

    def inspect(self):
        item, = json.loads(self.docker("inspect", "--type", "container", self.container))
        return self.validate(item)

    def validate(self, item):
        result = identify(item, self.platform)
        if result["id"] != self.container:
            raise ValueError("Unexpected source")
        for name in result["volumes"].values():
            if self.docker("ps", "-aq", "--no-trunc", "--filter", "volume=" + name) != self.container:
                raise ValueError("Shared volume or managed Music Assistant")
        return result

    def controllable(self):
        item, = json.loads(self.docker("inspect", "--type", "container", self.container))
        state = item["State"]
        policy = item["HostConfig"]["RestartPolicy"]
        running = state["Status"] == "running"
        restart = policy["Name"]
        if state["Status"] not in ("running", "exited") or restart not in ("no", "unless-stopped"):
            raise ValueError("Unsupported desktop lifecycle")
        state["Status"], policy["Name"] = "exited", "no"
        return dict(self.validate(item), running=running, restart=restart)

    def park(self, *, resume=False):
        """Only the explicit administrator CLI can change desktop container state."""
        root = self.registry()
        receipt = root / "parking.json"
        with move.file_lock(root / "handoff.lock"):
            if (root / "handoff.json").exists():
                raise ValueError("Retire the native copy first")
            current = self.controllable()
            if receipt.exists():
                initial = move.read(receipt)
                if (initial["id"] != current["id"] or initial["port"] != current["port"]
                        or initial["volumes"] != current["volumes"]
                        or current["restart"] not in {"no", initial["restart"]}
                        or (current["running"] and not initial["running"])):
                    raise ValueError("Changed desktop installation")
            elif resume:
                raise ValueError("Missing parking record")
            else:
                initial = current
            if resume:
                if current["restart"] != initial["restart"]:
                    self.docker("update", "--restart=" + initial["restart"], self.container)
                if initial["running"] and not current["running"]:
                    self.docker("start", self.container)
                final = self.controllable()
                if (final["running"], final["restart"]) != (initial["running"], initial["restart"]):
                    raise ValueError("Desktop did not recover")
                receipt.unlink()
                return
            # No lifecycle writes until the source passes the complete copy checks.
            with tempfile.TemporaryDirectory() as tmp:
                old = Path(tmp)
                self.export(old, current, inspect=self.controllable)
                move.inspect_copy(old)
            if self.controllable() != current:
                raise ValueError("Desktop changed")
            if not receipt.exists():
                move.checkpoint(receipt, initial)
            if current["restart"] != "no":
                self.docker("update", "--restart=no", self.container)
            if current["running"]:
                self.docker("stop", "--time", "30", self.container)
            self.inspect()

    def check(self, initial):
        if self.inspect() != initial:
            raise ValueError("Source changed during rehearsal")

    suspend = check
    restore = check

    def export(self, old, initial, *, inspect=None):
        def ensure_unchanged():
            if (inspect or self.inspect)() != initial:
                raise ValueError("Unexpected source change")
        ensure_unchanged()
        for mount, name in (("/data", "data"), ("/media/english", "audio")):
            target = old / name
            target.mkdir(mode=0o700)
            self.docker("cp", self.container + ":" + mount + "/.", str(target))
            move.inventory(target)
        ensure_unchanged()
        config = move.read(old / "data/config.json")
        base = manual_base(config["ma_url"])
        host = urlsplit(base).hostname.rstrip(".").lower()
        if (host in {"localhost", "127.0.0.1", "::1", "host.docker.internal", "managed-ma", "music-assistant"}
                or move.service_base(base) != base
                or config.get("provider_id") != "builtin" or config.get("announcement_base_url")):
            raise ValueError("Only a verified external Music Assistant is supported")
        family = self.platform == "linux"
        move.write(old / "settings.json", {"ma_host_url": base, "family_wifi": family})
        config["public_url"] = "http://127.0.0.1:" + str(initial["port"])
        (old / "data/config.json").unlink()
        move.write(old / "data/config.json", config)
        ensure_unchanged()


def rehearse(source, destination, *, rollback=False, trial=False, authorize=False):
    """Materialize an isolated local copy. Leave both service managers disabled."""
    destination = Path(destination)
    if destination.is_symlink() or destination.is_junction():
        raise ValueError("Unexpected destination link")
    initial = source.inspect()
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        old = Path(tmp)
        source.export(old, initial)
        if rollback and (trial or authorize):
            raise ValueError("Select exactly one operation")
        if rollback:
            move.rollback(old, destination, backend=source)
        elif trial or authorize:
            return move.trial(old, destination, backend=source, authorize=authorize)
        else:
            move.migrate(old, destination, backend=source)
