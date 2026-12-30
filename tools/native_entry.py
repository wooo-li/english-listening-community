"""Native entry point for desktop launchers and system services."""
import os
from pathlib import Path
import sys


def check_admission(channel, args):
    """Cross-install transfers remain an offline preview operation only."""
    if channel == "preview":
        return
    if channel not in ("stable", "candidate") or args[:1] in (["--handoff"], ["--inspect-migration"],
                                           ["--park-desktop"], ["--resume-desktop"]):
        raise ValueError("Migration requires the isolated preview tools")
    if len(args) >= 2 and args[0] in {"--run", "--serve", "--service", "--installed-service"}:
        from native_host import check_fresh_or_owned
        check_fresh_or_owned(Path(args[1]))


def run_service(root, *, installed):
    from native_service import check_protected, run

    try:
        if installed:
            check_protected(Path(sys.executable))
        run(root, installed=installed)
    except BaseException as error:
        # The supervisor forwards the child process exit status via SystemExit.
        if isinstance(error, SystemExit) and (error.code is None or
                                              (isinstance(error.code, int) and error.code == 0)):
            raise
        import traceback
        frames = traceback.extract_tb(error.__traceback__)
        # Diagnostics intentionally omit paths, command arguments and exception text.
        with (root / "startup-failure.log").open("a", encoding="utf-8") as out:
            print(type(error).__name__, [(Path(f.filename).name, f.lineno) for f in frames[-10:]], file=out)
        raise


if __name__ == "__main__":
    import listening
    from native_build import AUDIO, VERSION
    listening.__version__ = VERSION
    import native_feed
    channel = getattr(native_feed, "CHANNEL", "preview" if ".dev" in VERSION else "stable")
    check_admission(channel, sys.argv[1:])
    if AUDIO and sys.argv[1:2] in (["--check-audio"], ["--runtime-info"],
                                   ["--export-audio-source"]):
        from cuckoocue.audio_engine import bundled
        extraction = Path(sys._MEIPASS)
        audio = bundled.activate(extraction, AUDIO)
        if sys.argv[1:] == ["--check-audio"]:
            import json
            print(json.dumps(audio))
            sys.exit(0)
        if sys.argv[1:2] == ["--export-audio-source"] and len(sys.argv) == 3:
            bundled.export_source(extraction, Path(sys.argv[2]))
            sys.exit(0)
    if sys.argv[1:2] in (["--park-desktop"], ["--resume-desktop"]):
        from native_volumes import ParkedVolumes
        if sys.platform not in {"win32", "linux"} or len(sys.argv) != 3:
            raise SystemExit("Expected local desktop container ID")
        os.umask(0o077)
        ParkedVolumes("windows" if sys.platform == "win32" else "linux", sys.argv[2]).park(
            resume=sys.argv[1] == "--resume-desktop")
        sys.exit(0)
    if sys.argv[1:2] == ["--handoff"]:
        import json
        import native_migration as move
        from native_volumes import ParkedVolumes, rehearse
        if len(sys.argv) != 6:
            raise SystemExit("Expected action, platform, source and destination")
        action, platform, source, destination = sys.argv[2:]
        if action not in {"prepare", "trial", "activate", "rollback"}:
            raise SystemExit("Unknown transfer action")
        dest = Path(destination)
        os.umask(0o077)
        if platform == "mac" and sys.platform == "darwin":
            old = Path(source)
            if action == "prepare":
                result = move.migrate(old, dest)
            elif action == "rollback":
                result = move.rollback(old, dest)
            else:
                result = move.trial(old, dest, authorize=action == "activate")
        elif (platform, sys.platform) in {("windows", "win32"), ("linux", "linux")}:
            result = rehearse(ParkedVolumes(platform, source), dest, rollback=action == "rollback",
                              trial=action == "trial", authorize=action == "activate")
        else:
            raise SystemExit("Local desktop transfers only")
        print(json.dumps(result or {"completed": action}))
        sys.exit(0)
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
        from native_service import serve
    from native_update import NativeUpdates, supervise, worker, identity
    os.umask(0o077)
    if sys.argv[1:2] == ["--check-reinstall"]:
        from native_update import reinstall
        reinstall(Path(sys.argv[2]).resolve(), *sys.argv[3:])
    elif sys.argv[1:2] in (["--service"], ["--installed-service"]) and sys.platform != "darwin":
        run_service(Path(sys.argv[2]), installed=sys.argv[1] == "--installed-service")
    elif sys.argv[1:] == ["--open-url"] and sys.platform != "darwin":
        from native_service import public_endpoint, reopen
        print(reopen(public_endpoint()))
    elif sys.argv[1:2] == ["--serve"] and sys.platform == "darwin":
        supervise(Path(sys.argv[2]).resolve(), serve)
    elif sys.argv[1:2] == ["--run"]:
        root = Path(sys.argv[2]).resolve()
        if native_feed.PAIRED:
            from native_paired import activate
            activate(root)
        serve(root, NativeUpdates(root, enabled=True))
    elif sys.argv[1:2] == ["--stage"]:
        from native_update import IdentityProbeTimeout
        try:
            worker(Path(sys.argv[2]).resolve(), sys.argv[3], sys.argv[4], sys.argv[5], *sys.argv[6:])
        except IdentityProbeTimeout:
            sys.exit(IdentityProbeTimeout.exit_code)
    elif sys.argv[1:] == ["--runtime-info"]:
        import json
        from native_build import COMPONENTS
        print(json.dumps(dict(identity=identity(), components=COMPONENTS)))
    elif sys.argv[1:] == ["--identity"]:
        print(identity())
    elif sys.argv[1:] == ["--version"]:
        print(listening.__version__)
    elif len(sys.argv) == 1 and sys.platform == "darwin":
        wizard(ROOT)
    else:
        raise SystemExit("Unknown native mode")
