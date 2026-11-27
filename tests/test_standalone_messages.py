"""Owned standalone messages translate; stored values and diagnostics do not."""
import copy
import tempfile
import unittest
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening.app import errors, present
from listening.auth import CSRF_HEADER
from listening.local_auth import BOOTSTRAP_HEADER, LocalAuth
from listening.messages import describe_message
from listening.store import Store


class StandaloneMessageTests(unittest.TestCase):
    def test_new_standalone_errors_have_stable_descriptors_and_english_fallbacks(self):
        cases = {
            "The username or password is incorrect.": "auth.local.credentials",
            "The setup code could not be verified.": "auth.local.setup_code",
            "This server is already configured. Sign in instead.": "auth.local.already_configured",
            "Initial setup is unavailable. Open the server installer to obtain a setup code.": "auth.local.setup_unavailable",
            "Complete initial setup before signing in.": "auth.local.setup_required",
            "Too many attempts. Please try again shortly.": "auth.local.rate_limit",
            "Send a JSON username and password.": "auth.local.credentials_json",
            "Send a username and password.": "auth.local.credentials_required",
            "Enter valid text for the username and password.": "auth.local.credentials_text",
            "Use a username of 1–64 characters and a password of 8–128 characters.": "auth.local.credentials_length",
            "The request took too long. Please try again.": "auth.local.request_timeout",
            "Select an output device in Plan settings before starting playback.": "player.selection_required_start",
            "Select an output device in Plan settings before changing volume.": "player.selection_required_volume",
            "Scheduled playback is disabled in this development instance.": "dev.scheduling_locked",
            "Development playback is restricted to its dedicated, ungrouped Web receiver.": "dev.output_restricted",
            "Development mode requires a local filesystem music provider.": "config.dev_local_filesystem",
        }
        for text, code in cases.items():
            with self.subTest(text=text):
                descriptor = describe_message(text)
                self.assertEqual(descriptor["code"], code)
                self.assertEqual(descriptor["fallback"], text)
                self.assertEqual(descriptor["params"], {})
                self.assertNotEqual(descriptor["translations"]["zh-Hans"], text)

    def test_plan_and_track_names_that_match_message_words_remain_user_content(self):
        state = {"id": "plan_1", "config": {"name": "Ready", "playlist_uri": "library://playlist/1"},
                 "draft": {"name": "已暂停"}, "progress": {"track_name": "Paused"},
                 "player": {"name": "Skipped today"}, "status": "Ready",
                 "error": "Select an output device in Plan settings before starting playback.",
                 "actions": ["play"], "playback_state": "Ready"}
        before = copy.deepcopy(state)
        result = present(state)
        self.assertEqual(state, before)
        for key in ("config", "draft", "progress", "player", "actions", "playback_state"):
            self.assertEqual(result[key], before[key])
        self.assertEqual(result["error"], before["error"])
        self.assertEqual(result["error_message"]["code"], "player.selection_required_start")
        self.assertIn("计划设置", result["error_message"]["translations"]["zh-Hans"])

    def test_unknown_upstream_and_modified_technical_errors_keep_exact_original(self):
        for text in ("WinError 10061: backend socket refused [internal-7]",
                     "The username or password is incorrect. Provider diagnostic: test-7",
                     "Development receiver says: <script> & an unknown code",
                     "家庭录音 - Session ended"):
            with self.subTest(text=text):
                descriptor = describe_message(text)
                self.assertEqual(descriptor["code"], "untranslated")
                self.assertEqual(descriptor["fallback"], text)
                self.assertEqual(descriptor["translations"], {})

    def test_owned_output_labels_translate_only_through_explicit_descriptors(self):
        cases = {
            "Development Web receiver": ("player.label.dev_web_receiver", "开发用 Web 接收端"),
            "Unnamed device": ("player.label.unnamed", "未命名设备"),
            "Network player": ("player.protocol.network", "网络播放器"),
        }
        for name, (code, chinese) in cases.items():
            with self.subTest(name=name):
                state = {"id": "plan_1", "config": {"name": name},
                         "player": {"name": name}, "status": "Ready", "error": ""}
                result = present(state)
                self.assertEqual(result["player"], {"name": name})
                self.assertEqual(result["config"]["name"], name)
                self.assertNotIn("name_message", result["player"])
                descriptor = describe_message(name)
                self.assertEqual(descriptor["code"], code)
                self.assertEqual(descriptor["fallback"], name)
                self.assertEqual(descriptor["translations"]["zh-Hans"], chinese)


class StandaloneHTTPMessageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "state.sqlite")
        self.code = "private-fixture-setup-code-0123456789"
        self.auth = LocalAuth(self.store, "http://standalone.test:19098", bootstrap_secret=self.code)
        app = web.Application(middlewares=[errors, self.auth.middleware])
        self.auth.setup_routes(app)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.headers = {"Origin": "http://standalone.test:19098", "X-Requested-With": CSRF_HEADER}

    async def asyncTearDown(self):
        await self.client.close()
        self.store.close()
        self.temp.cleanup()

    async def test_actual_auth_failure_is_described_without_changing_protocol_error(self):
        response = await self.client.post("/auth/setup",
            headers={**self.headers, BOOTSTRAP_HEADER: "wrong-setup-code"},
            json={"username": "Ready", "password": "a household passphrase"})
        body = await response.json()
        self.assertEqual(response.status, 403)
        self.assertEqual(body["error"], "The setup code could not be verified.")
        self.assertEqual(body["error_message"]["code"], "auth.local.setup_code")
        self.assertEqual(body["error_message"]["fallback"], body["error"])
        self.assertEqual(body["error_message"]["translations"]["zh-Hans"], "无法验证设置码，请检查后重试。")
        self.assertNotIn(self.code, str(body))
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    async def test_first_run_sign_in_and_csrf_failures_use_the_shared_catalog(self):
        response = await self.client.post("/auth/login", headers=self.headers,
            json={"username": "Ready", "password": "a household passphrase"})
        body = await response.json()
        self.assertEqual(response.status, 503)
        self.assertEqual(body["error"], "Complete initial setup before signing in.")
        self.assertEqual(body["error_message"]["code"], "auth.local.setup_required")
        response = await self.client.post("/auth/logout")
        body = await response.json()
        self.assertEqual(response.status, 403)
        self.assertEqual(body["error_message"]["code"], "auth.csrf")


if __name__ == "__main__":
    unittest.main()
