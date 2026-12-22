"""Validated deployment settings; credentials stay outside source control."""

from __future__ import annotations

from dataclasses import MISSING, dataclass, field, fields
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cuckoocue.platform import CONTAINER


_INSTANCE_ID = re.compile(r"[a-z0-9][a-z0-9_]{0,47}")
_PLACEHOLDER = re.compile(r"^(?:replace(?:[_\s-]|$)|your(?:[_\s-]|$)|change[_-]?me|example(?:[_\s-]|$)|<|\$\{)", re.I)


def _text(value, name):
    if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{name} must be a non-empty string without control characters.")
    return value


def _configured(value, name):
    value = _text(value, name)
    if _PLACEHOLDER.match(value.strip()):
        raise ValueError(f"{name} must be configured; example placeholders are not credentials or IDs.")
    return value


def _port(value, name):
    if type(value) is not int or not 1 <= value <= 65535:
        raise ValueError(f"{name} must be an integer between 1 and 65535.")


def _url(value, name, *, root=False):
    value = _text(value, name)
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme in {"http", "https"} and parsed.hostname
                 and parsed.username is None and parsed.password is None
                 and not parsed.query and not parsed.fragment
                 and not any(char in parsed.netloc for char in '<>"{}$')
                 and not any(char.isspace() for char in value))
        if parsed.port is not None:
            valid = valid and 1 <= parsed.port <= 65535
        if root:
            valid = valid and parsed.path in {"", "/"}
    except ValueError:
        valid = False
    if not valid:
        suffix = " at the service root" if root else ""
        raise ValueError(f"{name} must be an HTTP or HTTPS URL{suffix}, without inline credentials, query or fragment.")
    return value.rstrip("/")


def _topic(value, name):
    value = _text(value, name)
    if (any(char in value for char in "+#") or any(char.isspace() for char in value)
            or value.startswith("/") or value.endswith("/") or "//" in value):
        raise ValueError(f"{name} must be a relative MQTT topic prefix without wildcards or empty levels.")


@dataclass
class Config:
    ma_url: str
    ma_token: str = field(repr=False)
    ha_url: str
    public_url: str
    player_id: str
    provider_id: str
    audio_root: Path = CONTAINER.audio_root
    data_dir: Path = CONTAINER.data_dir
    timezone: str = "UTC"
    host: str = "0.0.0.0"
    port: int = 8098
    mqtt: dict = field(default_factory=dict, repr=False)
    auth_mode: str = "ha"
    log_level: str = "INFO"
    log_max_bytes: int = 10 * 1024 * 1024
    log_files: int = 7
    announcement_base_url: str = ""

    _deployment = CONTAINER

    @property
    def native(self):
        return not self._deployment.container

    def announcement_origin(self, family_address=None):
        """Address from which MA (not the speaker or the UI) fetches our clips."""
        if self.announcement_base_url:
            return self.announcement_base_url
        loopback = {"127.0.0.1", "localhost", "::1"}
        if (self.native and urlsplit(self.ma_url).hostname not in loopback
                and urlsplit(self.public_url).hostname in loopback
                and (not family_address or self.host in loopback)):
            # Do not send a remote server a URL pointing to itself.
            return None
        origin = self._deployment.callback(self.public_url, self.ma_url, self.port, family_address)
        return _url(origin, "family address", root=True) if origin != self.public_url else origin

    def validate(self, *, base_dir: Path | None = None, check_paths: bool = True):
        """Validate without network access, playback or creating directories.

        Setup tools may skip filesystem checks for paths in a container rather
        than the current host. The production loader keeps those checks enabled.
        """
        if self.auth_mode not in ("ha", "local"):
            raise ValueError("auth_mode must be ha or local.")
        if self.log_level not in ("DEBUG", "INFO", "WARNING", "ERROR"):
            raise ValueError("log_level must be DEBUG, INFO, WARNING or ERROR.")
        if type(self.log_max_bytes) is not int or not 1024 <= self.log_max_bytes <= 100 * 1024 * 1024:
            raise ValueError("log_max_bytes must be an integer between 1024 and 104857600.")
        if type(self.log_files) is not int or not 1 <= self.log_files <= 30:
            raise ValueError("log_files must be an integer between 1 and 30, including the current file.")
        for name in ("ma_url", "public_url"):
            setattr(self, name, _url(getattr(self, name), name, root=name == "public_url"))
        if self.announcement_base_url:
            self.announcement_base_url = _url(self.announcement_base_url, "announcement_base_url", root=True)
        if self.auth_mode != "local" or self.ha_url != "":
            self.ha_url = _url(self.ha_url, "ha_url")
        for name in ("ma_token", "provider_id"):
            _configured(getattr(self, name), name)
        if self.auth_mode != "local" or self.player_id != "":
            _configured(self.player_id, "player_id")
        _text(self.timezone, "timezone")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("timezone must be a valid IANA time zone.") from None
        _text(self.host, "host")
        if any(char.isspace() for char in self.host) or any(char in self.host for char in '/?#<>"{}$'):
            raise ValueError("host must be a bind hostname or IP address.")
        _port(self.port, "port")
        base_dir = Path(base_dir or Path.cwd()).resolve()
        for name in ("audio_root", "data_dir"):
            value = getattr(self, name)
            if not isinstance(value, (str, Path)) or not str(value).strip() or "\x00" in str(value):
                raise ValueError(f"{name} must be a non-empty filesystem path.")
            path = Path(value).expanduser()
            try:
                path = path if path.is_absolute() else base_dir / path
                # A host-side setup tool cannot resolve a container's symlinks
                # (for example macOS /tmp -> /private/tmp). Runtime validation
                # resolves the actual filesystem before checking private state.
                path = path.resolve() if check_paths else Path(os.path.abspath(path))
            except (OSError, RuntimeError, ValueError):
                raise ValueError(f"{name} is not a valid filesystem path.") from None
            setattr(self, name, path)
        if self.data_dir == self.audio_root or self.audio_root in self.data_dir.parents:
            raise ValueError("data_dir must be outside audio_root so private state is not included in the audio library.")
        if check_paths:
            if not self.native and not self.audio_root.is_dir():
                raise ValueError("audio_root must be an existing directory.")
            if not self.native and not os.access(self.audio_root, os.R_OK | os.W_OK | os.X_OK):
                raise ValueError("audio_root must be readable, writable and searchable by the service user.")
            if self.data_dir.exists() and not self.data_dir.is_dir():
                raise ValueError("data_dir must be a directory.")
            parent = self.data_dir
            while not parent.exists():
                parent = parent.parent
            if not parent.is_dir() or not os.access(parent, os.R_OK | os.W_OK | os.X_OK):
                raise ValueError("data_dir or its nearest existing parent must be readable, writable and searchable by the service user.")
        if not isinstance(self.mqtt, dict):
            raise ValueError("mqtt must be an object, or an empty object to disable MQTT.")
        if self.mqtt:
            if "host" in self.mqtt:
                host = _text(self.mqtt["host"], "mqtt.host")
                if any(char.isspace() for char in host) or any(char in host for char in '/?#<>"{}$'):
                    raise ValueError("mqtt.host must be a hostname or IP address.")
            if "port" in self.mqtt:
                _port(self.mqtt["port"], "mqtt.port")
            for name in ("prefix", "discovery_prefix"):
                if name in self.mqtt:
                    _topic(self.mqtt[name], "mqtt." + name)
            if "client_id" in self.mqtt:
                client_id = _text(self.mqtt["client_id"], "mqtt.client_id")
                if len(client_id) > 128 or any(char.isspace() for char in client_id):
                    raise ValueError("mqtt.client_id must be at most 128 characters without whitespace.")
            if "instance_id" in self.mqtt:
                value = self.mqtt["instance_id"]
                if not isinstance(value, str) or not _INSTANCE_ID.fullmatch(value):
                    raise ValueError("mqtt.instance_id must match [a-z0-9][a-z0-9_]{0,47}.")
            for name in ("username", "password"):
                if name in self.mqtt:
                    _configured(self.mqtt[name], "mqtt." + name)
            if "password" in self.mqtt and "username" not in self.mqtt:
                raise ValueError("mqtt.username is required when mqtt.password is supplied.")
        return self

    @classmethod
    def load(cls, path: Path, *, check_paths: bool = True, deployment=CONTAINER):
        path = Path(path).expanduser().resolve()
        try:
            values = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            raise ValueError("The configuration file must be readable UTF-8 JSON.") from None
        if not isinstance(values, dict):
            raise ValueError("The configuration file must contain a JSON object.")
        # Early 2.0 profiles forced schedules off and restricted Web outputs.
        # Those settings are retired. Accept old files without retaining a
        # hidden runtime override; unrelated unknown fields remain errors.
        values.pop("dev_mode", None)
        values.pop("dev_player_ids", None)
        known = {item.name: item for item in fields(cls)}
        unknown = sorted(set(values) - set(known))
        if unknown:
            raise ValueError("Unknown configuration fields: " + ", ".join(unknown) + ".")
        if values.get("auth_mode") == "local":
            values.setdefault("ha_url", "")
            values.setdefault("player_id", "")
        missing = [name for name, item in known.items()
                   if item.default is MISSING and item.default_factory is MISSING and name not in values]
        if missing:
            raise ValueError("Missing required configuration fields: " + ", ".join(missing) + ".")
        if not deployment.container:
            values.setdefault("host", "127.0.0.1")
        values.setdefault("audio_root", deployment.audio_root)
        values.setdefault("data_dir", deployment.data_dir)
        config = cls(**values)
        config._deployment = deployment
        config.validate(base_dir=path.parent, check_paths=check_paths)
        if not deployment.container and config.audio_root in path.parents:
            raise ValueError("Keep configuration outside the audio folder.")
        return config
