"""Mac preview bootstrap, shared by Finder and the login job."""
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    import listening
    listening.__version__ = "5.0.0.dev1"
    from native_mac import ROOT, serve, wizard
    from native_update import NativeUpdates, supervise, worker, identity
    os.umask(0o077)
    if sys.argv[1:2] == ["--serve"]:
        supervise(Path(sys.argv[2]).resolve(), serve)
    elif sys.argv[1:2] == ["--run"]:
        root = Path(sys.argv[2]).resolve()
        serve(root, NativeUpdates(root, enabled=True))
    elif sys.argv[1:2] == ["--stage"]:
        worker(Path(sys.argv[2]).resolve(), sys.argv[3], sys.argv[4], sys.argv[5])
    elif sys.argv[1:] == ["--identity"]:
        print(identity())
    elif sys.argv[1:] == ["--version"]:
        print(listening.__version__)
    else:
        wizard(ROOT)
