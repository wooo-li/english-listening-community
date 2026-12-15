"""Bounded, authenticated diagnostic downloads; never include raw private state."""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import platform
import stat
import zipfile

from . import __version__
from .eventlog import opaque_id, sanitize

MAX_RECORD_BYTES = 65536
MAX_EXPORT_BYTES = 70 * 1024 * 1024


def _snapshot(states):
    plans = []
    for state in states:
        config, progress = state.get("config", {}), state.get("progress", {})
        daily, session = state.get("daily", {}), state.get("session") or {}
        plans.append({
            "plan_id": state.get("id"), "revision": state.get("revision"),
            "enabled": bool(config.get("enabled")), "output_id": opaque_id(config.get("player_id", "")),
            "plays_per_track": config.get("track_repeats"), "playlist_rounds": config.get("group_rounds"),
            "playback_state": state.get("playback_state"),
            "progress": {key: progress.get(key) for key in ("track_index", "repeat_index", "round_index", "position", "completed", "track_count")},
            "daily": {key: daily.get(key) for key in ("target_seconds", "played_seconds", "remaining_seconds", "scheduled_pending")},
            "session": {key: session.get(key) for key in ("id", "kind", "status", "shared", "allocated_seconds", "remaining_seconds")},
        })
    return sanitize(plans)


def diagnostics_archive(config, states):
    """Read only known JSONL log names. Symlinks, raw configs and DBs stay out."""
    root = Path(config.data_dir)
    logs = root / "logs"
    output = io.BytesIO()
    remaining = min(MAX_EXPORT_BYTES, config.log_max_bytes * config.log_files)
    output_remaining = remaining
    byte_budget = remaining
    truncated = False
    exported = records = skipped = 0
    log_names = ["listening.jsonl"] + [f"listening.jsonl.{n}" for n in range(1, config.log_files)]
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        try:
            if os.name == "nt":
                from .windows_files import open_log, safe
                safe(logs, directory=True)
                directory_fd = logs
            else:
                directory_fd = os.open(logs, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
                if not stat.S_ISDIR(os.fstat(directory_fd).st_mode):
                    os.close(directory_fd)
                    directory_fd = None
        except OSError:
            directory_fd = None
        if directory_fd is not None:
            try:
                for name in log_names:
                    if remaining <= 0:
                        break
                    try:
                        if os.name == "nt":
                            fd = open_log(logs, name)
                        else:
                            fd = os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), dir_fd=directory_fd)
                    except (FileNotFoundError, OSError):
                        continue
                    with os.fdopen(fd, "rb") as source:
                        info = os.fstat(source.fileno())
                        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                            continue
                        with archive.open("logs/" + name, "w") as target:
                            overlong = False
                            while remaining > 0:
                                line = source.readline(min(MAX_RECORD_BYTES + 1, remaining))
                                if not line:
                                    break
                                remaining -= len(line)
                                if overlong or len(line) > MAX_RECORD_BYTES or not line.endswith(b"\n"):
                                    if not overlong:
                                        skipped += 1
                                    overlong = not line.endswith(b"\n")
                                    continue
                                try:
                                    record = json.loads(line)
                                    if not isinstance(record, dict):
                                        raise ValueError("Not an event record")
                                    safe = json.dumps(sanitize(record), ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode() + b"\n"
                                except (ValueError, UnicodeError, TypeError, RecursionError):
                                    skipped += 1
                                    continue
                                if len(safe) > output_remaining:
                                    truncated = True
                                    break
                                target.write(safe)
                                output_remaining -= len(safe)
                                records += 1
                        exported += 1
                        if truncated:
                            break
            finally:
                if os.name != "nt":
                    os.close(directory_fd)
        metadata = {"log_files_exported": exported, "records_exported": records,
                    "records_skipped": skipped, "truncated": truncated or remaining <= 0,
                    "input_bytes": byte_budget-remaining, "output_bytes": byte_budget-output_remaining}
        report = {"version": __version__, "generated_at": datetime.now(timezone.utc).isoformat(),
                  "runtime": {"python": platform.python_version(), "system": platform.system()},
                  "timezone": config.timezone,
                  "logging": {"level": config.log_level, "files": config.log_files, "max_bytes": config.log_max_bytes},
                  "export": metadata, "plans": _snapshot(states)}
        archive.writestr("report.json", json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
        archive.writestr("README.txt", "English Listening diagnostics\n\n"
            "Includes application event times, internal plan/session IDs, pseudonymous output IDs, "
            "and a bounded snapshot of progress. Request acceptance and observed player state "
            "do not prove that a physical speaker was audible.\n\n"
            "Does not include audio, database files, account data, raw configuration, passwords, "
            "cookies, password reset codes or Music Assistant tokens. The separate MA container logs "
            "are not included. Malformed/partial log lines are omitted.\n")
    return output.getvalue(), metadata
