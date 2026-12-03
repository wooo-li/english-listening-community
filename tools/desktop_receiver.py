"""Pair a user-session receiver and promote its verified profile to login startup."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile

from bind_host_speaker import bind
from host_output_probe import output_present
from mac_speaker_family import Family, atomic_write, pair_family
from receiver_login import login_job
from receiver_process import player

ASSETS = {
    "windows-x86_64": "406d75cb94ee6727a52196a74a5d8ada71f478c8445c7746317c6a744ff4fa4b",
    "linux-arm64": "5d3c84394dd2af0b40bfdcf6473b08209747485cec602d34eedd46421da4a4f6",
    "linux-x86_64": "b4b8b06789979295fbc24e858f5c546959e24bb619dab167db372138d0d1e8bd",
}
VERSION = "1.0.1"


def asset_name(target):
    return f"sendspin-cli-{VERSION}-{target}" + (".zip" if target.startswith("windows") else ".tar.gz")


class SetupError(RuntimeError):
    def __init__(self, zh, en):
        super().__init__(en)
        self.translations = (zh, en)


def install_binary(resources, root, target):
    archive = resources / asset_name(target)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ASSETS[target]:
        raise SetupError("接收端校验失败，请重新解压安装包。", "Receiver verification failed. Extract a fresh installer.")
    name = f"sendspin-cli-{VERSION}-{target}"
    if target.startswith("windows"):
        with zipfile.ZipFile(archive) as z:
            data = z.read(name + "/sendspin-cli.exe")
            license_text = z.read(name + "/LICENSE")
        binary = root / ("sendspin-" + VERSION + ".exe")
    else:
        with tarfile.open(archive) as tar:
            data = tar.extractfile(name + "/usr/local/bin/sendspin-cli").read()
            license_text = tar.extractfile(name + "/usr/local/share/doc/sendspin-cli/LICENSE").read()
        binary = root / ("sendspin-" + VERSION)
    if not binary.exists() or binary.read_bytes() != data:
        tmp = binary.with_suffix(".new")
        tmp.write_bytes(data)
        tmp.chmod(0o700)
        tmp.replace(binary)
    (root / "Sendspin-LICENSE").write_bytes(license_text)
    return binary


def local_output(binary):
    try:
        listing = subprocess.check_output([str(binary), "--config", os.devnull, "-l"],
            encoding="utf-8", errors="replace", stderr=subprocess.DEVNULL, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise SetupError("无法运行接收端。请检查安装包架构及系统音频库。",
                         "Cannot run the receiver. Check the package architecture and system audio libraries.") from exc
    for backend in (("portaudio",) if os.name == "nt" else ("pipewire", "pulse", "default", "portaudio")):
        if output_present(backend, listing):
            return backend
    raise SetupError("未检测到可用扬声器。请连接音频输出，并在桌面登录后重试。",
                     "No usable speaker found. Connect an output and retry from your desktop session.")


class DesktopInstall:
    def __init__(self, root, resources):
        self.root = self.data = root
        self.resources = resources

    def configure(self, install, base, endpoint, token, rpc, *, approved, receiver_only):
        root = self.root
        machine = platform.machine().lower()
        target = "windows-x86_64" if os.name == "nt" else "linux-" + {"aarch64": "arm64", "amd64": "x86_64"}.get(machine, machine)
        binary = install_binary(self.resources, root, target)
        output = local_output(binary)
        interpreter = Path(sys.executable)
        if os.name == "nt":
            # A receiver must survive moving or deleting the extracted installer.
            runtime = root / "python-3.14.8"
            if not runtime.exists():
                with tempfile.TemporaryDirectory(dir=root) as tmp:
                    copied = Path(tmp) / "runtime"
                    shutil.copytree(interpreter.parent, copied)
                    copied.rename(runtime)
            interpreter = runtime / "pythonw.exe"
        active = root / "active.json"
        previous = json.loads(active.read_text(encoding="utf-8")) if active.exists() else None
        if previous and not re.fullmatch(r"speaker-[a-z0-9_]+", previous.get("profile", "")):
            raise ValueError("Invalid receiver profile")
        old = root / previous["profile"] if previous else None
        if old and old.is_symlink():
            raise ValueError("Invalid receiver directory")
        folder = Path(tempfile.mkdtemp(prefix="speaker-", dir=root))
        name = socket.gethostname()
        opts = None
        transient = contextlib.ExitStack()
        activated = False
        try:
            if previous:
                login_job(root, interpreter, False)
                for leaf in ("state", "paired.conf", "family.json"):
                    shutil.copy2(old / leaf, folder / leaf)
            family = Family(folder)
            empty = folder / "setup.conf"
            empty.touch()

            def run(locked, address=endpoint):
                nonlocal opts
                transient.close()
                _, opts = transient.enter_context(player(folder, binary, family.locked_config if locked else empty,
                                                         address, name, output))

            def bind_player(check, credential):
                def control(cmd):
                    return subprocess.check_output([str(binary), cmd, *opts], encoding="utf-8", timeout=4,
                                                   stderr=subprocess.DEVNULL)
                return bind(folder, name, control, lambda cmd, args: rpc(base + "/api", credential, cmd, args),
                            check_peer=check)

            pair_family(family, base, endpoint, token, approved, True, run, transient.close, bind_player)
            transient.close()
            if family.slots() != [family.key]:
                raise RuntimeError("Native pairing was not persisted")
            binding = json.loads((folder / "host-speaker.json").read_text(encoding="utf-8"))
            shutil.copy2(self.resources / "receiver_process.py", root / "receiver_process.py")
            spec = dict(profile=folder.name, binary=binary.name, endpoint=endpoint, name=name, output=output)
            atomic_write(active, json.dumps(spec))
            activated = True
            try:
                login_job(root, interpreter, True)
            except (OSError, subprocess.SubprocessError) as exc:
                raise SetupError("无法启动登录任务，请在本机桌面账户中重新打开安装器。",
                                 "Could not start the login task. Reopen the installer from your desktop account.") from exc
            until = time.monotonic() + 45
            while time.monotonic() < until:
                try:
                    opts = json.loads((root / "running.json").read_text(encoding="utf-8"))
                    raw = subprocess.check_output([str(binary), "status-kv", *opts], encoding="utf-8",
                                                  timeout=3, stderr=subprocess.DEVNULL)
                    status = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
                    if (status.get("client_id") == binding["client_id"] and status.get("server_id") == family.key
                            and status.get("trust") == "paired" and status.get("connected") == "1"):
                        atomic_write(root / "host-speaker.json", json.dumps(binding))
                        break
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
                time.sleep(.4)
            else:
                raise RuntimeError("Login receiver did not reconnect")
        except Exception:
            transient.close()
            if activated:
                login_job(root, interpreter, False)
            if previous:
                atomic_write(active, json.dumps(previous))
                login_job(root, interpreter, True)
            else:
                active.unlink(missing_ok=True)
            shutil.rmtree(folder)
            raise
        if old:
            shutil.rmtree(old)
