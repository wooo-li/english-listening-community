"""Run with python -m listening --config /data/config.json."""

import argparse
import asyncio
import os
import signal
import sys
import time
import uuid
from pathlib import Path

from aiohttp import web

from cuckoocue.platform import CONTAINER

from . import __version__
from .app import check_system_audio, create_app
from .config import Config
from .eventlog import configure_logging, log_context, log_event


def main(*, family_probe=None, native_updates=None):
    parser = argparse.ArgumentParser(description="English listening service")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--deployment", choices=("container", "native"), default="container")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reset-password", action="store_true", help="Print a one-use password reset code valid for 15 minutes")
    mode.add_argument("--check-audio", action="store_true", help="Verify system audio tools offline and exit")
    mode.add_argument("--check", action="store_true", help="Validate deployment settings and exit")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args()
    try:
        if args.check_audio:
            check_system_audio()
            print("Audio check passed.")
            return
        if args.deployment == "native":
            from cuckoocue.native import deployment_for
            if not args.config:
                parser.error("Native deployment requires --config.")
            config = Config.load(args.config, deployment=deployment_for(args.config))
            config.family_probe = family_probe
            config.native_updates = native_updates
        else:
            config = Config.load(args.config or CONTAINER.config_file)
            # Native launchers already validated their own embedded bundle.
            if config.auth_mode == "local" and not (args.check or args.reset_password):
                check_system_audio()
    except ValueError as error:
        parser.error(str(error))
    if args.reset_password:
        from .password_reset import issue_code
        from .store import Store
        database = config.data_dir / "listening.sqlite3"
        if config.auth_mode != "local" or not database.is_file():
            parser.error("A configured standalone installation is required.")
        store = Store(database)
        try:
            print("Password reset code (valid for 15 minutes):", issue_code(store))
        except ValueError as error:
            parser.error(str(error))
        finally:
            store.close()
        return
    if args.check:
        print("Deployment settings are valid.")
        return
    if args.deployment == "native":
        from cuckoocue.native import server_socket
        from contextlib import ExitStack
        with ExitStack() as resources:
            try:
                listener = resources.enter_context(server_socket(config))
            except BlockingIOError:
                parser.error("native.server_busy: another server owns this data directory.")
            except OSError:
                parser.error("native.start_failed: check directory permissions and listening port.")
            serve(config, parser, listener)
    elif __version__.startswith("5."):
        from cuckoocue.container_home import household
        with household(config.data_dir):
            serve(config, parser)
    else:
        serve(config, parser)


async def service_shutdown(app):
    path = Path(os.environ["CC_SERVICE_STOP"])

    def stop():
        raise web.GracefulExit()

    async def watch():
        while not path.is_file():
            await asyncio.sleep(.25)
        asyncio.get_running_loop().call_soon(stop)

    task = asyncio.create_task(watch())
    yield
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def mac_application(pending):
    app = await pending

    async def install_stop_handler(application):
        # The one-file launcher can forward SIGTERM after the process group
        # has already received it. A second GracefulExit interrupts cleanup.
        stopping = False

        def stop_once():
            nonlocal stopping
            if not stopping:
                stopping = True
                raise web.GracefulExit()

        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop_once)

    # aiohttp installs its signal handlers before startup and removes them
    # after cleanup. Leave SIGINT and the other deployment modes unchanged.
    app.on_startup.insert(0, install_stop_handler)
    return app


async def windows_application(pending):
    app = await pending
    app.cleanup_ctx.append(service_shutdown)
    return app


def serve(config, parser, listener=None):
    try:
        configure_logging(config)
    except (OSError, ValueError):
        parser.error("Private event logging could not be initialized. Check the data directory permissions and log file types.")
    # Restart the entire application from durable state. Never run a second
    # scheduler on the failed engine or depend on a Docker restart policy.
    def scheduler_failed():
        nonlocal restart
        restart = True
        raise web.GracefulExit()

    delay = 1
    previous_run_id = None
    while True:
        run_id = uuid.uuid4().hex
        with log_context(run_id=run_id, previous_run_id=previous_run_id):
            restart = False
            started = time.monotonic()
            # aiohttp closes its socket on shutdown. Keep the original reservation
            # throughout scheduler recovery, and hand off a duplicate per run.
            bind = {"sock": listener.dup()} if listener else {"host": config.host, "port": config.port}
            application = create_app(config, on_scheduler_failure=scheduler_failed)
            if config.native and os.name == "nt" and os.environ.get("CC_SERVICE_STOP"):
                application = windows_application(application)
            elif config.native and sys.platform == "darwin":
                application = mac_application(application)
            web.run_app(application, **bind, handle_signals=os.name != "nt", access_log=None, print=None)
            if not restart:
                return
            if time.monotonic() - started >= 60:
                delay = 1
            log_event("service.restart_requested", level="ERROR", delay_seconds=delay)
        previous_run_id = run_id
        time.sleep(delay)
        delay = min(delay * 2, 30)


if __name__ == "__main__":
    main()
