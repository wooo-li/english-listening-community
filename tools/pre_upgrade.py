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
try:
    from listening.upgrade_policy import upgrade_block_reason
except ModuleNotFoundError as error:
    if error.name != "listening.upgrade_policy":
        raise
    # This script also runs on stdin inside older, already installed images.
    from listening.engine import next_start

    def upgrade_block_reason(plan, now, automatic_hold=None):
        if (plan.get("session") or {}).get("status") == "playing":
            return "playing"
        cfg = plan["config"]
        if plan.get("archived") or plan["progress"].get("completed") or not cfg["enabled"]:
            return None
        today = now.date().isoformat()
        rule = cfg["days"]["mon tue wed thu fri sat sun".split()[now.weekday()]]
        if plan.get("skipped_date") != today and rule["enabled"]:
            daily = plan.get("daily") or {}
            if daily.get("date") == today and daily.get("scheduled_pending"):
                return "pending"
            hour, minute = map(int, rule["start"].split(":"))
            start = now.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
            if (plan.get("last_schedule") != start.isoformat()
                    and -300 <= now.timestamp() - start.timestamp() < rule["minutes"] * 60):
                return "scheduled"
        future = next_start(cfg, now, plan.get("skipped_date"))
        if future and datetime.fromisoformat(future).timestamp() - now.timestamp() <= 300:
            return "imminent"
        return None


def pre_upgrade(config, *, check_only=False, deployment=None):
    settings = json.loads(config.read_text())
    now = datetime.now(ZoneInfo(settings.get("timezone", Config.timezone)))
    if deployment is None:
        data = config.parent / Path(settings.get("data_dir", Config.data_dir)).expanduser()
    else:
        data = Config.load(config, deployment=deployment).data_dir
    with closing(sqlite3.connect((data / "listening.sqlite3").as_uri() + "?mode=ro", uri=True)) as source:
        source.execute("BEGIN")
        active = source.execute("SELECT value FROM state WHERE key='engine:active'").fetchone()
        if active and json.loads(active[0]):
            print("Playback or recovery is active. Try again after listening.", file=sys.stderr)
            raise SystemExit(75)
        hold = source.execute("SELECT value FROM state WHERE key='engine:automatic_hold'").fetchone()
        for (raw,) in source.execute("SELECT value FROM state WHERE key LIKE 'plan:%'"):
            reason = upgrade_block_reason(json.loads(raw), now, json.loads(hold[0]) if hold else None)
            if reason:
                print(f"Playback blocks upgrade ({reason}). Try again later.", file=sys.stderr)
                raise SystemExit(75)
        if check_only:
            return
        backup = Path(tempfile.mkdtemp(prefix="pre-upgrade-", dir=data))
        with closing(sqlite3.connect(backup / "listening.sqlite3")) as dest:
            source.backup(dest)
            if dest.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise RuntimeError("Database backup verification failed")
        shutil.copy2(config, backup / "config.json")
        if deployment is not None:
            shutil.copy2(config.parent / "settings.json", backup / "settings.json")
        print("Upgrade backup:", backup)
        return backup


if __name__ == "__main__":
    os.umask(0o077)
    pre_upgrade(Path("/data/config.json"), check_only="--check-only" in sys.argv)
