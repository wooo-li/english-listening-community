"""A 5.x container may initialize a fresh home or reopen its own volume."""
from contextlib import contextmanager
import os

MARK = ".cuckoocue-container-5"
REFUSED = "Existing or unknown household. Open the original installation. 请打开原家庭，勿复用已有数据目录。"


@contextmanager
def household(root, *, wizard=False):
    import fcntl
    # Lock the directory without adding even a lock file to a legacy volume.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        marker = root / MARK
        if marker.is_symlink() or (marker.exists() and not marker.is_dir()):
            raise ValueError(REFUSED)
        if not marker.exists():
            # A manual installation supplies its initial config before first run.
            allowed = set() if wizard else {"config.json"}
            if set(os.listdir(root)) - allowed:
                raise ValueError(REFUSED)
            marker.mkdir(mode=0o700)
            os.fsync(fd)
        if wizard and not (root / "config.json").exists() and (root / "listening.sqlite3").exists():
            raise ValueError(REFUSED)
        yield
    finally:
        os.close(fd)
