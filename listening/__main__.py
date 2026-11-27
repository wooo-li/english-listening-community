"""Run with python -m listening --config /data/config.json."""

import argparse
from pathlib import Path

from aiohttp import web

from . import __version__
from .app import create_app
from .config import Config
from .eventlog import configure_logging


def main():
    parser = argparse.ArgumentParser(description="English listening service")
    parser.add_argument("--config", type=Path, default=Path("/data/config.json"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reset-password", action="store_true", help="Print a one-use password reset code valid for 15 minutes")
    mode.add_argument("--check", action="store_true", help="Validate deployment settings and exit")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args()
    try:
        config = Config.load(args.config)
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
    try:
        configure_logging(config)
    except (OSError, ValueError):
        parser.error("Private event logging could not be initialized. Check the data directory permissions and log file types.")
    web.run_app(create_app(config), host=config.host, port=config.port, access_log=None, print=None)


if __name__ == "__main__":
    main()
