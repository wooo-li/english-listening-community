import copy
import json
import unittest
from collections import OrderedDict
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening.app import errors
from listening.imports import public_job
from listening.messages import _ENTRIES, describe_message, normalize_language
from listening.mqtt_bridge import MQTTBridge


class MessageTests(unittest.TestCase):
    def test_catalog_has_unique_stable_codes_and_complete_chinese_copy(self):
        codes = [row[0] for row in _ENTRIES]
        english = [row[1] for row in _ENTRIES]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(len(english), len(set(english)))
        self.assertTrue(all(row[2] and row[2] != row[1] for row in _ENTRIES))

    def test_owned_messages_retain_english_fallback_and_protocol_identity(self):
        descriptor = describe_message("Playback paused; progress kept.")
        self.assertEqual(descriptor["code"], "message.paused")
        self.assertEqual(descriptor["params"], {})
        self.assertEqual(descriptor["fallback"], "Playback paused; progress kept.")
        self.assertEqual(descriptor["translations"]["zh-Hans"], "播放已暂停，进度已保留。")

    def test_unknown_diagnostics_and_resource_names_are_not_guessed(self):
        for text in ("Story A", "Zeppelin", "Upstream error: <script> & internal-code-7"):
            descriptor = describe_message(text)
            self.assertEqual(descriptor["code"], "untranslated")
            self.assertEqual(descriptor["fallback"], text)
            self.assertEqual(descriptor["translations"], {})

    def test_dynamic_messages_preserve_params_and_interpolate_chinese(self):
        bounds = describe_message("Enter a whole number from 1 to 20.")
        self.assertEqual(bounds["params"], {"min": 1, "max": 20})
        self.assertEqual(bounds["translations"]["zh-Hans"], "请输入 1 至 20 的整数。")
        day = describe_message("Enter a valid start time for Tue (HH:MM).")
        self.assertEqual(day["params"], {"day": "tue"})
        self.assertIn("周二", day["translations"]["zh-Hans"])
        http = describe_message("Music Assistant rejected players/all (HTTP 503).")
        self.assertEqual(http["params"], {"command": "players/all", "status": 503})
        self.assertIn("players/all", http["translations"]["zh-Hans"])

    def test_job_descriptors_do_not_mutate_stored_import_or_user_content(self):
        job = {"id": "fixture", "title": "Story A", "status": "invalid", "tracks": [],
               "message": "No readable audio files were found.", "errors": [
                   {"filename": "Story A.mp3", "error": "This file cannot be read as audio."}],
               "files": {"private": "/local/private/path"}}
        baseline = copy.deepcopy(job)
        result = public_job(job)
        self.assertEqual(job, baseline)
        self.assertEqual(result["title"], "Story A")
        self.assertNotIn("files", result)
        self.assertEqual(result["message_i18n"]["code"], "import.no_audio")
        self.assertEqual(result["errors"][0]["filename"], "Story A.mp3")
        self.assertEqual(result["errors"][0]["error_message"]["code"], "import.audio_unreadable")

    def test_mqtt_metadata_is_additive_and_clients_share_identical_raw_state(self):
        bridge = MQTTBridge(SimpleNamespace(player_id="speaker-fixture", states=lambda: []), {}, "http://example.test/")
        bridge._messages["plan_1"] = "Playback paused; progress kept."
        result = {"request_id": "fixture", "ok": False,
                  "error": "This plan changed on another device. Reload the plan before saving."}
        bridge._last_results["plan_1"] = copy.deepcopy(result)
        bridge._request_history["plan_1"] = OrderedDict([("fixture", ("digest", copy.deepcopy(result)))])
        state = {"id": "plan_1", "config": {"name": "Story A", "player_id": "speaker-fixture"},
                 "draft": {}, "status": "Paused", "error": "", "playback_state": "Paused",
                 "actions": ["play", "skip_today"], "progress": {"track_name": "Story A"}}
        baseline = copy.deepcopy(state)
        payload = bridge.state_payload(state)
        self.assertEqual(state, baseline)
        self.assertEqual(payload["playback_state"], "Paused")
        self.assertEqual(payload["actions"], ["play", "skip_today"])
        self.assertEqual(payload["current_label"], "Story A")
        self.assertEqual(payload["message_label"], "Playback paused; progress kept.")
        self.assertEqual(payload["status_message"]["code"], "status.paused")
        self.assertEqual(payload["message"]["code"], "message.paused")
        self.assertEqual(payload["error_message"]["code"], "empty")
        self.assertEqual(payload["last_result"]["error"], result["error"])
        self.assertEqual(payload["last_result"]["error_message"]["code"], "plan.conflict")
        self.assertEqual(payload["recent_results"][0]["error_message"]["code"], "plan.conflict")
        self.assertEqual(bridge._last_results["plan_1"], result)
        self.assertEqual(bridge.state_payload(state), payload)

    def test_language_query_only_accepts_supported_locales(self):
        self.assertEqual(normalize_language("zh-Hans"), "zh-Hans")
        for value in (None, "en", "fr", "//elsewhere.test", "zh-Hans&next=/admin"):
            self.assertEqual(normalize_language(value), "en")


class HTTPMessageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = web.Application(middlewares=[errors])

        async def validation(request):
            raise ValueError("Confirm whether to reset learning progress.")

        async def forbidden(request):
            raise web.HTTPForbidden(text="The request could not be verified. Reload the page and try again.")

        async def auth(request):
            response = web.HTTPServiceUnavailable(
                text=json.dumps({"error": "Home Assistant is temporarily unavailable. Please try again."}),
                content_type="application/json", headers={"Retry-After": "5"})
            response.del_cookie("fixture_session")
            raise response

        app.router.add_get("/api/validation", validation)
        app.router.add_get("/api/forbidden", forbidden)
        app.router.add_get("/api/auth", auth)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def test_validation_error_adds_descriptor_without_changing_old_error(self):
        response = await self.client.get("/api/validation")
        body = await response.json()
        self.assertEqual(response.status, 400)
        self.assertEqual(body["error"], "Confirm whether to reset learning progress.")
        self.assertEqual(body["error_message"]["code"], "request.reset_confirmation")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    async def test_http_error_keeps_legacy_reason_and_describes_owned_detail(self):
        response = await self.client.get("/api/forbidden")
        body = await response.json()
        self.assertEqual(response.status, 403)
        self.assertEqual(body["error"], "Forbidden")
        self.assertEqual(body["error_message"]["code"], "auth.csrf")

    async def test_auth_error_preserves_retry_and_clear_cookie_headers(self):
        response = await self.client.get("/api/auth")
        body = await response.json()
        self.assertEqual(response.status, 503)
        self.assertEqual(response.headers["Retry-After"], "5")
        self.assertEqual(response.cookies["fixture_session"]["max-age"], "0")
        self.assertEqual(body["error_message"]["code"], "auth.unavailable")


if __name__ == "__main__":
    unittest.main()
