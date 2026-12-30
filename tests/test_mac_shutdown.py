"""Exercise native Mac shutdown in a disposable process with real SIGTERM delivery."""

import asyncio
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch


def exercise():
    from cuckoocue.platform import Deployment
    from listening import __main__ as cli
    from listening.app import create_app
    from listening.ma import MusicAssistant
    from test_scheduler_health import configuration

    async def start(app):
        asyncio.get_running_loop().call_later(.1, os.kill, os.getpid(), signal.SIGTERM)

    async def duplicate(app):
        # A forwarded stop can arrive while aiohttp is closing its listener.
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.sleep(.02)
        print("shutdown hook completed", flush=True)

    async def build(*args, **kwargs):
        app = await create_app(*args, **kwargs)
        app.on_startup.append(start)
        app.on_shutdown.insert(0, duplicate)
        return app

    with tempfile.TemporaryDirectory() as directory:
        config = configuration(Path(directory))
        config._deployment = Deployment(config.data_dir, config.audio_root)
        with (patch.object(cli, "create_app", build),
              patch.object(MusicAssistant, "catalog", AsyncMock(return_value=[]))):
            cli.serve(config, None)


@unittest.skipUnless(sys.platform == "darwin", "Mac native service")
class NativeShutdown(unittest.TestCase):
    def test_forwarded_sigterm_finishes_cleanup_once(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve())],
            cwd=root, env={**os.environ, "PYTHONPATH": str(root)}, timeout=20,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout.count("shutdown hook completed"), 1, result.stdout)
        self.assertEqual(result.stdout.count('"service.stopped"'), 1, result.stdout)
        self.assertNotIn("service.background_task_failed", result.stdout)
        self.assertNotIn("service.restart_requested", result.stdout)


if __name__ == "__main__":
    exercise()
