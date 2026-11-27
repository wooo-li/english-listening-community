"""Per-user launchd jobs for the managed Mac installation."""
import os
from pathlib import Path
import plistlib
import subprocess


def apply_agent(label, job, reload=False):
    domain = "gui/" + str(os.getuid())
    target = domain + "/" + label
    plist = Path.home() / "Library/LaunchAgents" / (label + ".plist")
    loaded = subprocess.run(["launchctl", "print", target], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL).returncode == 0
    if job is None:
        if loaded:
            subprocess.run(["launchctl", "bootout", target], check=True)
        plist.unlink(missing_ok=True)
        return
    content = plistlib.dumps(dict(Label=label, **job))
    if plist.exists() and plist.read_bytes() == content and loaded and not reload:
        return
    plist.parent.mkdir(parents=True, exist_ok=True)
    tmp = plist.with_suffix(".new")
    tmp.write_bytes(content)
    tmp.replace(plist)
    if loaded:
        subprocess.run(["launchctl", "bootout", target], check=True)
    subprocess.run(["launchctl", "bootstrap", domain, str(plist)], check=True)


def docker_login_job(docker):
    return dict(ProgramArguments=[docker, "--context", "desktop-linux", "desktop", "start",
                                     "--timeout", "180"], RunAtLoad=True,
                   EnvironmentVariables={"PATH": os.pathsep.join([str(Path(docker).parent),
                       "/usr/local/bin", "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"])},
                   KeepAlive={"SuccessfulExit": False}, ThrottleInterval=60)
