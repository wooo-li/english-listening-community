"""Mac preview bootstrap, shared by Finder and the login job."""
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    import listening
    from native_build import VERSION
    listening.__version__ = VERSION
    if sys.argv[1:2] == ["--inspect-migration"]:
        import json
        from native_migration import inspect_copy, inspect_volumes
        try:
            if sys.argv[2] == "copy":
                result = inspect_copy(Path(sys.argv[3]))
            else:
                from native_volumes import ParkedVolumes
                result = inspect_volumes(ParkedVolumes(sys.argv[2], sys.argv[3]))
        except Exception as error:
            print(json.dumps(dict(ready=False, error=type(error).__name__)))
            sys.exit(1)
        print(json.dumps(result))
        sys.exit(0)
    if sys.argv[1:2] == ["--inspect"]:
        import json
        from native_host import status
        print(json.dumps(status(Path(sys.argv[2]))))
        sys.exit(0)
    if sys.platform == "darwin":
        from native_mac import ROOT, serve, wizard
    else:
        from native_service import serve, run
    from native_update import NativeUpdates, supervise, worker, identity
    os.umask(0o077)
    if sys.argv[1:2] == ["--check-reinstall"]:
        from native_update import reinstall
        reinstall(Path(sys.argv[2]).resolve(), *sys.argv[3:])
    elif sys.argv[1:2] in (["--service"], ["--installed-service"]) and sys.platform != "darwin":
        root = Path(sys.argv[2])
        try:
            if sys.argv[1] == "--installed-service":
                from native_service import check_protected
                check_protected(Path(sys.executable))
            run(root, installed=sys.argv[1] == "--installed-service")
        except BaseException as error:
            import traceback
            frames = traceback.extract_tb(error.__traceback__)
            # Diagnostics intentionally omit paths, command arguments and exception text.
            with (root / "startup-failure.log").open("a", encoding="utf-8") as out:
                print(type(error).__name__, [(Path(f.filename).name, f.lineno) for f in frames[-10:]], file=out)
            raise
    elif sys.argv[1:] == ["--open-url"] and sys.platform != "darwin":
        from native_service import public_endpoint, reopen
        print(reopen(public_endpoint()))
    elif sys.argv[1:2] == ["--serve"] and sys.platform == "darwin":
        supervise(Path(sys.argv[2]).resolve(), serve)
    elif sys.argv[1:2] == ["--run"]:
        root = Path(sys.argv[2]).resolve()
        serve(root, NativeUpdates(root, enabled=True))
    elif sys.argv[1:2] == ["--stage"]:
        worker(Path(sys.argv[2]).resolve(), sys.argv[3], sys.argv[4], sys.argv[5], *sys.argv[6:])
    elif sys.argv[1:] == ["--identity"]:
        print(identity())
    elif sys.argv[1:] == ["--version"]:
        print(listening.__version__)
    elif len(sys.argv) == 1 and sys.platform == "darwin":
        wizard(ROOT)
    else:
        raise SystemExit("Unknown native mode")
