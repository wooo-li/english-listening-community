"""Run inside the existing listening container before replacing it."""
import json
import os
from datetime import datetime
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from zoneinfo import ZoneInfo

from listening.engine import next_start

config = Path("/data/config.json")
settings = json.loads(config.read_text())
now = datetime.now(ZoneInfo(settings["timezone"]))
os.umask(0o077)
data = Path(settings["data_dir"])
with sqlite3.connect((data / "listening.sqlite3").as_uri() + "?mode=ro", uri=True) as source:
    for (raw,) in source.execute("SELECT value FROM state WHERE key LIKE 'plan:%'"):
        plan = json.loads(raw)
        if plan.get("archived") or plan["progress"].get("completed"):
            continue
        due = next_start(plan["config"], now, plan.get("skipped_date"))
        if ((plan.get("session") or {}).get("status") == "playing" or
                (due and datetime.fromisoformat(due).timestamp() - now.timestamp() <= 300)):
            print("Playback active or scheduled within five minutes. Try again later.", file=sys.stderr)
            raise SystemExit(75)
    backup = Path(tempfile.mkdtemp(prefix="pre-upgrade-", dir=data))
    with sqlite3.connect(backup / "listening.sqlite3") as dest:
        source.backup(dest)
    shutil.copy2(config, backup / "config.json")
    print("Upgrade backup:", backup)
