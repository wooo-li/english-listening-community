"""Windows log storage in a service-private directory with inherited ACLs."""
import os
from pathlib import Path
import stat


def safe(path, *, directory=False):
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("Unexpected reparse point")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise OSError("Expected directory")
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise OSError("Unsafe log file")
    return info


def open_log(directory, name, *, writing=False):
    safe(directory, directory=True)
    path = directory / name
    try:
        safe(path)
    except FileNotFoundError:
        if not writing:
            raise
    mode = os.O_APPEND | os.O_WRONLY | os.O_CREAT if writing else os.O_RDONLY
    fd = os.open(path, mode | getattr(os, "O_BINARY", 0), 0o600)
    try:
        if not os.path.samestat(os.fstat(fd), safe(path)):
            raise OSError("Changed log file")
        return fd
    except BaseException:
        os.close(fd)
        raise


def rotate(directory, files):
    safe(directory, directory=True)
    def path(index):
        return directory / ("listening.jsonl" + (f".{index}" if index else ""))
    for index in reversed(range(files)):
        src = path(index)
        try:
            safe(src)
        except FileNotFoundError:
            continue
        if index == files - 1:
            src.unlink()
        else:
            src.replace(path(index + 1))
