"""Exercise the real Linux volume export only on a disposable hosted runner."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    if (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or sys.platform != "linux"):
        raise RuntimeError("Use the disposable Linux preview workflow")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import native_migration as move
    from native_volumes import ParkedVolumes, rehearse
    from listening.store import Store

    def docker(*args):
        return subprocess.check_output(["docker", "--host", "unix:///var/run/docker.sock", *args],
                                       text=True, timeout=150).strip()

    names = {"cuckoocue_data", "cuckoocue-wizard-audio"}
    if names.intersection(docker("volume", "ls", "--quiet").splitlines()):
        raise RuntimeError("Expected an empty host")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        data = base / "data"
        data.mkdir()
        db = Store(data / move.DB)
        db.set(move.ACCOUNT_KEY, {"id": "family"})
        db.set("plan:plan_3", {"config": {"enabled": False}, "progress": {"position": 31}})
        db.close()
        move.write(data / "config.json", dict(auth_mode="local", provider_id="builtin",
                   ma_url="http://ma.example:8095", ma_token="fixture", host="0.0.0.0",
                   public_url="http://127.0.0.1:19098", timezone="Asia/Singapore"))
        container = docker("create", "--restart=no", "--network=host",
                           "--label", "com.docker.compose.project=cuckoocue",
                           "--label", "com.docker.compose.service=listening-service",
                           "-e", "CC_DESKTOP=1", "-v", "cuckoocue_data:/data",
                           "-v", "cuckoocue-wizard-audio:/media/english",
                           "-v", f"{data}:/fixture:ro", "busybox:1.37.0", "sh", "-ec",
                           "cp /fixture/* /data/ && echo fixture > /media/english/story")
        docker("start", "-a", container)
        source, dest = ParkedVolumes("linux", container), base / "new"
        source.registry = lambda: base
        initial = source.inspect()
        rehearse(source, dest)
        assert (dest / "audio/story").read_text().strip() == "fixture"
        db = Store(dest / move.DB)
        try:
            assert db.get(move.ACCOUNT_KEY)["id"] == "family"
            assert db.get("plan:plan_3")["progress"]["position"] == 31
        finally:
            db.close()
        assert rehearse(source, dest, trial=True)["phase"] == "trial"
        assert rehearse(source, dest, authorize=True)["phase"] == "active"
        rehearse(source, dest, rollback=True)
        assert not (dest / "config.json").exists()
        source.check(initial)
        print("Isolated Docker export, verification and cold rollback passed")


if __name__ == "__main__":
    main()
