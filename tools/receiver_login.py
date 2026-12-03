"""Install the receiver in the interactive user's login session."""
import hashlib
import os
from pathlib import Path
import subprocess
import time

UNIT = "english-listening-receiver.service"


def systemd_arg(value):
    if any(ord(c) < 32 for c in value):
        raise ValueError("Invalid service path")
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$') + '"'


def login_job(root, interpreter, enable):
    stop = root / "stop"
    if not enable:
        stop.touch()
        until = time.monotonic() + 8
        while (root / "running.json").exists() and time.monotonic() < until:
            time.sleep(.2)
    else:
        stop.unlink(missing_ok=True)
    args = [str(root / "receiver_process.py"), str(root)]
    if os.name == "nt":
        label = "English Listening Receiver " + hashlib.sha256(os.fsencode(root)).hexdigest()[:12]
        env = dict(os.environ, EL_TASK=label, EL_PYTHON=str(interpreter), EL_ARGS=subprocess.list2cmdline(args))
        script = """
$ErrorActionPreference = 'Stop'
$task = Get-ScheduledTask -TaskName $env:EL_TASK -ErrorAction SilentlyContinue
if ($task) {
    Stop-ScheduledTask -InputObject $task
    Unregister-ScheduledTask -InputObject $task -Confirm:$false
}
"""
        if enable:
            script += """
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $env:EL_PYTHON -Argument $env:EL_ARGS
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([timespan]::Zero)
Register-ScheduledTask -TaskName $env:EL_TASK -Action $action -Trigger $trigger -Settings $settings -Principal $principal | Out-Null
Start-ScheduledTask -TaskName $env:EL_TASK
"""
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                       env=env, check=True, timeout=45, creationflags=subprocess.CREATE_NO_WINDOW)
        return
    unit = Path(os.environ.get("XDG_CONFIG_HOME", Path.home()/".config")) / "systemd/user" / UNIT
    ctl = ["systemctl", "--user"]
    if enable:
        unit.parent.mkdir(parents=True, exist_ok=True)
        command = " ".join(systemd_arg(v) for v in [str(interpreter), *args])
        unit.write_text("[Unit]\nDescription=English Listening receiver\nAfter=pipewire.service pulseaudio.service\n"
                        "[Service]\nExecStart=" + command + "\nNoNewPrivileges=yes\nUMask=0077\nRestart=on-failure\n"
                        "RestartSec=5\n[Install]\nWantedBy=default.target\n", encoding="utf-8")
        subprocess.run(ctl + ["daemon-reload"], check=True, timeout=30)
        subprocess.run(ctl + ["enable", "--now", UNIT], check=True, timeout=30)
    elif unit.exists():
        subprocess.run(ctl + ["disable", "--now", UNIT], check=True, timeout=30)
        unit.unlink()
        subprocess.run(ctl + ["daemon-reload"], check=True, timeout=30)
