"""Bounded structured diagnostics without household credentials or raw paths.

Only the CLI installs handlers. Importing this module leaves test/application
logging alone, and log_event remains compatible with unittest.assertLogs.
"""

from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
from itertools import islice
import json
import logging
import math
import os
from pathlib import Path
import re
import stat
import sys
import threading
import time
from urllib.parse import quote, quote_plus


MAX_RECORD_BYTES = 32 * 1024
MAX_TEXT = 2048
MAX_ITEMS = 32
MAX_THROTTLE_KEYS = 1024
LOGGER = logging.getLogger("listening.events")
_context = ContextVar("listening_log_context", default=None)
_ma_timings = ContextVar("ma_timings", default=None)
_secrets: tuple[str, ...] = ()
_throttles = OrderedDict()
_lock = threading.RLock()
_SENSITIVE_KEY = re.compile(r"password|passwd|secret|token|cookie|authorization|credential|api[_-]?key|headers?|(?:^|_)config(?:$|_)", re.I)
_PRIVATE_KEY = re.compile(r"(?:^|_)(?:url|uri|path|filepath|filename|directory|audio_root|data_dir)$", re.I)
_URL = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s<>\"']+")
_HEADER = re.compile(r"\b(?:proxy-authorization|authorization|set-cookie|cookie)\b[\"']?\s*[:=].*", re.I)
_BEARER = re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+", re.I)
_ASSIGNMENT = re.compile(r"\b[\w-]*(?:password|passwd|secret|token|api[_-]?key)[\w-]*[\"']?\s*[:=]\s*(?:\"[^\"]*\"|'[^']*'|[^\s,;}\]]+)", re.I)
_CONFIG_DUMP = re.compile(r"\b(?:Config\s*\(|config(?:uration)?\s*[:=]\s*[\[{]).*", re.I)
_QUOTED_PATH = re.compile(r"([\"'])(?:[A-Za-z]:[\\/]|\\\\|/|~/).*?\1")
_PATH = re.compile(r"(?<![\w:])(?:[A-Za-z]:[\\/]|\\\\|/|~/)[^\s,;:\"'<>()[\]{}]*")
_CONTROL = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]")
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OPAQUE = re.compile(r"id_[0-9a-f]{12}\Z")
_LEVELS = {name: getattr(logging, name) for name in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")}


def register_secrets(*values):
    """Add known credentials for message/exception masking; never log them."""
    global _secrets
    with _lock:
        secrets = list(_secrets)
        for value in values:
            if not isinstance(value, str) or not value:
                continue
            # Bound both stored material and the work done for one record.
            value = value[:65536]
            for variant in (value, quote(value, safe=""), quote_plus(value), json.dumps(value)[1:-1]):
                if variant and variant not in secrets:
                    secrets.append(variant)
        _secrets = tuple(sorted(secrets[-128:], key=len, reverse=True))


def opaque_id(value):
    """A stable correlation label, rather than a raw player/user/session ID."""
    if value is None or value == "":
        return None
    material = value if isinstance(value, bytes) else str(value).encode("utf-8", errors="replace")
    return "id_" + hashlib.sha256(material).hexdigest()[:12]


def _clean_text(value, limit=MAX_TEXT):
    text = value[:65536].encode("utf-8", errors="replace").decode("utf-8")
    for secret in _secrets:
        if len(secret) < 4:
            text = re.sub(r"(?<!\w)" + re.escape(secret) + r"(?!\w)", "[redacted]", text)
        else:
            text = text.replace(secret, "[redacted]")
    text = _ANSI.sub("", text)
    text = _CONTROL.sub(" ", text)
    text = _CONFIG_DUMP.sub("[redacted configuration]", text)
    text = _HEADER.sub("[redacted header]", text)
    text = _BEARER.sub("[redacted authorization]", text)
    text = _ASSIGNMENT.sub("[redacted credential]", text)
    text = _URL.sub("[url]", text)
    text = _QUOTED_PATH.sub("[path]", text)
    text = _PATH.sub("[path]", text)
    return text[:limit] + ("…" if len(text) > limit else "")


def _exception_value(error):
    chain, seen = [], set()
    while error is not None and id(error) not in seen and len(chain) < 4:
        seen.add(id(error))
        frames, trace = [], error.__traceback__
        while trace is not None:
            code = trace.tb_frame.f_code
            frames.append({"file": _clean_text(re.split(r"[\\/]", code.co_filename)[-1], 128),
                           "function": _clean_text(code.co_name, 80), "line": trace.tb_lineno})
            trace = trace.tb_next
        try:
            message = _clean_text(str(error))
        except Exception:
            message = "Exception message unavailable"
        chain.append({"type": _clean_text(type(error).__name__, 80), "message": message,
                      "frames": frames[-8:]})
        error = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    return {"chain": chain}


def safe_value(value, *, key=None, _depth=0, _seen=None):
    """Recursively return bounded JSON-safe data, masking private field names.

    Correlation IDs (request_id/plan_id/session_id/job_id) are supported; callers
    must use opaque_id for identifiers that originate in private credentials.
    Arbitrary object reprs, config objects and traceback locals are never used.
    """
    if key is not None and (_SENSITIVE_KEY.search(str(key)) or _PRIVATE_KEY.search(str(key))):
        # A token-derived correlation hash carries no original credential.
        if isinstance(value, str) and _OPAQUE.fullmatch(value):
            return value
        return "[redacted]"
    if isinstance(value, int) and not isinstance(value, bool) and value.bit_length() > 256:
        return "[number out of range]"
    if value is None or isinstance(value, bool) or isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return _clean_text(value)
    if isinstance(value, Path):
        return "[path]"
    if isinstance(value, BaseException):
        return _exception_value(value)
    if _depth >= 8:
        return "[depth limit]"
    if _seen is None:
        _seen = set()
    if isinstance(value, (dict, list, tuple, set, frozenset)):
        if id(value) in _seen:
            return "[circular]"
        _seen.add(id(value))
        try:
            if isinstance(value, dict):
                result = {}
                for index, (name, item) in enumerate(value.items()):
                    if index >= MAX_ITEMS:
                        result["_truncated"] = True
                        break
                    name = _clean_text(name, 80) if isinstance(name, str) else "[non-string key]"
                    result[name] = safe_value(item, key=name, _depth=_depth + 1, _seen=_seen)
                return result
            result = [safe_value(item, _depth=_depth + 1, _seen=_seen)
                      for item in islice(value, MAX_ITEMS)]
            if len(value) > MAX_ITEMS:
                result.append("[items truncated]")
            return result
        finally:
            _seen.remove(id(value))
    return "<" + _clean_text(type(value).__name__, 80) + ">"


def sanitize(value):
    """Public recursive redaction helper shared with diagnostic exports."""
    return safe_value(value)


@contextmanager
def capture_ma_timings():
    """Keep startup diagnostics local to one task, without promoting every request to INFO."""
    summary = {"commands": [], "omitted": 0}
    token = _ma_timings.set(summary)
    try:
        yield summary
    finally:
        _ma_timings.reset(token)


def record_ma_timing(command, started, elapsed_ms, outcome):
    summary = _ma_timings.get()
    if summary is None:
        return
    if len(summary["commands"]) >= MAX_ITEMS:
        summary["omitted"] += 1
        return
    summary["commands"].append(dict(command=command, started_monotonic=round(started, 3),
                                    elapsed_ms=elapsed_ms, outcome=outcome))


def get_log_context():
    """Return a shallow copy of the current sanitized correlation context."""
    return dict(_context.get() or {})


@contextmanager
def log_context(**fields):
    """Attach bounded fields to this execution context, including async tasks."""
    current = dict(_context.get() or {})
    current.update(fields)
    token = _context.set(safe_value(current))
    try:
        yield
    finally:
        _context.reset(token)


def log_event(event_name, *, level="INFO", throttle_key=None, throttle_seconds=0, **fields):
    """Emit one sanitized event, optionally coalescing repeated diagnostics."""
    number = _LEVELS.get(str(level).upper(), level if type(level) is int else logging.INFO)
    if not LOGGER.isEnabledFor(number):
        return False
    name = _clean_text(str(event_name), 96)
    if throttle_key is not None and type(throttle_seconds) in (int, float) and math.isfinite(throttle_seconds) and throttle_seconds > 0:
        key = (name, opaque_id(str(throttle_key)[:2048]))
        now = time.monotonic()
        with _lock:
            previous = _throttles.pop(key, None)
            if previous and now - previous[0] < min(throttle_seconds, 86400):
                _throttles[key] = (previous[0], min(previous[1] + 1, 2**31 - 1))
                return False
            _throttles[key] = (now, 0)
            if len(_throttles) > MAX_THROTTLE_KEYS:
                _throttles.popitem(last=False)
            if previous and previous[1]:
                fields["suppressed_count"] = previous[1]
    merged = dict(_context.get() or {})
    merged.update(fields)
    LOGGER.log(number, name, extra={"event_name": name, "event_fields": safe_value(merged)})
    return True


class JSONFormatter(logging.Formatter):
    def __init__(self, max_bytes=MAX_RECORD_BYTES - 1):
        super().__init__()
        self.max_bytes = max_bytes

    def format(self, record):
        try:
            return self._format(record)
        except Exception as error:
            # Never let StreamHandler.handleError expose the original message,
            # args or a raw formatter traceback if a third-party record is odd.
            return json.dumps({"level": "ERROR", "event": "logging.format_failed",
                               "error_type": type(error).__name__})

    def _format(self, record):
        payload = {"ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
                   "level": record.levelname,
                   "event": _clean_text(getattr(record, "event_name", "log.message"), 96)}
        if record.name != LOGGER.name or not hasattr(record, "event_name"):
            payload["logger"] = _clean_text(record.name, 128)
        fields = dict(_context.get() or {})
        fields.update(getattr(record, "event_fields", {}))
        fields = safe_value(fields)
        for key, value in fields.items():
            # Absent correlation scope adds no diagnostic information. Unknown
            # availability, state and budget values remain explicit nulls.
            if value is None and key in {"request_id", "plan_id", "session_id", "player_id", "job_id", "ma_message_id", "action"}:
                continue
            if key not in payload and key not in {"truncated", "logger"}:
                payload[key] = value
        if not hasattr(record, "event_name"):
            try:
                payload["message"] = _clean_text(record.getMessage())
            except Exception:
                payload["message"] = "Log message formatting failed"
        if record.exc_info and isinstance(record.exc_info[1], BaseException):
            payload["exception"] = _exception_value(record.exc_info[1])
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if len(encoded.encode("utf-8")) <= self.max_bytes:
            return encoded
        # Preserve correlation and useful scalar metrics even for huge errors.
        payload = {key: value for key, value in payload.items()
                   if key in {"ts", "level", "logger", "event", "request_id", "plan_id", "session_id", "job_id", "ma_message_id", "error_type", "error_code", "outcome", "command"}
                   or isinstance(value, (bool, int, float))}
        payload["truncated"] = True
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if len(encoded.encode("utf-8")) > self.max_bytes:
            payload = {key: value for key, value in payload.items() if key in {"ts", "level", "event", "truncated"}}
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        return encoded


class _JSONStreamHandler(logging.StreamHandler):
    _eventlog_owned = True
    _last_error = -math.inf

    def handleError(self, record):
        # The standard handler prints record.msg/args and a raw traceback. A
        # closed container stdout must not expose the data we just sanitized.
        now = time.monotonic()
        if now - self._last_error >= 30:
            self._last_error = now
            error_type = sys.exc_info()[0]
            try:
                sys.stderr.write(json.dumps({"level": "ERROR", "event": "logging.stdout_failed",
                                             "error_type": error_type.__name__ if error_type else "OSError"}) + "\n")
            except (OSError, ValueError):
                pass


class _SecureRotatingHandler(logging.Handler):
    """One writer, exact byte accounting, private files and no symlink opens."""
    _eventlog_owned = True

    def __init__(self, directory, max_bytes, files):
        super().__init__()
        self.max_bytes, self.files = max_bytes, files
        self._fd = self._dir_fd = None
        self._last_error = -math.inf
        self._owner = None
        directory = Path(directory)
        self._directory = directory
        directory.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Root containers may write into a bind mount owned by the NAS account.
        # Keep private logs readable by that owner, without granting group/world
        # access or hardcoding host-specific UID/GID values.
        if getattr(os, "geteuid", lambda: None)() == 0:
            parent_fd = os.open(directory.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                                | getattr(os, "O_NOFOLLOW", 0))
            try:
                parent = os.fstat(parent_fd)
                if not stat.S_ISDIR(parent.st_mode):
                    raise ValueError("The log data directory must be a real directory.")
                self._owner = (parent.st_uid, parent.st_gid)
            finally:
                os.close(parent_fd)
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            pass
        if os.name == "nt":
            from .windows_files import safe
            safe(directory, directory=True)
            for child in directory.iterdir():
                if re.fullmatch(r"listening\.jsonl(?:\.[0-9]+)?", child.name):
                    safe(child)
                    if child.name != "listening.jsonl" and int(child.suffix[1:]) >= files:
                        child.unlink()
            self._fd = self._open("listening.jsonl")
            return
        self._dir_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
        try:
            if not stat.S_ISDIR(os.fstat(self._dir_fd).st_mode):
                raise ValueError("The log directory must be a real directory.")
            self._private(self._dir_fd, 0o700)
            for name in os.listdir(self._dir_fd):
                if name == "listening.jsonl" or re.fullmatch(r"listening\.jsonl\.[0-9]+", name):
                    info = os.stat(name, dir_fd=self._dir_fd, follow_symlinks=False)
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        raise ValueError("Log files must be regular files without links.")
                    if name != "listening.jsonl" and int(name.rsplit(".", 1)[-1]) >= files:
                        os.unlink(name, dir_fd=self._dir_fd)
                    else:
                        fd = self._open(name)
                        os.close(fd)
            self._fd = self._open("listening.jsonl")
        except BaseException:
            os.close(self._dir_fd)
            self._dir_fd = None
            raise

    def _private(self, fd, mode):
        if self._owner is not None:
            current = os.fstat(fd)
            if (current.st_uid, current.st_gid) != self._owner:
                os.fchown(fd, *self._owner)
        os.fchmod(fd, mode)

    def _open(self, name):
        if os.name == "nt":
            from .windows_files import open_log
            return open_log(self._directory, name, writing=True)
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0),
                     0o600, dir_fd=self._dir_fd)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Log files must be regular files without links.")
            self._private(fd, 0o600)
            return fd
        except BaseException:
            os.close(fd)
            raise

    def _rotate(self):
        os.fsync(self._fd)
        os.close(self._fd)
        self._fd = None
        if os.name == "nt":
            from .windows_files import rotate
            rotate(self._directory, self.files)
            self._fd = self._open("listening.jsonl")
            return
        oldest = "listening.jsonl" + (f".{self.files - 1}" if self.files > 1 else "")
        try:
            os.unlink(oldest, dir_fd=self._dir_fd)
        except FileNotFoundError:
            pass
        for index in range(self.files - 2, -1, -1):
            source = "listening.jsonl" + (f".{index}" if index else "")
            target = f"listening.jsonl.{index + 1}"
            try:
                os.replace(source, target, src_dir_fd=self._dir_fd, dst_dir_fd=self._dir_fd)
            except FileNotFoundError:
                pass
        self._fd = self._open("listening.jsonl")

    def emit(self, record):
        try:
            data = (self.format(record) + "\n").encode("utf-8")
            if self._dir_fd is None and os.name != "nt":
                # logging.shutdown may be called before an embedding process
                # starts another app. Reopen the original private directory,
                # never a relative file in the current working directory.
                self._dir_fd = os.open(self._directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                                       | getattr(os, "O_NOFOLLOW", 0))
                self._private(self._dir_fd, 0o700)
                self._closed = False
            if self._fd is None:
                self._fd = self._open("listening.jsonl")
            if os.fstat(self._fd).st_size and os.fstat(self._fd).st_size + len(data) > self.max_bytes:
                self._rotate()
            view = memoryview(data)
            while view:
                written = os.write(self._fd, view)
                if written <= 0:
                    raise OSError("Log write did not advance")
                view = view[written:]
        except Exception as error:
            # logging.handleError would print an unsanitized traceback to stderr.
            now = time.monotonic()
            if now - self._last_error >= 30:
                self._last_error = now
                try:
                    sys.stderr.write(json.dumps({"level": "ERROR", "event": "logging.write_failed",
                                                 "error_type": type(error).__name__}) + "\n")
                except (OSError, ValueError):
                    pass

    def flush(self):
        self.acquire()
        try:
            if self._fd is not None:
                os.fsync(self._fd)
        finally:
            self.release()

    def close(self):
        self.acquire()
        try:
            if self._fd is not None:
                try:
                    os.fsync(self._fd)
                except OSError:
                    pass
                finally:
                    os.close(self._fd)
                    self._fd = None
            if self._dir_fd is not None:
                os.close(self._dir_fd)
                self._dir_fd = None
        finally:
            self.release()
        super().close()


def configure_logging(config):
    """Install JSON stdout and private rotating files; safe to call again."""
    register_secrets(config.ma_token, *(config.mqtt.get(name) for name in ("username", "password")),
                     os.environ.get("EL_SETUP_SECRET"))
    maximum = config.log_max_bytes
    formatter = JSONFormatter(min(MAX_RECORD_BYTES - 1, maximum - 1))
    file_handler = _SecureRotatingHandler(Path(config.data_dir) / "logs", maximum, config.log_files)
    file_handler.setFormatter(formatter)
    file_handler.setLevel(_LEVELS[config.log_level])
    stream_handler = _JSONStreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    stream_handler.setLevel(_LEVELS[config.log_level])
    root = logging.getLogger()
    with _lock:
        previous = root.handlers[:]
        root.handlers[:] = [stream_handler, file_handler]
        root.setLevel(_LEVELS[config.log_level])
        logging.captureWarnings(True)
        for handler in previous:
            if getattr(handler, "_eventlog_owned", False):
                handler.close()
    return file_handler
