"""Run inside the existing listening container before replacing it."""
from contextlib import closing
import json
import os
from datetime import datetime
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from zoneinfo import ZoneInfo

from listening.config import Config
from listening.engine import next_start


def pre_upgrade(config, *, check_only=False):
    settings = json.loads(config.read_text())
    now = datetime.now(ZoneInfo(settings.get("timezone", Config.timezone)))
    data = Path(settings.get("data_dir", Config.data_dir))
    with closing(sqlite3.connect((data / "listening.sqlite3").as_uri() + "?mode=ro", uri=True)) as source:
        active = source.execute("SELECT value FROM state WHERE key='engine:active'").fetchone()
        if active and json.loads(active[0]):
            print("Playback or recovery is active. Try again after listening.", file=sys.stderr)
            raise SystemExit(75)
        for (raw,) in source.execute("SELECT value FROM state WHERE key LIKE 'plan:%'"):
            plan = json.loads(raw)
            if plan.get("archived") or plan["progress"].get("completed"):
                continue
            due = next_start(plan["config"], now, plan.get("skipped_date"))
            if ((plan.get("session") or {}).get("status") == "playing" or
                    (due and datetime.fromisoformat(due).timestamp() - now.timestamp() <= 300)):
                print("Playback active or scheduled within five minutes. Try again later.", file=sys.stderr)
                raise SystemExit(75)
        if check_only:
            return
        backup = Path(tempfile.mkdtemp(prefix="pre-upgrade-", dir=data))
        with closing(sqlite3.connect(backup / "listening.sqlite3")) as dest:
            source.backup(dest)
            if dest.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise RuntimeError("Database backup verification failed")
        shutil.copy2(config, backup / "config.json")
        print("Upgrade backup:", backup)


if __name__ == "__main__":
    os.umask(0o077)
    pre_upgrade(Path("/data/config.json"), check_only="--check-only" in sys.argv)
