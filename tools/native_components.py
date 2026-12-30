"""Build-time component pins. Never search the build host's PATH for FFmpeg."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from cuckoocue import update_protocol as protocol
from cuckoocue.audio_engine import bundled
from tools import native_audio
from cuckoocue.runtime_components import EXECUTABLE, linked, verify


def prepare_inputs(version, target):
    """Stage only a reviewed, platform-specific, external build input."""
    manifest = ROOT / "tools" / "audio-runtime.json"
    pins = json.loads(manifest.read_bytes())
    if not isinstance(pins, dict) or not set(pins) <= protocol.NATIVE:
        raise ValueError("Unknown audio runtime target")
    name = protocol.audio_name(target)
    source = ROOT / "components" / name
    if source.exists() or linked(source) or linked(source.parent):
        raise ValueError("Use a fresh component staging area")
    if target not in pins:
        return
    spec = pins[target]
    protocol.components(version, target, {name: spec})
    directory = os.environ.get("CC_COMPONENT_INPUTS")
    if not directory or not Path(directory).is_absolute():
        raise ValueError("Provide the approved component input directory")
    path = Path(directory) / name
    verify(path, spec)
    source.parent.mkdir(mode=0o700, exist_ok=True)
    with path.open("rb") as data, source.open("xb") as out:
        shutil.copyfileobj(data, out)
    verify(source, spec)


def configure(work, output, version):
    target = bundled.platform_id()
    name = protocol.audio_name(target)
    source = ROOT / "components" / name
    specs = {}
    if linked(source):
        raise ValueError("Linked build input")
    if source.exists():
        if native_audio.required(version):
            raise ValueError("Do not mix separate and embedded audio tools")
        with source.open("rb") as stream:
            spec = dict(size=source.stat().st_size, sha256=hashlib.file_digest(stream, "sha256").hexdigest())
        specs = protocol.components(version, target, {name: spec})
        dest = output / EXECUTABLE
        shutil.copyfile(source, dest)
        dest.chmod(0o755)
        verify(dest, spec)
    audio = native_audio.prepare(work, target, version)
    (work / "native_build.py").write_text(
        f"VERSION = {version!r}\nCOMPONENTS = {specs!r}\nAUDIO = {audio!r}\n")
    return ["--add-data", f"{work / bundled.ARCHIVE}:."] if audio else []


def check_binary(binary, version):
    if not native_audio.required(version):
        return
    if binary.stat().st_size > protocol.MAX_BINARY:
        raise ValueError("Native server exceeds the legacy 95 MiB update limit")
    info = json.loads(subprocess.check_output([str(binary.resolve()), "--check-audio"],
                                             env={**os.environ, "PATH": ""}, timeout=60))
    if not info["decoded"] or info["version"] != bundled.VERSION or info["target"] != bundled.platform_id():
        raise ValueError("Audio runtime not verified")
