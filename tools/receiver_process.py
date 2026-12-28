"""Run one outgoing native player in the user's audio session."""
import contextlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time


# This file runs on its own under the installed embedded pythonw runtime.
STREAM_CHANGE = "stream.changed"
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 1
ES_DISPLAY_REQUIRED = 2


def display_output():
    """Is PortAudio's system default a display? Avoid guessing from localized names."""
    import ctypes as c
    from uuid import UUID

    ole = c.OleDLL("ole32")
    ptr = c.c_void_p

    def guid(value):
        return c.create_string_buffer(UUID(value).bytes_le, 16)

    class PropertyKey(c.Structure):
        _fields_ = [("fmtid", c.c_char * 16), ("pid", c.c_uint32)]

    class PropVariant(c.Structure):
        # VT_UI4 uses the first four bytes of the 16-byte payload on x64.
        _fields_ = [("vt", c.c_uint16), ("reserved", c.c_uint16 * 3),
                    ("number", c.c_uint32), ("unused", c.c_byte * 12)]

    def method(obj, slot, *types):
        table = c.cast(obj, c.POINTER(c.POINTER(ptr)))[0]
        return c.WINFUNCTYPE(c.c_long, ptr, *types)(table[slot])

    def check(hr):
        if hr < 0:
            raise OSError("Audio endpoint unavailable")

    with contextlib.ExitStack() as stack:
        ole.CoInitializeEx(None, 0)
        stack.callback(c.WinDLL("ole32").CoUninitialize)

        def interface():
            obj = ptr()

            def release():
                if obj.value:
                    method(obj, 2)(obj)  # IUnknown::Release
            stack.callback(release)
            return obj

        devices, device, store = interface(), interface(), interface()
        ole.CoCreateInstance(guid("bcde0395-e52f-467c-8e3d-c4579291692e"), None, 1,
                             guid("a95664d2-9614-4f35-a746-de8db63617e6"), c.byref(devices))
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint(eRender, eMultimedia)
        check(method(devices, 4, c.c_int, c.c_int, ptr)(devices, 0, 1, c.byref(device)))
        # IMMDevice::OpenPropertyStore(STGM_READ)
        check(method(device, 4, c.c_uint, ptr)(device, 0, c.byref(store)))
        # IPropertyStore::GetValue(PKEY_AudioEndpoint_FormFactor), VT_UI4
        key = PropertyKey(UUID("1da5d803-d492-4edd-8c23-e0c0ffee7f0e").bytes_le, 0)
        value = PropVariant()
        check(method(store, 5, ptr, ptr)(store, c.byref(key), c.byref(value)))
        stack.callback(ole.PropVariantClear, c.byref(value))
        return value.vt == 19 and value.number == 9  # DigitalAudioDisplayDevice (HDMI/DP)


def set_execution_state(flags):
    import ctypes as c
    request = c.WinDLL("kernel32").SetThreadExecutionState
    request.argtypes = [c.c_uint32]
    request.restype = c.c_uint32
    return request(flags)


class DisplayGuard(contextlib.AbstractContextManager):
    """Own the Windows idle request on the supervisor thread, never the server."""
    def __init__(self, profile, binary, opts):
        self.changed = profile / STREAM_CHANGE
        self.command = [str(binary), "status-kv", *opts]
        self.next_check = float("inf")
        self.held = False

    def request(self, active):
        if active == self.held:
            return
        flags = ES_CONTINUOUS
        if active:
            flags |= ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
        try:
            if set_execution_state(flags):
                self.held = active
                return
        except OSError:
            pass
        self.next_check = time.monotonic() + 2

    def update(self):
        now = time.monotonic()
        try:
            # Hooks are asynchronous and may arrive out of order. Only trust
            # current local status. A watchdog also catches a missed stop.
            if not self.changed.exists() and now < self.next_check:
                return
            self.changed.unlink(missing_ok=True)
            raw = subprocess.check_output(self.command, encoding="utf-8", errors="replace",
                                          timeout=2, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          creationflags=subprocess.CREATE_NO_WINDOW)
            status = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
            streaming = (status.get("connected") == "1" and status.get("trust") == "paired"
                         and status.get("streaming") == "1")
            self.next_check = now + 5 if streaming else float("inf")
            active = streaming and status.get("state") != "paused" and display_output()
        except (OSError, subprocess.SubprocessError):
            self.next_check = now + 2
            active = False
        self.request(active)

    def __exit__(self, *exc):
        self.request(False)


@contextlib.contextmanager
def player(profile, binary, config, endpoint, name, output, *, notify=False):
    # The pinned CLI starts a wildcard listener even in outgoing mode. Reserve
    # the wildcard port on both address families without listening, so it can only dial MA.
    with contextlib.ExitStack() as stack:
        def reserve(family, address, port):
            sock = stack.enter_context(socket.socket(family, socket.SOCK_STREAM))
            if os.name == "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            if family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.bind((address, port))
            return sock.getsockname()[1]

        port = reserve(socket.AF_INET, "0.0.0.0", 0)
        if socket.has_ipv6:
            reserve(socket.AF_INET6, "::", port)
        opts = ["--config", str(config), "--port", str(port)]
        args = [str(binary), *opts, "--state-dir", str(profile),
                "--server", endpoint, "--output", output, "--name", name]
        if notify:
            # Sendspin 1.0.1 runs these hooks without a console. Fixed command,
            # private working directory, no server or user data in shell text.
            signal = "type nul > " + STREAM_CHANGE
            args.extend(["--hook-start", signal, "--hook-stop", signal])
        process = subprocess.Popen(args, cwd=profile if notify else None, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            yield process, opts
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def serve(root):
    os.umask(0o077)
    spec = json.loads((root / "active.json").read_text(encoding="utf-8"))
    folder = root / spec["profile"]
    stop = root / "stop"
    if stop.exists():
        return
    binary = root / spec["binary"]
    monitor = sys.platform == "win32" and spec["output"] == "portaudio"
    with player(folder, binary, folder / "paired.conf", spec["endpoint"], spec["name"],
                spec["output"], notify=monitor) as (child, opts):
        path = root / "running.json"
        tmp = path.with_suffix(".new")
        tmp.write_text(json.dumps(opts), encoding="utf-8")
        tmp.replace(path)
        try:
            protection = DisplayGuard(folder, binary, opts) if monitor else contextlib.nullcontext()
            with protection as guard:
                while child.poll() is None and not stop.exists():
                    if guard:
                        guard.update()
                    time.sleep(.2)
            if not stop.exists() and child.returncode:
                raise SystemExit(child.returncode)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
