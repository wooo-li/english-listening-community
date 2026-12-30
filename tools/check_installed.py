"""Exercise an installed wheel without relying on the checkout or editable imports."""
from pathlib import Path
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
import venv

PROBE = """
import importlib
import importlib.metadata
import json
import runpy
from pathlib import Path
import sys
from listening import __version__
from listening.engine import next_start
from listening.store import Store
from listening.upgrade import COMPATIBILITY
from listening.upgrade_policy import upgrade_block_reason
from cuckoocue.listening.schedule import next_start as core_start
assert next_start is core_start and COMPATIBILITY == 1
assert __version__ == importlib.metadata.version("english-listening")
for name in ("listening", "listening.app", "listening.first_run", "listening.upgrade",
             "cuckoocue.audio_engine.timeline", "cuckoocue.audio_engine.mp3",
             "cuckoocue.audio_engine.render", "cuckoocue.listening.audio_session",
             "listening.audio_stream", "listening.virtual_audio", "listening.engine", "cuckoocue.listening.schedule", "cuckoocue.listening.sessions",
             "cuckoocue.listening.upgrade_policy", "cuckoocue.listening.progress", "cuckoocue.platform"):
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()), name
root = Path(importlib.import_module("listening").__file__).parent / "static"
for asset in ("control.html", "locale.js", "standalone.js", "plan-card.js", "cuckoocue.css"):
    assert (root / asset).stat().st_size
for lang in ("en", "zh"):
    for cue in ("start", "end", "complete"):
        assert (root / "announcements" / f"{lang}-{cue}.mp3").stat().st_size
languages = (root / "locale.js").read_text(encoding="utf-8")
assert "zh-Hans" in languages and '"en"' in languages
store = Store(Path.cwd() / "listening.sqlite3")
store.close()
settings = Path("config.json")
settings.write_text(json.dumps({"data_dir": str(Path.cwd())}))
runpy.run_path(sys.argv[1])["pre_upgrade"](settings, check_only=True)
assert not list(Path.cwd().glob("pre-upgrade-*"))
print(__version__)
"""


def check(wheel):
    with TemporaryDirectory() as temp:
        root = Path(temp)
        # Only dependencies are inherited. The origin checks above reject
        # accidental imports of either application package from the checkout.
        venv.EnvBuilder(with_pip=True).create(root / "env")
        binary = root / "env" / ("Scripts" if sys.platform == "win32" else "bin")
        python = binary / "python"
        site = subprocess.check_output([python, "-I", "-c",
                                        "import sysconfig; print(sysconfig.get_path('purelib'))"], cwd=root, text=True)
        (Path(site.strip()) / "runtime.pth").write_text(sysconfig.get_path("purelib") + "\n")
        subprocess.run([python, "-I", "-m", "pip", "install", "--no-index", "--no-deps",
                        "--ignore-installed", wheel.resolve()], check=True, cwd=root)
        preflight = Path(__file__).resolve().with_name("pre_upgrade.py")
        version = subprocess.check_output([python, "-I", "-c", PROBE, preflight], cwd=root)
        for command in ([python, "-I", "-m", "listening"], [binary / "english-listening"]):
            if subprocess.check_output([*command, "--version"], cwd=root) != version:
                raise RuntimeError("Installed entry point version mismatch")
        print("Installed package checks passed:", version.decode().strip())


if __name__ == "__main__":
    check(Path(sys.argv[1]))
