"""Disposable local demonstration. No NAS profile, SSH, Docker or player."""
from contextlib import closing
import json
from pathlib import Path
import secrets
import sys
import tempfile
import time
import webbrowser

from listening.store import Store
from tools.nas_migration import worker
from tools.nas_migration.launcher import Wizard, serve


def example(root):
    old, workspace = root / "legacy", root / "migration"
    workspace.mkdir()
    data = old / "data"
    data.mkdir(parents=True)
    media = old / "audio"
    media.mkdir()
    for i in range(12):
        (media / f"example-{i}.mp3").write_bytes(b"example" * 20000)
    provider = "filesystem_local--demo"
    (data / "config.json").write_text(json.dumps(dict(
        auth_mode="local", ma_url="http://ma.example:8095", ma_token="fixture", provider_id=provider,
        public_url="http://127.0.0.1:8098")))
    settings = root / "settings.json"
    settings.write_text(json.dumps({"providers": {provider: dict(
        domain="filesystem_local", enabled=True, instance_id=provider)}}))
    with closing(Store(data / worker.snap.DB)) as db:
        db.set(worker.snap.ACCOUNT_KEY, dict(id="demo", username="Example", password=secrets.token_hex()))
        for i in range(3):
            db.set(f"plan:{i}", dict(config=dict(enabled=False), progress=dict(position=i*12), archived=i==2))
        with db.write_transaction() as tx:
            for i in range(1, 8):
                tx.execute("INSERT INTO listening_history VALUES(?,?,?,?)", (f"2026-05-0{i}", "0", i*15, 30))
    return old, workspace, settings


def demo(root):
    old, workspace, settings = example(root)
    def run(action, progress):
        def step(name):
            progress(name)
            time.sleep(.24)

        def apply(name, new=False):
            peer = workspace / "prod/audio" if new else old / "audio"
            return worker.run(name, old, workspace, peer, settings, lambda: "demo", step)
        if action == "prepare":
            step("parking")
            step("permissions")
            apply("prepare")
            step("switching")
            result = apply("activate", True)
            step("starting")
            step("health")
            return result
        return apply(action)
    return Wizard(run, dict(version="3.0.13", lab=True, demo=True))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, serve(demo(Path(directory).resolve())) as server:
        print(server.link, flush=True)
        if "--no-open" not in sys.argv:
            webbrowser.open(server.link)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
