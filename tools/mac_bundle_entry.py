"""Entry point shared by the Finder installer and its persistent discovery helper."""
import logging.handlers
from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    if sys.argv[1:2] == ["--discover"]:
        del sys.argv[1]
        runpy.run_path(str(Path(sys.executable).with_name("host.py")), run_name="__main__")
    else:
        from mac_installer import main
        main()
