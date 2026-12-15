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
    import fcntl

    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(data / "server.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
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
