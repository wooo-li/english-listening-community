"""Install the startup discovery helper for a speaker already identified on this Mac."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from mac_login import apply_agent, docker_login_job


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--container", required=True)
    parser.add_argument("--udn", required=True, help="Previously discovered UPnP uuid: identifier")
    parser.add_argument("--auto-start", action=argparse.BooleanOptionalAction, default=None,
                        help="Apply the sign-in preference from the wizard")
    parser.add_argument("--listening-container", help="Local listening-service from this install")
    args = parser.parse_args()
    if sys.platform != "darwin" or not args.udn.lower().startswith("uuid:"):
        parser.error("Expected a Mac and a discovered DLNA device identifier")
    udn = "uuid:" + str(uuid.UUID(args.udn[5:]))
    docker = shutil.which("docker")
    if not docker:
        parser.error("Docker Desktop CLI is required")
    context = json.loads(subprocess.check_output([docker, "context", "inspect", "desktop-linux"]))[0]
    if not context["Endpoints"]["docker"]["Host"].startswith("unix:///"):
        parser.error("Expected the local Docker Desktop socket")
    info = json.loads(subprocess.check_output([docker, "--context", "desktop-linux", "container", "inspect", args.container]))[0]
    if (not info["Config"]["Image"].startswith("ghcr.io/music-assistant/server:")
            or info["HostConfig"]["NetworkMode"] != "host"):
        parser.error("Expected the local MA server image with host networking")
    containers = [info["Id"]]
    if args.listening_container:
        app = json.loads(subprocess.check_output([docker, "--context", "desktop-linux",
                         "container", "inspect", args.listening_container]))[0]
        if (app["Config"].get("Labels") or {}).get("com.docker.compose.service") != "listening-service":
            parser.error("Expected the listening-service container from this installation")
        containers.append(app["Id"])
    enabled = args.auto_start
    if enabled is None:
        result = subprocess.check_output(["/usr/bin/osascript", "-l", "JavaScript",
                 str(Path(__file__).with_name("startup-choice.js"))], text=True).strip()
        if result == "cancel":
            return
        if result not in ("yes", "no"):
            parser.error("Invalid sign-in preference")
        enabled = result == "yes"
    folder = Path.home() / "Library/Application Support/English Listening/ma-discovery"
    folder.mkdir(parents=True, exist_ok=True)
    scripts_changed = False
    for name in ("host.py", "guest.py"):
        dest = folder / name
        source = Path(__file__).with_name(name)
        if dest.exists() and dest.read_bytes() == source.read_bytes():
            continue
        scripts_changed = True
        tmp = dest.with_suffix(".new")
        shutil.copyfile(source, tmp)
        tmp.replace(dest)
    apply_agent("org.english-listening.ma-discovery", dict(
        ProgramArguments=["/usr/bin/python3", str(folder / "host.py"),
                          "--docker", docker, "--container", info["Name"].lstrip("/"), "--udn", udn],
        RunAtLoad=True, KeepAlive=True, ThrottleInterval=5), reload=scripts_changed)
    policy = "unless-stopped" if enabled else "no"
    subprocess.run([docker, "--context", "desktop-linux", "update", "--restart", policy, *containers],
                   check=True, stdout=subprocess.DEVNULL)
    apply_agent("org.english-listening.login-start", docker_login_job(docker) if enabled else None)


if __name__ == "__main__":
    main()
