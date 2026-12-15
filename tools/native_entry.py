"""Mac preview bootstrap, shared by Finder and the login job."""
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    import listening
    from native_build import VERSION
    listening.__version__ = VERSION
    if sys.argv[1:2] == ["--inspect"]:
        import json
        from native_host import status
        print(json.dumps(status(Path(sys.argv[2]))))
        sys.exit(0)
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
    elif len(sys.argv) == 1:
        wizard(ROOT)
    else:
        raise SystemExit("Unknown native mode")
