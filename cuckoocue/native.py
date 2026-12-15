"""Native launcher resources. No implicit platform detection in the service."""
from contextlib import contextmanager
import os
import socket

from .platform import Deployment


def deployment_for(path):
    root = path.expanduser().resolve().parent
    return Deployment(root, root / "audio")


@contextmanager
def ownership(data):
    # Never unlink this file. Waiters must lock the same inode after a crash.
    with file_lock(data / "server.lock"):
        yield


@contextmanager
def file_lock(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("Unexpected lock link")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            except PermissionError as error:
                raise BlockingIOError("Already owned") from error
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


@contextmanager
def server_socket(config):
    with ownership(config.data_dir):
        # Bind before Store initialization, including recovery and upgrade ACK reset.
        family = socket.AF_INET6 if ":" in config.host else socket.AF_INET
        with socket.create_server((config.host, config.port), family=family) as listener:
            yield listener
