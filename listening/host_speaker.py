"""Host installation binding. Only the native player's public identity is shared."""
import json
import os
import tempfile
import time
import uuid
from pathlib import Path


def read_binding(path: Path):
    try:
        binding = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(binding, dict) or not all(
        isinstance(binding.get(key), str) and 0 < len(binding[key]) <= 128
        and binding[key].isprintable() for key in ("client_id", "name")
    ):
        return None
    return binding


def queue_owner(rows, client_id):
    """Resolve the native protocol to exactly one catalog-visible playback target."""
    parents = [p for p in rows if any(
        isinstance(r, dict) and r.get("protocol_domain") == "sendspin"
        and r.get("output_protocol_id") == client_id and not r.get("derived_from")
        for r in p.get("output_protocols") or []
    )]
    candidates = parents or [p for p in rows if p.get("player_id") == client_id
                             and str(p.get("provider")).split("--", 1)[0] == "sendspin"]
    return candidates[0].get("player_id") if len(candidates) == 1 else None


def has_host_output(binding_file, client_id, timeout=5):
    """Only accept the host's answer to this refresh, never a pre-unplug result."""
    data = binding_file.parent
    nonce = uuid.uuid4().hex
    try:
        with tempfile.NamedTemporaryFile("w", dir=data, delete=False) as f:
            json.dump({"request": nonce, "client_id": client_id}, f)
        os.replace(f.name, data / "host-output-request.json")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                result = json.loads((data / "host-output-result.json").read_text())
                if isinstance(result, dict) and result.get("request") == nonce:
                    return result.get("available") is True
            except (OSError, ValueError):
                pass
            time.sleep(.06)
    except OSError:
        pass
    return False
