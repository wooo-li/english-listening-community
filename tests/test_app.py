"""Composition checks using fake HA/MA HTTP servers, never a real speaker."""

import hashlib
import io
import math
import secrets
import struct
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import AsyncMock, patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening import __version__
from listening.app import create_app
from listening.auth import COOKIE_NAME, CSRF_HEADER
from listening.config import Config


def audio_sample():
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"".join(struct.pack("<h", int(2000 * math.sin(2 * math.pi * 440 * n / 8000)))
                                  for n in range(4000)))
    return output.getvalue()


class AppIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="listening-app-test-")
        self.root = Path(self.temp.name)
        self.ma_calls = []
        self.allowed_player_commands = set()
        self.player_volume = 26
        self.player_volumes = {"test-web-player": 26, "test-other-player": 18}
        self.players_unavailable = False
        self.ha_tokens = {"ha-test-token"}
        self.ha_unavailable = False
        ha = web.Application()
        ha.router.add_get("/api/", self.ha_api)
        ha.router.add_post("/auth/token", self.ha_token)
        self.ha_server = TestServer(ha)
        await self.ha_server.start_server()
        ma = web.Application()
        ma.router.add_post("/api", self.ma_api)
        self.ma_server = TestServer(ma)
        await self.ma_server.start_server()
        (self.root / "audio").mkdir()
        self.config = Config(ma_url=str(self.ma_server.make_url("/")), ma_token="ma-test-token",
                             ha_url=str(self.ha_server.make_url("/")), public_url="http://listening.test:8097",
                             player_id="test-web-player", provider_id="filesystem_local--test",
                             audio_root=self.root / "audio", data_dir=self.root / "state", mqtt={})
        self.app = await create_app(self.config, background=False)
        self.client = TestClient(TestServer(self.app), cookie_jar=aiohttp.CookieJar(unsafe=True))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        await self.ma_server.close()
        await self.ha_server.close()
        self.temp.cleanup()
        playback_calls = [command for command, _ in self.ma_calls
                          if command.startswith(("player_queues/", "players/cmd/"))]
        self.assertEqual([command for command in playback_calls if command not in self.allowed_player_commands], [],
                         "Composition/read/settings/import-preview paths must not control playback")

    async def ha_api(self, request):
        if self.ha_unavailable:
            return web.Response(status=503)
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        return web.json_response({"message": "API running"}, status=200 if token in self.ha_tokens else 401)

    async def ha_token(self, request):
        return web.json_response({"error": "invalid_grant"}, status=400)

    async def ma_api(self, request):
        if request.headers.get("Authorization") != "Bearer ma-test-token":
            return web.Response(status=401)
        body = await request.json()
        command, args = body["command"], body.get("args", {})
        self.ma_calls.append((command, args))
        if command == "music/playlists/library_items":
            return web.json_response([
                {"uri": "library://playlist/12", "name": "Sample Stories", "item_id": "12", "provider": "library"},
                {"uri": "library://playlist/13", "name": "More Stories", "item_id": "13", "provider": "library"},
            ])
        if command == "music/playlists/playlist_tracks":
            return web.json_response([
                {"uri": "library://track/1", "name": "Story One", "duration": 60, "media_type": "track"},
                {"uri": "library://track/2", "name": "Story Two", "duration": 120, "media_type": "track"},
            ])
        if command == "players/get":
            player_id = args["player_id"]
            return web.json_response({"player_id": player_id, "available": True,
                                      "volume_level": self.player_volumes.get(player_id, 26), "volume_muted": False,
                                      "supported_features": ["volume_set"], "state": "idle"})
        if command == "players/all":
            if self.players_unavailable:
                return web.json_response({"error_code": "offline"}, status=503)
            return web.json_response([
                *getattr(self, "extra_players", []),
                {"player_id": "test-web-player", "display_name": "Web player", "provider": "sendspin", "available": True, "enabled": True},
                {"player_id": "test-other-player", "name": "Other speaker", "provider": "airplay", "available": True, "enabled": True},
                {"player_id": "test-offline-player", "name": "Offline speaker", "provider": "chromecast", "available": False, "enabled": True},
            ])
        if command == "players/cmd/volume_set":
            self.player_volume = args["volume_level"]
            self.player_volumes[args["player_id"]] = args["volume_level"]
            return web.json_response(None)
        return web.json_response({"error_code": "unsupported_test_command"}, status=400)

    def headers(self, mutation=False):
        result = {"Authorization": "Bearer ha-test-token"}
        if mutation:
            result["X-Requested-With"] = CSRF_HEADER
        return result

    async def test_health_is_public_import_page_redirects_and_api_requires_login(self):
        health = await self.client.get("/health")
        self.assertEqual(health.status, 200)
        self.assertEqual(await health.json(), {"status": "ok", "version": __version__})
        page = await self.client.get("/", allow_redirects=False)
        self.assertEqual(page.status, 302)
        self.assertEqual(page.headers["Location"], "/auth/login")
        plans = await self.client.get("/api/plans")
        catalog = await self.client.get("/api/playlists")
        self.assertEqual([plans.status, catalog.status], [401, 401])
        self.assertEqual(self.ma_calls, [])

    async def test_authenticated_catalog_and_disabled_plan_defaults(self):
        page = await self.client.get("/", headers=self.headers())
        self.assertEqual(page.status, 200)
        self.assertIn("text/html", page.headers["Content-Type"])
        # HA keeps its original page metadata and has no standalone icon routes.
        self.assertNotIn('/static/icons/', await page.text())
        plans = await self.client.get("/api/plans", headers=self.headers())
        state = await plans.json()
        self.assertEqual(plans.status, 200)
        self.assertEqual([plan["id"] for plan in state], ["plan_1", "plan_2", "plan_3"])
        self.assertTrue(all(not plan["config"]["enabled"] for plan in state))
        self.assertTrue(all(set(plan["config"]["days"]) == {"mon", "tue", "wed", "thu", "fri", "sat", "sun"} for plan in state))
        catalog = await self.client.get("/api/playlists", headers=self.headers())
        self.assertEqual(catalog.status, 200)
        self.assertEqual((await catalog.json())[0]["uri"], "library://playlist/12")
        self.assertEqual([command for command, _ in self.ma_calls], ["music/playlists/library_items"])

    async def test_draft_save_keeps_schedule_days_independent_and_never_plays(self):
        response = await self.client.post("/api/plans/plan_1/draft", headers=self.headers(True),
                                          json={"path": "playlist_uri", "value": "library://playlist/12"})
        draft = await response.json()
        self.assertEqual(response.status, 200)
        self.assertTrue(draft["dirty"])
        self.assertEqual(draft["config"]["playlist_uri"], "")
        self.assertEqual(draft["draft"]["playlist_uri"], "library://playlist/12")
        self.assertEqual(self.ma_calls, [])
        saved = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True), json={"reset_playlist": False})
        result = await saved.json()
        self.assertEqual(saved.status, 200, result)
        self.assertFalse(result["dirty"])
        self.assertEqual(result["config"]["playlist_uri"], "library://playlist/12")
        for path, value in (("days.mon.start", "19:15"), ("days.mon.minutes", 45), ("days.tue.enabled", False)):
            changed = await self.client.post("/api/plans/plan_1/draft", headers=self.headers(True), json={"path": path, "value": value})
            self.assertEqual(changed.status, 200, await changed.text())
        saved = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True), json={})
        result = await saved.json()
        self.assertEqual(saved.status, 200, result)
        days = result["config"]["days"]
        self.assertEqual(days["mon"], {"enabled": True, "start": "19:15", "minutes": 45})
        self.assertEqual(days["tue"]["start"], "18:00")
        self.assertFalse(days["tue"]["enabled"])
        state = await (await self.client.get("/api/plans", headers=self.headers())).json()
        self.assertTrue(all(not plan["config"]["enabled"] for plan in state))
        self.assertTrue(all(not plan["progress"]["completed"] for plan in state))

    async def test_post_requires_header_even_with_valid_bearer_and_rejects_bad_settings(self):
        denied = await self.client.post("/api/plans/plan_1/draft", headers=self.headers(), json={"path": "name", "value": "Changed"})
        self.assertEqual(denied.status, 403)
        state = await (await self.client.get("/api/plans", headers=self.headers())).json()
        self.assertEqual(state[0]["draft"]["name"], "Plan 1")
        invalid = await self.client.post("/api/plans/plan_1/draft", headers=self.headers(True), json=[])
        self.assertEqual(invalid.status, 400)
        unknown = await self.client.post("/api/plans/not-a-plan/save", headers=self.headers(True), json={})
        self.assertEqual(unknown.status, 400)

    async def test_replacing_saved_playlist_requires_explicit_progress_reset(self):
        for uri, confirm, expected in (("library://playlist/12", False, 200),
                                       ("library://playlist/13", False, 400)):
            await self.client.post("/api/plans/plan_1/draft", headers=self.headers(True),
                                   json={"path": "playlist_uri", "value": uri})
            response = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True),
                                              json={"reset_playlist": confirm})
            body = await response.json()
            self.assertEqual(response.status, expected, body)
        plans = await (await self.client.get("/api/plans", headers=self.headers())).json()
        self.assertEqual(plans[0]["config"]["playlist_uri"], "library://playlist/12")
        self.assertEqual(plans[0]["draft"]["playlist_uri"], "library://playlist/13")
        self.assertTrue(plans[0]["dirty"])
        confirmed = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True),
                                           json={"reset_playlist": True})
        result = await confirmed.json()
        self.assertEqual(confirmed.status, 200, result)
        self.assertEqual(result["config"]["playlist_uri"], "library://playlist/13")
        self.assertFalse(result["dirty"])
        self.assertEqual(result["progress"]["position"], 0)
        self.assertFalse(result["config"]["enabled"])

    async def test_audio_upload_preview_does_not_publish_files_or_control_music(self):
        body = aiohttp.FormData()
        body.add_field("title", "Sample Stories")
        body.add_field("files", audio_sample(), filename="01 Hello.wav", content_type="audio/wav")
        preview = await self.client.post("/api/uploads", headers=self.headers(True), data=body)
        result = await preview.json()
        self.assertEqual(preview.status, 201, result)
        self.assertEqual(result["status"], "preview")
        self.assertEqual(len(result["tracks"]), 1)
        self.assertGreater(result["tracks"][0]["duration"], 0)
        self.assertFalse((self.config.audio_root / "imports").exists())
        readback = await self.client.get("/api/imports/" + result["id"], headers=self.headers())
        self.assertEqual(readback.status, 200)
        self.assertEqual(self.ma_calls, [])

    async def test_atomic_full_config_save_preserves_progress_and_rejects_stale_revision(self):
        before = self.app["engine"].get_plan("plan_1")
        config = before["config"]
        config.update(name="Evening English", manual_time_mode="shared")
        response = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True),
                                          json={"config": config, "expected_revision": before["revision"],
                                                "reset_progress": False})
        saved = await response.json()
        self.assertEqual(response.status, 200, saved)
        self.assertEqual(saved["config"]["manual_time_mode"], "shared")
        self.assertEqual(saved["progress"], before["progress"])
        changed = {**config, "name": "Stale edit"}
        stale = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True),
                                       json={"config": changed, "expected_revision": before["revision"]})
        self.assertEqual(stale.status, 400, await stale.text())
        self.assertEqual(self.app["engine"].get_plan("plan_1")["config"]["name"], "Evening English")
        for extra in ({"expected_revision": True}, {"reset_progress": "yes"}):
            invalid = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True),
                                             json={"config": changed, "expected_revision": saved["revision"], **extra})
            self.assertEqual(invalid.status, 400, await invalid.text())

    async def test_confirmed_reset_is_part_of_full_save(self):
        mutable = self.app["engine"]._state("plan_1")
        mutable["progress"].update(track_index=1, repeat_index=1, round_index=1, position=17)
        before = self.app["engine"].get_plan("plan_1")
        config = {**before["config"], "name": "Reset after confirmation"}
        response = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True),
                                          json={"config": config, "expected_revision": before["revision"],
                                                "reset_progress": True})
        result = await response.json()
        self.assertEqual(response.status, 200, result)
        self.assertEqual(result["config"]["name"], config["name"])
        self.assertEqual([result["progress"][key] for key in ("track_index", "repeat_index", "round_index", "position")],
                         [0, 0, 0, 0])

    async def test_player_volume_is_authenticated_live_and_not_a_plan_edit(self):
        self.allowed_player_commands.add("players/cmd/volume_set")
        denied = await self.client.get("/api/player")
        self.assertEqual(denied.status, 401)
        player = await self.client.get("/api/player", headers=self.headers())
        state = await player.json()
        self.assertEqual(player.status, 200, state)
        self.assertEqual(state["volume_level"], 26)
        before = self.app["engine"].get_plan("plan_1")
        denied_write = await self.client.post("/api/plans/plan_1/command", headers=self.headers(),
                                              json={"action": "volume", "value": 42})
        self.assertEqual(denied_write.status, 403)
        changed = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True),
                                         json={"action": "volume", "value": 42})
        actual = await changed.json()
        self.assertEqual(changed.status, 200, actual)
        self.assertEqual(actual["volume_level"], 42)
        after = self.app["engine"].get_plan("plan_1")
        self.assertEqual(before["config"], after["config"])
        self.assertEqual(before["draft"], after["draft"])
        self.assertEqual(before["revision"], after["revision"])
        invalid = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True),
                                         json={"action": "volume", "value": True})
        self.assertEqual(invalid.status, 400)
        unknown = await self.client.post("/api/plans/not-a-plan/command", headers=self.headers(True),
                                         json={"action": "volume", "value": 80})
        self.assertEqual(unknown.status, 400)
        self.assertEqual(self.player_volume, 42)

    async def test_output_list_requires_auth_and_never_controls_audio(self):
        denied = await self.client.get("/api/players")
        self.assertEqual(denied.status, 401)
        self.assertEqual(self.ma_calls, [])
        response = await self.client.get("/api/players", headers=self.headers())
        self.assertEqual(response.status, 200)
        rows = (await response.json())["players"]
        self.assertEqual({row["player_id"] for row in rows}, {"test-web-player", "test-other-player", "test-offline-player"})
        other = next(row for row in rows if row["player_id"] == "test-other-player")
        self.assertEqual(other, {"player_id": "test-other-player", "name": "Other speaker", "protocol": "AirPlay", "available": True, "enabled": True})
        self.assertEqual(self.ma_calls, [("players/all", {"return_unavailable": True, "return_disabled": True})])

    async def test_universal_player_routes_label_each_distinct_output(self):
        routes = [[{"protocol_domain": "airplay", "available": True},
                   {"protocol_domain": "sendspin", "available": True, "derived_from": "airplay-id"},
                   {"protocol_domain": "dlna", "available": False}],
                  [{"protocol_domain": "dlna", "available": True}],
                  [{"protocol_domain": "airplay", "available": False}], []]
        self.extra_players = [
            {"player_id": f"up-{i}", "provider": "universal_player", "name": "客厅",
             "available": i < 2, "enabled": True, "output_protocols": options}
            for i, options in enumerate(routes)
        ]
        response = await self.client.get("/api/players", headers=self.headers())
        rows = [row for row in (await response.json())["players"] if row["name"] == "客厅"]
        self.assertEqual([row["protocol"] for row in rows], ["AirPlay", "DLNA", "AirPlay", "Network player"])
        self.assertNotIn("protocol_message", rows[0])
        self.assertIn("protocol_message", rows[-1])

    async def test_plan_output_save_and_live_volume_target_each_selected_player(self):
        self.allowed_player_commands.add("players/cmd/volume_set")
        before = self.app["engine"].get_plan("plan_2")
        changed = {**before["config"], "player_id": "test-other-player"}
        response = await self.client.post("/api/plans/plan_2/save", headers=self.headers(True),
                                          json={"config": changed, "expected_revision": before["revision"]})
        self.assertEqual(response.status, 200, await response.text())
        read = await self.client.get("/api/player?plan_id=plan_2", headers=self.headers())
        actual = await read.json()
        self.assertEqual((actual["player_id"], actual["volume_level"]), ("test-other-player", 18))
        self.assertEqual(self.app["engine"].get_plan("plan_1")["config"]["player_id"], "test-web-player")
        stale = await self.client.post("/api/plans/plan_2/command", headers=self.headers(True),
                                       json={"action": "volume", "value": 100, "expected_player_id": "test-web-player"})
        self.assertEqual(stale.status, 400, await stale.text())
        self.assertEqual(self.player_volumes, {"test-web-player": 26, "test-other-player": 18})
        response = await self.client.post("/api/plans/plan_2/command", headers=self.headers(True),
                                          json={"action": "volume", "value": 35, "expected_player_id": "test-other-player"})
        self.assertEqual(response.status, 200, await response.text())
        self.assertEqual(self.player_volumes, {"test-web-player": 26, "test-other-player": 35})
        invalid = await self.client.get("/api/player?plan_id=not-a-plan", headers=self.headers())
        self.assertEqual(invalid.status, 400)

    async def test_invalid_or_offline_output_does_not_save_or_fall_back(self):
        before = self.app["engine"].get_plan("plan_1")
        for player_id in ("unknown-output", "test-offline-player", "", "bad\noutput", True):
            response = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True),
                                              json={"config": {**before["config"], "player_id": player_id}, "expected_revision": before["revision"]})
            self.assertEqual(response.status, 400, await response.text())
            self.assertEqual(self.app["engine"].get_plan("plan_1")["config"], before["config"])
        self.players_unavailable = True
        response = await self.client.post("/api/plans/plan_1/save", headers=self.headers(True),
                                          json={"config": {**before["config"], "player_id": "test-other-player"}, "expected_revision": before["revision"]})
        self.assertEqual(response.status, 400)
        self.assertEqual(self.app["engine"].get_plan("plan_1")["revision"], before["revision"])

    async def test_undo_skip_and_import_draft_discard_never_start_audio(self):
        skipped = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True),
                                         json={"action": "skip_today"})
        self.assertEqual(skipped.status, 200, await skipped.text())
        undo = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True),
                                      json={"action": "undo_skip"})
        state = await undo.json()
        self.assertEqual(undo.status, 200, state)
        self.assertNotEqual(state["playback_state"], "Playing")
        await self.client.post("/api/plans/plan_1/draft", headers=self.headers(True),
                               json={"path": "playlist_uri", "value": "library://playlist/12"})
        pending = self.app["engine"].get_plan("plan_1")
        self.assertTrue(pending["dirty"])
        discard = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True),
                                         json={"action": "discard_draft", "expected_revision": pending["revision"]})
        clean = await discard.json()
        self.assertEqual(discard.status, 200, clean)
        self.assertFalse(clean["dirty"])
        self.assertEqual(clean["config"]["playlist_uri"], "")

    async def test_track_list_and_selection_are_authenticated_and_bound_to_plan(self):
        engine = self.app["engine"]
        url = "/api/plans/plan_1"
        menu = {"track_token": "list-token", "current": 0, "tracks": [{"name":"A","duration":60}]}
        with patch.object(engine, "plan_tracks", AsyncMock(return_value=menu)) as load:
            self.assertEqual((await self.client.get(url+"/tracks")).status, 401)
            response = await self.client.get(url+"/tracks", headers=self.headers())
            self.assertEqual(await response.json(), menu)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            load.assert_awaited_once_with("plan_1")
        with patch.object(engine, "select_track", AsyncMock(return_value=engine.get_plan("plan_1"))) as move:
            body = {"action":"select_track", "track_token":"list-token", "track_index":1}
            for data, expected in [(dict(body, track_index=True), 400), (dict(body, track_token=""), 400), (body, 200)]:
                response = await self.client.post(url+"/command", headers=self.headers(True), json=data)
                self.assertEqual(response.status, expected, await response.text())
            move.assert_awaited_once_with("plan_1", "list-token", 1)

    async def test_skip_track_requires_visible_occurrence(self):
        engine = self.app["engine"]
        with patch.object(engine, "skip_track", AsyncMock(return_value=engine.get_plan("plan_1"))) as skip:
            for token, status in [(None, 400), ("current-occurrence", 200)]:
                response = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True),
                    json={"action": "skip_track", "track_token": token})
                self.assertEqual(response.status, status, await response.text())
            skip.assert_awaited_once_with("plan_1", "current-occurrence")

    async def test_seek_route_requires_auth_and_csrf_and_passes_track_identity(self):
        result = self.app["engine"].get_plan("plan_1")
        result["progress"]["position"] = 135
        seek = AsyncMock(return_value=result)
        body = {"action": "seek", "position_seconds": 135, "track_token": "current-occurrence"}
        with patch.object(self.app["engine"], "seek", seek, create=True):
            denied = await self.client.post("/api/plans/plan_1/command", json=body)
            self.assertEqual(denied.status, 401)
            missing_csrf = await self.client.post("/api/plans/plan_1/command", headers=self.headers(), json=body)
            self.assertEqual(missing_csrf.status, 403)
            seek.assert_not_awaited()
            response = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True), json=body)
            self.assertEqual(response.status, 200, await response.text())
            self.assertEqual((await response.json())["progress"]["position"], 135)
            seek.assert_awaited_once_with("plan_1", position_seconds=135, track_token="current-occurrence")

    async def test_http_and_mqtt_reject_the_same_malformed_commands_before_dispatch(self):
        from listening import mqtt_bridge

        cases = [
            ("volume", {"value": True}, mqtt_bridge.volume_options),
            ("volume", {"value": 5, "expected_player_id": "bad\noutput"}, mqtt_bridge.volume_options),
            ("seek", {"position_seconds": 0, "track_token": ""}, mqtt_bridge.seek_options),
            ("discard_draft", {"expected_revision": False}, mqtt_bridge.expected_revision),
        ]
        engine = self.app["engine"]
        with patch.object(engine, "set_volume", AsyncMock()) as volume, \
                patch.object(engine, "seek", AsyncMock()) as seek, \
                patch.object(engine, "discard_draft", AsyncMock()) as discard:
            for action, fields, validate in cases:
                with self.subTest(action=action), self.assertRaises(ValueError):
                    validate(fields)
                response = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True),
                                                  json={"action": action, **fields})
                self.assertEqual(response.status, 400, await response.text())
            for call in (volume, seek, discard):
                call.assert_not_awaited()

    async def test_seek_route_rejects_malformed_or_unknown_requests_before_engine(self):
        seek = AsyncMock()
        valid = {"action": "seek", "position_seconds": 10, "track_token": "current-occurrence"}
        invalid = [{"position_seconds": value} for value in (True, None, "12", -1, 1.0, 1.5, float("nan"), float("inf"), 10**1000)]
        invalid += [{"track_token": token} for token in (None, "", " ", 1, "x" * 257)]
        with patch.object(self.app["engine"], "seek", seek, create=True):
            for fields in invalid:
                with self.subTest(fields=fields):
                    response = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True),
                                                      json={**valid, **fields})
                    self.assertEqual(response.status, 400, await response.text())
            unknown = await self.client.post("/api/plans/not-a-plan/command", headers=self.headers(True), json=valid)
            self.assertEqual(unknown.status, 400)
            seek.assert_not_awaited()

    async def test_seek_route_returns_stale_track_error_without_playback(self):
        seek = AsyncMock(side_effect=ValueError("The current track changed. Try again from its updated position."))
        with patch.object(self.app["engine"], "seek", seek, create=True):
            response = await self.client.post("/api/plans/plan_1/command", headers=self.headers(True),
                                              json={"action": "seek", "position_seconds": 0, "track_token": "old"})
        self.assertEqual(response.status, 400)
        self.assertIn("current track changed", (await response.json())["error"])

    async def test_revoked_cookie_is_removed_through_composed_error_middleware(self):
        sid = secrets.token_urlsafe(32)
        key = "auth/session:" + hashlib.sha256(sid.encode()).hexdigest()
        self.app["store"].set(key, {"access_token": "revoked-token", "refresh_token": "revoked-refresh",
                                  "expires_at": time.time() + 1800, "created": time.time(),
                                  "last_seen": time.time(), "last_validated": 0})
        response = await self.client.get("/api/plans", cookies={COOKIE_NAME: sid})
        self.assertEqual(response.status, 401)
        self.assertIsNone(self.app["store"].get(key))
        self.assertIn(COOKIE_NAME, response.cookies)
        self.assertEqual(response.cookies[COOKIE_NAME]["max-age"], "0")
        self.assertEqual((await response.json())["login_url"], "/auth/login")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    async def test_auth_outage_keeps_retry_headers_and_session_through_composition(self):
        sid = secrets.token_urlsafe(32)
        key = "auth/session:" + hashlib.sha256(sid.encode()).hexdigest()
        self.app["store"].set(key, {"access_token": "ha-test-token", "refresh_token": "unused-refresh",
                                  "expires_at": time.time() + 1800, "created": time.time(),
                                  "last_seen": time.time(), "last_validated": 0})
        self.ha_unavailable = True
        response = await self.client.get("/api/plans", cookies={COOKIE_NAME: sid})
        self.assertEqual(response.status, 503)
        self.assertEqual(response.headers["Retry-After"], "5")
        self.assertIsNotNone(self.app["store"].get(key))
        self.assertNotIn(COOKIE_NAME, response.cookies)


if __name__ == "__main__":
    unittest.main()
