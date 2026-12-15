"""Mac preview bootstrap, shared by Finder and the login job."""
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    import listening
    listening.__version__ = "5.0.0.dev1"
    from native_mac import ROOT, serve, wizard
    os.umask(0o077)
    if sys.argv[1:2] == ["--serve"]:
        serve(Path(sys.argv[2]).resolve())
    elif sys.argv[1:] == ["--version"]:
        print(listening.__version__)
    else:
        wizard(ROOT)
