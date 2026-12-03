"""Install a private native output alongside one Mac server installation."""
import fcntl
import hashlib
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import urlsplit

from bind_host_speaker import bind, pairing_base
from mac_speaker_family import Family, FamilyChange, pair_family
from mac_login import apply_agent
from mac_package_runtime import FROZEN, ROOT

VERSION = "1.0.1"
PACKAGE = f"sendspin-cli-{VERSION}-macos-arm64"
DIGEST = "f3c22db6720bb821cd1889bac827d7ad354003985f049e326d1d11fcd92fb626"


def install_binary(folder):
    if platform.machine() != "arm64":
        raise RuntimeError("This Mac receiver build requires Apple silicon")
    archive = folder / (PACKAGE + ".tar.gz")
    def verified(path):
        return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == DIGEST
    if not verified(archive):
        with tempfile.NamedTemporaryFile(dir=folder) as temp:
            subprocess.run(["/usr/bin/curl", "-fLsS", "--retry", "2", "--max-time", "150",
                "https://github.com/Sendspin/sendspin-cpp-cli/releases/download/v" + VERSION + "/" + archive.name,
                "-o", temp.name], check=True)
            if not verified(Path(temp.name)):
                raise RuntimeError("Receiver download failed verification")
            shutil.copyfile(temp.name, archive)
    with tarfile.open(archive) as tar:
        for source, name, mode in (("bin/sendspin-cli", "sendspin-cli", 0o700),
                                   ("share/doc/sendspin-cli/LICENSE", "LICENSE", 0o600)):
            with tar.extractfile(PACKAGE + "/usr/local/" + source) as fp:
                data = fp.read()
            target = folder / name
            if not target.exists() or target.read_bytes() != data:
                temp = target.with_suffix(".new")
                temp.write_bytes(data)
                temp.chmod(mode)
                temp.replace(target)
    return str(folder / "sendspin-cli")


def configure(install, base, endpoint, token, rpc, *, approved=None, receiver_only=False):
    base = pairing_base(base)
    folder = install.root / "host-speaker"
    folder.mkdir(mode=0o700, exist_ok=True)
    with (folder / "configure.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _configure(install, folder, base, endpoint, token, rpc, approved, receiver_only)


def _configure(install, folder, base, endpoint, token, rpc, approved, receiver_only):
    binary = install_binary(folder)
    name = subprocess.check_output(["/usr/sbin/scutil", "--get", "ComputerName"], text=True).strip()
    portfile = folder / "control-port"
    if not portfile.exists():
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            portfile.write_text(str(probe.getsockname()[1]))
    # A short per-user path fits macOS's Unix socket limit even under Application Support.
    ipc = Path.home() / ".english-listening" / "ipc"
    ipc.mkdir(mode=0o700, parents=True, exist_ok=True)
    opts = ["--config", "/dev/null", "--port", portfile.read_text().strip(),
            "--control-socket", str(ipc / (install.project + ".sock"))]
    # The upstream client opens a wildcard listener even with --server. Only the
    # outbound connection and the private Unix control socket are needed.
    profile = "(version 1)(allow default)(deny network-bind (local ip))(deny network-inbound (local ip))"
    label = "org.english-listening." + install.project + ".speaker"
    family = Family(folder)
    slots = family.slots()
    legacy = family.key is None and (slots or (install.data / "host-speaker.json").exists())
    if legacy or slots and slots != [family.key]:
        # Migrate an unambiguous legacy trust relationship. Multiple old pairings
        # cannot pick a household for the user; retire them before dialing any MA.
        apply_agent(label, None)
        slots = family.slots()
        chosen = family.key or (slots[0] if len(slots) == 1 else "unknown")
        family.restrict_native_state(forget=slots != [chosen])
        family.remember(chosen, **{k:v for k,v in family.record.items() if k != "server_id"})

    def run(locked, address=endpoint):
        flags = list(opts)
        if locked:
            flags[1] = str(family.locked_config)
        args = ["/usr/bin/sandbox-exec", "-p", profile, binary, *flags, "--state-dir", str(folder),
                "--name", name, "--output", "coreaudio", "--server", address]
        apply_agent(label, dict(ProgramArguments=args, RunAtLoad=True, KeepAlive=True, ThrottleInterval=8))

    def control(cmd):
        return subprocess.check_output([binary, cmd, *opts], text=True, timeout=4, stderr=subprocess.DEVNULL)

    def bind_player(check, credential):
        return bind(install.data, name, control, lambda cmd, fields: rpc(base + "/api", credential, cmd, fields),
                    check_peer=check)

    owner = pair_family(family, base, endpoint, token, approved, receiver_only, run,
                        lambda: apply_agent(label, None), bind_player)
    if receiver_only:
        return owner
    if FROZEN:
        # Keep the helper runnable after the installer disk is ejected.
        helper = folder / "output-probe-helper"
        temp = helper.with_suffix(".new")
        shutil.copy2(sys.executable, temp)
        temp.replace(helper)
        runner = [str(helper), "--probe-outputs"]
    else:
        helper = folder / "host_output_probe.py"
        shutil.copyfile(ROOT / "tools" / helper.name, helper)
        runner = [sys.executable, str(helper)]
    runner.extend(["--data", str(install.data), "--cli", binary, "--port", portfile.read_text().strip(),
                   "--control-socket", str(ipc / (install.project + ".sock")), "--family", str(family.pin)])
    apply_agent(label + ".probe", dict(ProgramArguments=runner, RunAtLoad=True, KeepAlive=True,
                                      ThrottleInterval=8), reload=True)
    return owner


def configured_pairing_base(cfg, pref):
    if pref.get("ma_host_url"):
        return pairing_base(pref["ma_host_url"])
    api = urlsplit(cfg["ma_url"])
    if api.hostname == "host.docker.internal":
        return pairing_base(f"{api.scheme}://127.0.0.1" + (f":{api.port}" if api.port else ""))
    return pairing_base(cfg["ma_url"])


def update(install, cfg, pref, rpc, *, approved=None):
    binding = install.data / "host-speaker.json"
    if not install.host_speaker:
        if (install.root / "host-speaker").is_dir():
            apply_agent("org.english-listening." + install.project + ".speaker", None)
            apply_agent("org.english-listening." + install.project + ".speaker.probe", None)
            binding.unlink(missing_ok=True)
        return
    target = getattr(install, "speaker_target", "")
    managed = not target and cfg["ma_url"] == "http://managed-ma:8095"
    if managed:
        def mapped(port):
            result = subprocess.check_output(["docker", "--context", "desktop-linux", "port",
                install.project+"-managed-ma-1", str(port)+"/tcp"], text=True).strip()
            if not result.startswith("127.0.0.1:") or not result[10:].isdigit():
                raise RuntimeError("This MA port must be published on loopback")
            return result
        base = "http://" + mapped(8095)
        endpoint = mapped(8927)
    else:
        base = pairing_base(target) if target else configured_pairing_base(cfg, pref)
        host = urlsplit(base).hostname
        endpoint = f"[{host}]:8927" if ":" in host else host+":8927"
        if host in {"localhost", "127.0.0.1"}:
            # Docker Desktop can publish both container ports on random host ports.
            api_port = urlsplit(base).port or (443 if base.startswith("https:") else 80)
            ports = subprocess.check_output(["docker", "--context", "desktop-linux", "ps",
                                            "--format", "{{.Ports}}"], text=True)
            for row in ports.splitlines():
                if re.search(rf"(?:127\.0\.0\.1|0\.0\.0\.0):{api_port}->8095/tcp\b", row):
                    native = re.search(r"(?:127\.0\.0\.1|0\.0\.0\.0):(\d+)->8927/tcp\b", row)
                    if not native:
                        raise RuntimeError("Publish the local Music Assistant Sendspin port (8927/tcp)")
                    endpoint = "127.0.0.1:" + native[1]
                    break
    configure(install, base, endpoint, None if target else cfg["ma_token"], rpc, approved=approved)
