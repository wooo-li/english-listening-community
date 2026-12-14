"""Deployment defaults supplied by the launcher, never by a household request."""

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Deployment:
    data_dir: Path
    audio_root: Path
    container: bool = False

    @property
    def config_file(self):
        return self.data_dir / "config.json"

    def callback(self, public_url, ma_url, service_port, family_address):
        public = urlsplit(public_url)
        if public.hostname in {"127.0.0.1", "localhost", "::1"} and public.port:
            ma_host = urlsplit(ma_url).hostname
            if self.container and ma_host == "managed-ma":
                return f"http://listening-service:{service_port}"
            if self.container and ma_host == "host.docker.internal":
                return f"http://host.docker.internal:{public.port}"
            if family_address and (self.container or ma_host not in {"127.0.0.1", "localhost", "::1"}):
                return f"http://{family_address}:{public.port}"
        return public_url


CONTAINER = Deployment(Path("/data"), Path("/media/english"), container=True)
