"""Per-user launchd jobs for the managed Mac installation."""
import os
from pathlib import Path
import plistlib
import subprocess
import time


def apply_agent(label, job, reload=False, *, unload_only=False):
    domain = "gui/" + str(os.getuid())
    target = domain + "/" + label
    plist = Path.home() / "Library/LaunchAgents" / (label + ".plist")
    def registered():
        return subprocess.run(["launchctl", "print", target], capture_output=True).returncode == 0

    loaded = registered()
    content = plistlib.dumps(dict(Label=label, **job)) if job is not None else None
    if content and plist.exists() and plist.read_bytes() == content and loaded and not reload:
        return
    if loaded:
        result = subprocess.run(["launchctl", "bootout", target], capture_output=True)
        # ESRCH also occurs when a prior bootout is still retiring the job.
        if result.returncode not in (0, 3):
            result.check_returncode()
        for _ in range(100):
            if not registered():
                break
            time.sleep(.1)
        else:
            raise RuntimeError("Previous login job did not stop")
    if unload_only:
        return  # Keep the login item in place during an installer handoff.
    if content is None:
        plist.unlink(missing_ok=True)
        return
    plist.parent.mkdir(parents=True, exist_ok=True)
    tmp = plist.with_suffix(".new")
    tmp.write_bytes(content)
    tmp.replace(plist)
    for attempt in range(12):
        result = subprocess.run(["launchctl", "bootstrap", domain, str(plist)], capture_output=True)
        if result.returncode == 0:
            return
        if result.returncode != 5 or attempt == 11:
            result.check_returncode()
        time.sleep(.25)


def docker_login_job(docker):
    return dict(ProgramArguments=[docker, "--context", "desktop-linux", "desktop", "start",
                                     "--timeout", "180"], RunAtLoad=True,
                   EnvironmentVariables={"PATH": os.pathsep.join([str(Path(docker).parent),
                       "/usr/local/bin", "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"])},
                   KeepAlive={"SuccessfulExit": False}, ThrottleInterval=60)
