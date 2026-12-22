"""Disposable Linux runners only. No published ports or network access."""
from contextlib import closing, ExitStack
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from check_compose_recovery import PROBE
from release_v5 import ROOT, IMAGE, VERSION

sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from tools import container_handoff as move
from test_household_baseline import legacy_home
from legacy_household import DB, Store


def docker(*args, password=None):
    return subprocess.check_output(["docker", "--host", "unix:///var/run/docker.sock", *args],
                                   text=True, input=password, timeout=100).strip()


def main():
    if (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or sys.platform != "linux"):
        raise RuntimeError("Requires a disposable Linux runner")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        root = Path(tmp)
        old = root / "old"
        old.mkdir()
        password = secrets.token_urlsafe(24)
        legacy_home(old, password)
        # No scheduler can fire, independently of the runner's wall clock.
        with closing(Store(old / "data" / DB)) as db:
            plan = db.get("plan:plan_3")
            plan["config"]["enabled"] = plan["draft"]["enabled"] = False
            db.set("plan:plan_3", plan)
        cfg = old / "data/config.json"
        cfg.write_text(json.dumps(dict(json.loads(cfg.read_text()), ma_url="http://127.0.0.1:8095",
                                       host="127.0.0.1", public_url="http://127.0.0.1:8098", port=8098)))
        containers = []

        def create(home, version):
            cid = docker("create", "--network", "none", "--restart=no", "--pull=never",
                         "--user", f"{os.getuid()}:{os.getgid()}",
                         "-v", f"{home}/data:/data", "-v", f"{home}/audio:/media/english",
                         IMAGE + version, "python", "-m", "listening.first_run")
            cleanup.callback(docker, "rm", "-f", cid)
            containers.append(cid)
            return cid

        def parked():
            for cid in containers:
                item, = json.loads(docker("inspect", "--type", "container", cid))
                if (item["Id"] != cid or item["State"]["Status"] not in {"exited", "created"}
                        or item["HostConfig"]["RestartPolicy"]["Name"] != "no"):
                    raise RuntimeError("Expected stopped isolated containers")
            return containers[0]

        def login(cid, version):
            parked()
            docker("start", cid)
            result = docker("exec", "-i", cid, "python", "-c", PROBE, "login", version, "Household",
                            password=password)
            assert result.endswith("verified")
            docker("stop", "-t", "30", cid)
            parked()

        first = create(old, "3.0.13")
        login(first, "3.0.13")
        with closing(Store(old / "data" / DB)) as db:
            before = db.get("plan:plan_3")
            history = db.listening_totals("2026-12-16", "2026-12-17")
            assert before["progress"]["position"] == 7 and history["2026-12-17"] == (0, 7)
        # Inject failure at the last reversible point before the first start.
        retired = root / "failed"
        move.prepare(old, retired, parked=parked)
        move.switch(old, retired, parked=parked)
        move.switch(old, retired, parked=parked, rollback=True)
        login(first, "3.0.13")
        # Exercise the external filesystem case with a second, read-only mount.
        # The fixture supplies MA's provider ID. No MA server runs in CI.
        provider = "filesystem_local--fixture"
        cfg.write_text(json.dumps(dict(json.loads(cfg.read_text()), provider_id=provider)))

        def shared(home):
            cid = docker("create", "--network", "none", "--restart=no", "--pull=never",
                         "--mount", f"type=bind,src={home}/audio,dst=/media/english,readonly",
                         IMAGE + VERSION)
            cleanup.callback(docker, "rm", cid)
            info, = json.loads(docker("inspect", "--type", "container", cid))
            mount, = [m for m in info["Mounts"] if m["Destination"] == "/media/english"]
            assert not mount["RW"]
            return move.SharedAudio(provider, Path(mount["Destination"]), Path(mount["Source"]))

        dest = root / "cuckoocue" / "prod"
        dest.parent.mkdir()
        move.prepare(old, dest, parked=parked, shared_audio=shared(old))
        move.switch(old, dest, parked=parked, shared_audio=shared(dest))
        assert json.loads((dest / "data/config.json").read_text())["provider_id"] == provider
        for _ in range(2):
            login(create(dest, VERSION), VERSION)
            with closing(Store(dest / "data" / DB)) as db:
                after = db.get("plan:plan_3")
                assert all(after[k] == before[k] for k in ("config", "draft", "progress", "fallback_cover"))
                assert db.listening_totals("2026-12-16", "2026-12-17") == history
                assert (dest / "audio/故事.mp3").read_bytes() == b"fixture"
        move.switch(old, dest, parked=parked, rollback=True, shared_audio=shared(old))
        login(first, "3.0.13")
        print("Verified v3.0.13 cold rollback and two isolated 5.x starts with login, Plan 3 and history")


if __name__ == "__main__":
    main()
