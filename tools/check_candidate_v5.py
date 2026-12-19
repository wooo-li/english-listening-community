"""Rehearse two local RCs without publishing an installer, feed, or key."""
import asyncio
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
import shutil
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from zoneinfo import ZoneInfo

from check_native_cutover import MAC, WINDOWS, exercise, failed_start
from check_release_v5 import run
from release_v5 import ROOT, VERSION, stage

sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from listening.engine import Engine
from listening.store import Store
from test_engine import FakeMA, ListeningClock


async def sample(root):
    """Make a real dormant plan with an interrupted session using a fake player."""
    clock = ListeningClock(ZoneInfo("UTC"))
    ma = FakeMA()
    ma.playlists["library://playlist/1"] = [{"uri": "library://track/1", "name": "QA", "duration": 45}]
    with closing(Store(root / "sample.sqlite3")) as store:
        engine = Engine(store, ma, "lab-speaker", timezone="UTC", now=lambda: clock.now,
                        monotonic=lambda: clock.mono, plan_management=True)
        config = engine.get_plan("plan_3")["config"]
        config.update(enabled=True, playlist_uri="library://playlist/1", announcements=True,
                      name="RC sample", cover_illustration=9, track_repeats=2, group_rounds=3)
        config["days"]["thu"].update(start="17:00", minutes=45)
        await engine.save_plan("plan_3", config=config)
        clock.advance(600)
        await engine.tick()
        await engine.tick()
        assert ma.serial == 1
        clock.advance(7)
        ma.current["elapsed_time"] += 7
        await engine.tick()
        await engine.command("plan_3", "pause")
        config["enabled"] = False
        await engine.save_plan("plan_3", config=config)
        await engine.close()
        plan = store.get("plan:plan_3")
    assert not plan["config"]["enabled"] and plan["progress"]["position"] == 7
    return plan


def seed(root):
    plan = asyncio.run(sample(root))
    today = datetime.now(timezone.utc).date().isoformat()
    # Preserve the clock fixture's same-day paused session across UTC test dates.
    plan = json.loads(json.dumps(plan).replace(plan["session"]["date"], today))
    with closing(sqlite3.connect(root / "listening.sqlite3")) as db, db:
        db.execute("INSERT OR REPLACE INTO state VALUES ('plan:plan_3', ?)", (json.dumps(plan),))
        db.execute("INSERT INTO listening_history VALUES (?, 'plan_3', 7, 0)", (today,))
    return plan


def verify(root, plan):
    with closing(sqlite3.connect((root / "listening.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        current = json.loads(db.execute("SELECT value FROM state WHERE key='plan:plan_3'").fetchone()[0])
        assert current["config"] == plan["config"]
        assert current["progress"] == plan["progress"], [
            k for k, v in plan["progress"].items() if current["progress"].get(k) != v
        ]
        assert db.execute("SELECT scheduled, manual FROM listening_history WHERE plan_id='plan_3'").fetchall() == [(7, 0)]


def installed_payload(output, installer, receipt):
    """Open the DMG read-only. Install services only on disposable hosted CI runners."""
    if MAC:
        mount = output / "mounted"
        mount.mkdir()
        run("hdiutil", "attach", installer, "-readonly", "-nobrowse", "-mountpoint", mount, cwd=output)
        try:
            app, = mount.glob("*.app")
            run("codesign", "--verify", "--strict", app, cwd=output)
            return shutil.copy2(app / "Contents/MacOS/CuckooCue Server", output / "CuckooCue Server")
        finally:
            run("hdiutil", "detach", mount, cwd=output)

    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("Install service packages only on disposable hosted runners")
    check = ROOT / "tools/check_native_service.py"
    if WINDOWS:
        path = Path(os.environ["ProgramData"]) / "CuckooCue Server RC/open.url"
        installed = Path(os.environ["ProgramFiles"]) / "CuckooCue Server RC/server.exe"
        run(installer, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", cwd=output)
        run("powershell.exe", "-NoProfile", "-Command",
            "if ((Get-Service CuckooCueServerRC).StartType -ne 'Automatic') { exit 1 }", cwd=output)
        admin = [sys.executable]
        probe = ["powershell.exe", "-NoProfile", "-Command", f"if (!(Test-Path '{path}')) {{exit 1}}"]
    else:
        path = Path("/var/lib/cuckoocue-server-rc/open.url")
        installed = Path("/usr/lib/cuckoocue-server-rc/server")
        run("sudo", "dpkg", "-i", installer, cwd=output)
        run("sudo", "systemctl", "is-enabled", "cuckoocue-server-rc.service", cwd=output)
        admin = ["sudo", "--preserve-env=GITHUB_ACTIONS,RUNNER_ENVIRONMENT", "/usr/bin/python3"]
        probe = ["sudo", "test", "-s", path]
    for _ in range(60):
        if subprocess.run(probe, timeout=10).returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("No setup link for installed candidate")
    run(*admin, check, path, installer, receipt["version"], cwd=output)
    return installed


def package(base, number, public):
    source, output = base / f"src{number}", base / f"out{number}"
    stage(source, public, rc=number)
    run(sys.executable, "tools/release_v5.py", "desktop", output, cwd=source)
    if MAC:
        binary = output / "CuckooCue Server.app/Contents/MacOS/CuckooCue Server"
    elif WINDOWS:
        binary = source / "dist/server.exe"
    else:
        binary = output / "unpacked/usr/lib/cuckoocue-server-rc/server"
    receipt = json.loads((output / "receipt.json").read_bytes())
    installer = output / receipt["installer"]
    assert receipt["version"] == VERSION + f"rc{number}" and receipt["channel"] == "candidate"
    assert hashlib.sha256(installer.read_bytes()).hexdigest() == receipt["sha256"]
    if number == 1:
        binary = installed_payload(output, installer, receipt)
    assert hashlib.sha256(binary.read_bytes()).hexdigest() == receipt["payload"]
    assert receipt["size"] == installer.stat().st_size
    assert receipt["tree"] == subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=ROOT, text=True).strip()
    print("Candidate receipt", json.dumps(receipt, sort_keys=True), flush=True)
    return binary


def rehearse(base, first, second, key):
    for case, payload, expected in (("good", second, "done"),
                                    ("rollback", failed_start(base, second), "rolled_back")):
        start = time.monotonic()
        root = base / case
        exercise(root, first, payload, key, expected, old=VERSION+"rc1", new=VERSION+"rc2",
                 channel="candidate", seed=seed, verify=verify)
        print("Verified Plan 3, history, backup and restart", expected, round(time.monotonic()-start, 1), "s")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        key, public = base / "test.key", base / "test.pem"
        run("openssl", "genrsa", "-out", key, "2048", cwd=base)
        run("openssl", "rsa", "-in", key, "-pubout", "-out", public, cwd=base)
        rehearse(base, package(base, 1, public), package(base, 2, public), key)
