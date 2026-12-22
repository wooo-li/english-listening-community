"""Resolve installation identity independently of the running program version."""
from dataclasses import dataclass
import hashlib
import json
from contextlib import closing
from pathlib import Path
import sqlite3

from .native import deployment_for


@dataclass(frozen=True)
class Installation:
    root: Path
    data: Path
    audio: Path
    instance: str

    @property
    def database(self):
        return self.data / "listening.sqlite3"

    @property
    def config(self):
        return self.root / "config.json"

    @classmethod
    def load(cls, root):
        from listening.config import Config

        root = Path(root).resolve()
        path = root / "config.json"
        settings = json.loads((root / "settings.json").read_text(encoding="utf-8"))
        cfg = Config.load(path, deployment=deployment_for(path))
        identity = settings["identity"]
        if not isinstance(identity, str) or len(identity) != 64:
            raise ValueError("Invalid installation identity")
        # Legacy managed previews always kept state next to settings. A custom
        # layout must be explicitly provisioned by the installer, never inferred
        # from a changed config or the absence of an existing database.
        expected = (root / settings.get("state", ".")).resolve()
        if cfg.data_dir != expected or path.is_symlink() or cfg.audio_root in root.parents or cfg.audio_root == root:
            raise ValueError("Installation layout mismatch")
        layout = cls(root, expected, cfg.audio_root, hashlib.sha256(identity.encode()).hexdigest())
        if layout.database.is_symlink():
            raise ValueError("Invalid installation database")
        return layout

    def verify(self, *, initialize=False):
        """Called under the server lock at initialization. Helpers only read."""
        if self.database.is_symlink():
            raise ValueError("Unexpected installation link")
        settings = json.loads((self.root / "settings.json").read_text())
        if not self.database.is_file():
            if not initialize or settings.get("new_instance") is not True:
                raise ValueError("Missing existing database")
            from listening.store import Store
            Store(self.database).close()
        mode = "rw" if initialize else "ro"
        with closing(sqlite3.connect(self.database.as_uri() + "?mode=" + mode, uri=True)) as db:
            if initialize:
                db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM state WHERE key='native:instance'").fetchone()
            if row is None and initialize and not settings.get("bound"):
                db.execute("INSERT INTO state VALUES ('native:instance', ?)", (json.dumps(self.instance),))
                db.commit()
            elif row is None or json.loads(row[0]) != self.instance:
                raise ValueError("Installation identity mismatch")
        if initialize and not settings.get("bound"):
            import tempfile
            import os
            settings.update(bound=True, new_instance=False)
            with tempfile.NamedTemporaryFile(dir=self.root, mode="w", delete=False) as out:
                json.dump(settings, out)
                out.flush()
                os.fsync(out.fileno())
            Path(out.name).replace(self.root / "settings.json")
        return self
