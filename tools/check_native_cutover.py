"""Run two signed, local-only upgrades using disposable builds and state."""
import contextlib
from http.client import HTTPException
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request

from pack_native_preview import pack

MAC = sys.platform == "darwin"
WINDOWS = os.name == "nt"
OLD, NEW = "5.0.0.dev1", "5.0.0"


def build(base, version, public):
    out = base / version
    out.mkdir()
    if MAC:
        from build_native_mac import build as bundle
        return bundle(out, version, public) / "Contents/MacOS/CuckooCue Server"
    from build_native_service import binary
    with tempfile.TemporaryDirectory() as temp:
        return binary(out, version, Path(temp), public)


def failed_start(base, candidate):
    # It can report its signed identity but exits before starting an HTTP server.
    identity = subprocess.check_output([candidate, "--identity"], text=True, timeout=30).strip()
    entry = base / "failed.py"
    entry.write_text("import sys\nif sys.argv[1:] != ['--identity']: sys.exit(1)\nprint(" + repr(identity) + ")\n")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--log-level", "WARN",
                    "--onefile", entry], cwd=base, check=True)
    return base / "dist" / ("failed.exe" if WINDOWS else "failed")


@contextlib.contextmanager
def running(binary, root):
    mode = "--serve" if MAC else "--service"
    (root / "stop.request").unlink(missing_ok=True)
    proc = subprocess.Popen([binary, mode, root], start_new_session=not WINDOWS)
    try:
        yield
    finally:
        if WINDOWS:
            (root / "stop.request").touch()
        else:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=45)


def exercise(root, bootstrap, payload, key, expected, *, old=OLD, new=NEW, channel="preview",
             seed=None, verify=None):
    root.mkdir()
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    cfg = dict(auth_mode="local", provider_id="builtin", public_url=url, host="127.0.0.1",
               port=port, ma_url="http://127.0.0.1:1", ma_token=secrets.token_hex(), timezone="UTC")
    (root / "config.json").write_text(json.dumps(cfg))
    settings = dict(new_instance=True, identity=secrets.token_hex(), family=False)
    (root / "settings.json").write_text(json.dumps(settings))
    credentials = dict(username="Preview", password=secrets.token_hex())
    folder = root / "updates"
    pack(payload, key, folder, new, channel=channel)
    next(folder.glob("*.bin")).rename(folder / bootstrap.name)
    binary = shutil.copy2(bootstrap, root / bootstrap.name)
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def api(path, data=None):
        request = Request(url + path, data=json.dumps(data).encode() if data is not None else None,
                          headers={"Origin": url, "Content-Type": "application/json",
                                   "X-Requested-With": "EnglishListening"})
        with client.open(request, timeout=5) as response:
            return json.load(response)

    def wait(path, accept):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            try:
                value = api(path)
                if accept(value):
                    return value
            except (OSError, HTTPException):
                pass
            time.sleep(.4)
        raise RuntimeError("Timeout waiting for " + path)

    with running(binary, root):
        initial = wait("/health", lambda x: x.get("status") == "ok")
        assert initial["version"] == old
        api("/auth/setup", credentials)
    plan = seed(root) if seed else None
    with running(binary, root):
        assert wait("/health", lambda x: x.get("status") == "ok")["version"] == old
        assert api("/auth/login", credentials)["authenticated"]
        if plan:
            verify(root, plan)
        offer = api("/api/releases/latest")
        assert offer["status"] == "new" and offer["latest"] == new, offer
        if channel == "candidate":
            assert offer["online"] is False
        assert api("/api/upgrade", dict(version=new))["job"]["phase"] == "queued"
        result = wait("/api/upgrade", lambda x: x["job"]["phase"] in
                      ("done", "rolled_back", "needs_help", "failed", "busy"))
        assert result["job"]["phase"] == expected, result["job"]["phase"]
    with running(binary, root):
        current = wait("/health", lambda x: x.get("status") == "ok")
        if expected == "done" and int(new.split(".")[1]) >= 2:
            assert current.get("audio_engine") is True and current.get("audio_runtime")
        assert current["instance"] == initial["instance"]
        assert current["version"] == (new if expected == "done" else old)
        assert api("/auth/login", credentials)["authenticated"]
        if plan:
            data = next(x for x in api("/api/plans?scope=managed") if x["id"] == "plan_3")
            assert data["config"] == plan["config"] and data["progress"]["position"] == 7
        print("Verified signed cutover, restart, instance and login", expected, current["version"],
              current["instance"][:12])
    status = json.loads(subprocess.check_output([binary, "--inspect", root], text=True, timeout=30))
    assert status["phase"] == expected
    backup = Path(status["backup"]["path"])
    assert backup.parent.resolve() == root.resolve() and backup.name.startswith("pre-upgrade-")
    assert all((backup / name).is_file() for name in ("config.json", "settings.json", "listening.sqlite3"))
    if verify:
        verify(root, plan)
        verify(backup, plan)
    if expected == "done":
        fingerprint = subprocess.check_output([binary, "--identity"], text=True, timeout=30).strip().split("/")[-1]
        command = [binary, "--check-reinstall", root, old, fingerprint, "1"]
        assert subprocess.run(command, capture_output=True, timeout=30).returncode != 0
        subprocess.run([binary, "--check-reinstall", root, new, fingerprint, "1"], check=True, timeout=30)
        assert json.loads(subprocess.check_output([binary, "--inspect", root], text=True)) == status


def main():
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        key, public = base / "test.key", base / "test.pem"
        subprocess.run(["openssl", "genrsa", "-out", key, "2048"], check=True)
        subprocess.run(["openssl", "rsa", "-in", key, "-pubout", "-out", public], check=True)
        bootstrap = build(base, OLD, public)
        candidate = build(base, NEW, public)
        exercise(base / "good", bootstrap, candidate, key, "done")
        exercise(base / "rollback", bootstrap, failed_start(base, candidate), key, "rolled_back")


if __name__ == "__main__":
    main()
