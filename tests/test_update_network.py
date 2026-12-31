"""Isolated upgrade networking. No public network, system proxy changes or Docker."""
import asyncio
from contextlib import closing
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from zipfile import ZipFile

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

from cuckoocue import update_network as net
from listening import releases, upgrade
from listening.store import Store
from tools import compose_update_worker as worker


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(net.request, "getproxies", return_value={}))
        self.enterContext(patch.object(net.request, "proxy_bypass", return_value=False))
        self.sleep = self.enterContext(patch.object(net.time, "sleep"))
        self.events = []
        self.addCleanup(net.observer.reset, net.observer.set(self.events.append))

    def test_standalone_worker_imports_without_site_packages_or_pythonpath(self):
        script = Path(worker.__file__).resolve()
        with tempfile.TemporaryDirectory() as temp:
            result = subprocess.check_output([sys.executable, "-I", "-S", script, "--help"],
                                             cwd=temp, text=True)
        self.assertIn("installation", result)

    def test_system_proxy_tunnels_to_origin_and_obeys_bypass(self):
        net.request.getproxies.return_value = {"https": "http://name:p%40ss@proxy.invalid:7890"}
        with patch.object(http.client, "HTTPSConnection") as client:
            net.connection("example.invalid")
            client.assert_called_once_with("proxy.invalid", 7890, timeout=15)
            tunnel = client.return_value.set_tunnel.call_args
            self.assertEqual(tunnel.args, ("example.invalid", 443))
            self.assertEqual(tunnel.kwargs["headers"], {"Proxy-Authorization": "Basic bmFtZTpwQHNz"})
            net.request.proxy_bypass.return_value = True
            net.connection("example.invalid")
            client.assert_called_with("example.invalid", timeout=15)

    def test_invalid_proxy_never_falls_back_or_discloses_credentials(self):
        os.environ["CC_UPDATE_PROXY"] = "socks5://private:secret@host"
        with patch.object(http.client, "HTTPSConnection") as client, self.assertRaises(net.UpdateError) as err:
            net.download("example.invalid", "/latest.json", io.BytesIO(), 32)
        self.assertEqual(err.exception.detail, dict(reason="proxy", attempts=1, stage="notice"))
        self.assertNotIn("secret", str(err.exception))
        client.assert_not_called()

    def test_terminal_non_network_error_drops_prior_retry_diagnostic(self):
        with self.assertRaises(ValueError):
            net.retry("notice", Mock(side_effect=[TimeoutError(), ValueError("malformed notice")]))
        self.assertIsNone(self.events[-1])

    def test_partial_transfer_restarts_from_zero(self):
        partial, ok = io.BytesIO(b"bad"), io.BytesIO(b"data")
        partial.status = ok.status = 200
        with patch.object(net, "connection") as conn:
            conn.return_value.getresponse.side_effect = [partial, ok]
            out = io.BytesIO()
            self.assertEqual(net.download("example.invalid", "/a.bin", out, 4), 4)
            self.assertEqual(out.getvalue(), b"data")
            self.assertEqual(self.events, [dict(stage="program", reason="interrupted", attempts=1), None])

    def test_only_transient_transport_failures_retry(self):
        for error, attempts, reason in (
                (URLError(TimeoutError()), 3, "timeout"), (socket.gaierror(), 3, "dns"),
                (ConnectionResetError(), 3, "network"), (ssl.SSLCertVerificationError(), 1, "certificate"),
                (HTTPError("", 407, "", {}, None), 1, "proxy"),
                (HTTPError("", 403, "", {}, None), 1, "http"),
                (HTTPError("", 503, "", {}, None), 3, "http")):
            op = Mock(side_effect=error)
            with self.assertRaises(net.UpdateError) as issue:
                net.retry("notice", op)
            self.assertEqual(op.call_count, attempts)
            self.assertEqual(issue.exception.detail, dict(stage="notice", attempts=attempts, reason=reason))
        for error in (ValueError("invalid signature"), OSError("disk full"), PermissionError()):
            op = Mock(side_effect=error)
            with self.assertRaises(type(error)):
                net.retry("program", op)
            op.assert_called_once()

    def test_zip_timeout_retries_only_zip_and_still_checks_digest(self):
        name = "CuckooCue-Server-Compose-5.1.0"
        ref = worker.IMAGE + ":5.1.0@sha256:" + "e"*64
        buf = io.BytesIO()
        with ZipFile(buf, "w") as archive:
            archive.writestr(name+"/release-image.txt", ref)
        data = buf.getvalue()
        asset = dict(name=name+".zip", size=len(data), digest="sha256:"+hashlib.sha256(data).hexdigest(),
                     state="uploaded", browser_download_url=f"https://github.com/{worker.REPO}/releases/download/v5.1.0/{name}.zip")
        def listing():
            return io.BytesIO(json.dumps([dict(tag_name="v5.1.0", assets=[asset], draft=False, prerelease=False)]).encode())
        with patch.object(worker, "urlopen", side_effect=[listing(), URLError(TimeoutError()), io.BytesIO(data)]) as fetch:
            self.assertEqual(worker.published_target("5.1.0", "5"), ref)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(self.events, [dict(stage="kit", reason="timeout", attempts=1), None])
        asset["digest"] = "sha256:"+"0"*64
        with patch.object(worker, "urlopen", side_effect=[listing(), io.BytesIO(data)]) as fetch:
            with self.assertRaisesRegex(ValueError, "Unexpected installation kit"):
                worker.published_target("5.1.0", "5")
            self.assertEqual(fetch.call_count, 2)

    def test_nas_failure_stops_before_pull_and_does_not_contaminate_a_new_job(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        db = self.enterContext(closing(Store(root/"db")))
        pin = "EL_IMAGE="+worker.IMAGE+":5.0.1"
        (root/".env").write_text(pin)
        (root/"compose.yaml").touch()
        host = worker.Worker(root)
        job = dict(id="old", version="5.1.0", phase="queued")
        db.set(upgrade.JOB, job)

        def exchange(fields=None, *, idle_wait=False):
            return (upgrade.poll if idle_wait else upgrade.exchange)(db, fields or {})

        host.exchange = exchange
        host.compose = Mock(side_effect=["container", pin.split("=")[1], "5.0.1"])
        host.pull = Mock()
        with patch.object(worker, "urlopen", side_effect=URLError(TimeoutError())) as fetch:
            host.tick()
            self.assertEqual(fetch.call_count, 3)
        self.assertEqual(upgrade.snapshot(db)["job"], dict(job, phase="failed",
                         network=dict(stage="release", reason="timeout", attempts=3)))
        host.pull.assert_not_called()
        self.assertFalse(host.journal.exists())
        self.assertEqual((root/".env").read_text(), pin)
        db.set(upgrade.JOB, dict(job, id="new"))
        self.assertNotIn("network", upgrade.snapshot(db)["job"])
        with self.assertRaises(ValueError):
            upgrade.exchange(db, dict(id="old", version=job["version"], network=self.events))
        with self.assertRaises(ValueError):
            upgrade.exchange(db, dict(id="new", version=job["version"], network=dict(
                stage="kit", reason="secret", attempts=1)))

    def test_only_transient_docker_pull_errors_repeat(self):
        host = object.__new__(worker.Worker)
        error = subprocess.CalledProcessError(1, "docker", stderr="i/o timeout")
        with patch.object(worker, "command", side_effect=[error, "ok"]) as cmd:
            host.pull("pinned")
            self.assertEqual(cmd.call_count, 2)
            self.assertEqual(self.events[0]["stage"], "image")
        error.stderr = "no space left on device"
        with patch.object(worker, "command", side_effect=error) as cmd, self.assertRaises(subprocess.CalledProcessError):
            host.pull("pinned")
        cmd.assert_called_once()


class LookupTests(unittest.IsolatedAsyncioTestCase):
    async def test_release_check_uses_proxy_only_for_updates(self):
        requests = []
        async def proxy(req):
            requests.append(req.raw_path)
            return web.Response(status=503) if len(requests)<3 else web.json_response([])
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", proxy)
        async with TestServer(app) as server, aiohttp.ClientSession(trust_env=False) as session:
            with patch.object(net, "proxy_for", return_value=str(server.make_url("/"))), \
                    patch.object(releases, "LATEST_RELEASE", "http://test.invalid/releases"), \
                    patch.object(asyncio, "sleep"):
                self.assertEqual(await releases.lookup(session), ([], False))
            self.assertEqual(requests, ["http://test.invalid/releases"]*3)
            self.assertFalse(session.trust_env)
