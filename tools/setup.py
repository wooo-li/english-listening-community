#!/usr/bin/env python3
"""Validate deployment settings and generate local HA artifacts.

This tool never connects to a service, changes DNS, writes a database or plays
audio. Configuration credentials are validated but are never printed or copied
into generated files. Run from any checkout directory.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from listening.config import Config
from listening.mqtt_bridge import identity_settings


def load_config(path: Path, host_audio_dir: Path | None = None) -> Config:
    # The runtime JSON describes container paths. Do not require /media/english
    # to exist on the operator's Mac/Linux workstation just to generate HA files.
    config = Config.load(path, check_paths=False)
    if host_audio_dir is not None and not host_audio_dir.expanduser().is_dir():
        raise ValueError("The host audio directory does not exist or is not a directory.")
    return config


def write_artifacts(files: dict[Path, bytes], *, force: bool = False) -> list[str]:
    """Check every conflict before writing; repeating identical output is a no-op."""
    for path, body in files.items():
        if path.exists() and not path.is_file():
            raise ValueError("An output path is not a regular file.")
        if path.exists() and path.read_bytes() != body and not force:
            raise ValueError("An output differs from an existing file. Review it or use --force.")
        if path.is_symlink():
            raise ValueError("Refusing to overwrite an output symlink.")
    changed = []
    for path, body in files.items():
        if path.exists() and path.is_file() and path.read_bytes() == body:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        changed.append(str(path))
    return changed


def _replace_urls(value, public_url):
    if isinstance(value, dict):
        return {key: _replace_urls(item, public_url) for key, item in value.items()}
    if isinstance(value, list):
        return [_replace_urls(item, public_url) for item in value]
    return value.replace("__IMPORT_URL__", public_url) if isinstance(value, str) else value


def ha_artifacts(config: Config, output: Path) -> dict[Path, bytes]:
    dashboard = json.loads((ROOT / "home-assistant/listening-dashboard.yaml").read_text())
    dashboard = _replace_urls(copy.deepcopy(dashboard), config.public_url)
    identity = identity_settings(config.mqtt)
    for view in dashboard["views"]:
        for section in view.get("sections", []):
            for card in section.get("cards", []):
                if card.get("type") == "custom:english-listening-plan-card":
                    card["state_entity"] = f"sensor.{identity['entity_prefix']}{card['plan_id']}_state"
                    card["topic_prefix"] = identity["prefix"]
    card = (ROOT / "home-assistant/www/english-listening-plan-card.js").read_bytes()
    resource = [{"url": "/local/english-listening-plan-card.js?v=" + hashlib.sha256(card).hexdigest()[:12],
                 "type": "module"}]
    encode = lambda value: (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    return {output / "listening-dashboard.yaml": encode(dashboard),
            output / "listening-resources.yaml": encode(resource),
            output / "www/english-listening-plan-card.js": card}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    for name, help_text in (("check", "Validate settings without connecting to any service"),
                            ("ha", "Generate HA dashboard, resources and card files locally")):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--config", type=Path, required=True)
        sub.add_argument("--host-audio-dir", type=Path,
                         help="Also check the host directory mounted as audio_root; does not override runtime settings")
        if name == "ha":
            sub.add_argument("--output", type=Path, default=Path("generated/ha"))
            sub.add_argument("--force", action="store_true", help="Replace differing generated files after review")
    return root


def main(argv=None) -> int:
    options = parser().parse_args(argv)
    try:
        config = load_config(options.config, options.host_audio_dir)
        if options.command == "check":
            result = {"valid": True, "paths_checked": options.host_audio_dir is not None,
                      "mqtt_prefix": identity_settings(config.mqtt)["prefix"],
                      "note": "Runtime paths describe the container; no network or playback operation was performed."}
        else:
            changed = write_artifacts(ha_artifacts(config, options.output), force=options.force)
            result = {"generated": str(options.output), "files_changed": changed,
                      "note": "Copy the card to HA www and import the dashboard/resources explicitly; existing HA configuration was not changed."}
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, TypeError) as error:
        # Config validation messages are deliberately field-oriented, never raw
        # JSON or a trace containing application credentials.
        print("Setup failed: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
