"""Start the host-only device probe alongside a manually installed native player."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys


def install(data, cli, port, control_socket=None):
    data = data.resolve()
    key = hashlib.sha256(os.fsencode(data)).hexdigest()[:12]
    label = "english-listening-output-" + key
    root = (Path(os.environ["LOCALAPPDATA"]) if os.name == "nt" else Path.home()/".local/share")
    folder = root / "english-listening" / label
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    script = folder / "host_output_probe.py"
    shutil.copyfile(Path(__file__).with_name(script.name), script)
    args = [str(script), "--data", str(data), "--cli", str(Path(cli).resolve()), "--port", str(port)]
    if control_socket:
        args.extend(["--control-socket", control_socket])
    if os.name == "nt":
        # Task Scheduler runs one hidden probe in the same audio session as the player.
        env = dict(os.environ, EL_PROBE_TASK=label,
                   EL_PROBE_PYTHON=str(Path(sys.executable).with_name("pythonw.exe")),
                   EL_PROBE_ARGS=subprocess.list2cmdline(args))
        cmd = """
$ErrorActionPreference = 'Stop'
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $env:EL_PROBE_PYTHON -Argument $env:EL_PROBE_ARGS
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([timespan]::Zero)
Stop-ScheduledTask -TaskName $env:EL_PROBE_TASK -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName $env:EL_PROBE_TASK -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName $env:EL_PROBE_TASK
"""
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd], env=env, check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    elif sys.platform == "darwin":
        from mac_login import apply_agent
        apply_agent(label, dict(ProgramArguments=[sys.executable, *args], KeepAlive=True, RunAtLoad=True), reload=True)
    else:
        system = os.geteuid() == 0
        units = Path("/etc/systemd/system") if system else Path.home()/".config/systemd/user"
        units.mkdir(parents=True, exist_ok=True)
        command = [sys.executable, *args]
        if any(any(ord(ch) < 32 for ch in word) for word in command):
            raise ValueError("Control characters in probe path")
        def quote(word):
            return '"' + word.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$') + '"'
        target = "multi-user.target" if system else "default.target"
        unit = label + ".service"
        (units/unit).write_text("[Unit]\nDescription=English Listening host output check\n[Service]\nExecStart="
                                + " ".join(map(quote, command)) + "\nNoNewPrivileges=yes\nRestart=on-failure\n"
                                + "[Install]\nWantedBy=" + target + "\n", encoding="utf-8")
        ctl = ["systemctl"] + ([] if system else ["--user"])
        for action in (["daemon-reload"], ["enable", unit], ["restart", unit]):
            subprocess.run(ctl + action, check=True)
