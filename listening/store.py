"""Small durable JSON store shared by plans and content imports."""

from __future__ import annotations

from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path
import sqlite3
import threading


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        os.chmod(self.path, 0o600)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False, timeout=15)
        with self._connection:
            self._connection.execute("PRAGMA journal_mode=WAL")
            self._connection.execute("PRAGMA synchronous=FULL")
            self._connection.execute(
                "CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )

            self._connection.execute("""
                CREATE TABLE IF NOT EXISTS listening_history (
                    day TEXT NOT NULL, plan_id TEXT NOT NULL,
                    scheduled REAL NOT NULL, manual REAL NOT NULL,
                    PRIMARY KEY(day, plan_id)
                )
            """)

    @contextmanager
    def write_transaction(self):
        with self._lock, self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            yield self._connection

    def get(self, key, default=None):
        with self._lock:
            row = self._connection.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else copy.deepcopy(default)

    def set(self, key, value):
        with self._lock, self._connection:
            self._write_value(key, value)

    def _write_value(self, key, value):
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        self._connection.execute(
            "INSERT INTO state(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, encoded)
        )

    def save_plan(self, state):
        """Checkpoint the cursor and its cumulative daily counters together."""
        daily = state["daily"]
        totals = daily.get("listening_seconds")
        with self._lock, self._connection:
            self._write_value("plan:" + state["id"], state)
            if totals:
                self._connection.execute("""
                    INSERT INTO listening_history(day, plan_id, scheduled, manual) VALUES(?,?,?,?)
                    ON CONFLICT(day, plan_id) DO UPDATE SET
                        scheduled=excluded.scheduled, manual=excluded.manual
                """, (daily["date"], state["id"], totals["scheduled"], totals["manual"]))

    def listening_totals(self, start, end):
        with self._lock:
            rows = self._connection.execute("""
                SELECT day, SUM(scheduled), SUM(manual) FROM listening_history
                WHERE day BETWEEN ? AND ? GROUP BY day
            """, (start, end)).fetchall()
        return {day: (round(scheduled), round(manual)) for day, scheduled, manual in rows}

    def delete(self, key):
        with self._lock, self._connection:
            self._connection.execute("DELETE FROM state WHERE key=?", (key,))

    def items(self, prefix=""):
        with self._lock:
            rows = self._connection.execute(
                "SELECT key,value FROM state WHERE substr(key,1,?)=? ORDER BY key",
                (len(prefix), prefix),
            ).fetchall()
        return {key: json.loads(value) for key, value in rows}

    def created_playlist_uris(self):
        """Read confirmed creations without loading the track arrays in each receipt."""
        with self._lock:
            rows = self._connection.execute("""
                SELECT json_extract(value, '$.uri') FROM state
                WHERE key GLOB 'playlist-operation:*'
                  AND json_extract(value, '$.phase') = 'done'
                  AND json_type(value, '$.original') = 'null'
                UNION
                SELECT json_extract(value, '$.playlist.uri') FROM state
                WHERE key GLOB 'import:*' AND json_extract(value, '$.status') = 'ready'
            """).fetchall()
        return {uri for (uri,) in rows if uri}

    def close(self):
        with self._lock:
            self._connection.close()
