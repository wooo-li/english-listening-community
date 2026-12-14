"""Expose the listening service as native Home Assistant MQTT entities."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import math
import re
import time
from collections import OrderedDict
from contextlib import suppress
from typing import Any

from .messages import describe_message
from .eventlog import log_context, log_event

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
PLAN_IDS = ("plan_1", "plan_2", "plan_3")
EMPTY_PLAYLIST = "Choose a playlist"
RESUME_OPTIONS = {"Continue from saved position": "position", "Restart current track": "restart_track"}
MANUAL_TIME_OPTIONS = {"Separate from daily target": "separate", "Count toward daily target": "shared"}
NUMBER_BOUNDS = {"track_repeats": (1, 20), "group_rounds": (1, 100), "volume": (0, 100)}
PLAYBACK_ACTIONS = {"play", "pause", "skip_today", "undo_skip"}


def seek_options(body: dict[str, Any]) -> dict[str, Any]:
    """Reject malformed seek requests before they can reach the player or cursor."""
    position = body.get("position_seconds")
    try:
        valid_position = type(position) is int and position >= 0 and math.isfinite(position)
    except OverflowError:
        valid_position = False
    if not valid_position:
        raise ValueError("Track position must be a whole number of seconds from zero.")
    track_token = body.get("track_token")
    if not isinstance(track_token, str) or not track_token.strip() or len(track_token) > 256:
        raise ValueError("Provide the current track token before changing its position.")
    return {"position_seconds": position, "track_token": track_token}


def save_options(body: dict[str, Any], *, full_config_required: bool = False) -> dict[str, Any]:
    """Validate transport fields before an atomic engine save can mutate state."""
    if not isinstance(body, dict):
        raise ValueError("Provide a plan configuration object.")
    for key in ("reset_playlist", "reset_progress"):
        if key in body and type(body[key]) is not bool:
            raise ValueError("Confirm whether to reset learning progress.")
    revision = body.get("expected_revision")
    if "expected_revision" in body and (type(revision) is not int or revision < 0):
        raise ValueError("Provide the saved plan revision.")
    if "player_id" in body:
        if (set(body) - {"action", "request_id", "player_id", "expected_revision"}
                or type(revision) is not int or not isinstance(body["player_id"], str)
                or not body["player_id"].strip()):
            raise ValueError("Invalid output device change.")
        return {"output_player_id": body["player_id"], "expected_revision": revision}
    config = body.get("config")
    if full_config_required or "config" in body:
        if not isinstance(config, dict) or type(revision) is not int:
            raise ValueError("Provide the full plan configuration and its saved revision.")
    options = {"reset_playlist": body.get("reset_playlist", False)}
    if "config" in body:
        options["config"] = config
    if "reset_progress" in body:
        options["reset_progress"] = body["reset_progress"]
    if "expected_revision" in body:
        options["expected_revision"] = revision
    return options


def playlist_options(catalog: list[dict[str, Any]]) -> dict[str, str]:
    """Return human labels -> URIs without exposing IDs or merging equal names."""
    rows = {str(row["uri"]): str(row.get("name") or "Untitled playlist")
            for row in catalog if row.get("uri")}
    reserved = set(rows.values()) | {EMPTY_PLAYLIST}
    counts = {name: list(rows.values()).count(name) for name in set(rows.values())}
    options = {EMPTY_PLAYLIST: ""}
    for uri, name in sorted(rows.items(), key=lambda pair: (pair[1].casefold(), pair[0])):
        label = name
        if counts[name] > 1 or label in options:
            suffix = 1
            while f"{name} ({suffix})" in reserved or f"{name} ({suffix})" in options:
                suffix += 1
            label = f"{name} ({suffix})"
        options[label] = uri
    return options


def _value_template(path: str) -> str:
    return "{{ value_json." + path + " }}"


def _parse_value(path: str, payload: str, choices: dict[str, str]) -> Any:
    if path == "playlist_uri":
        if payload not in choices:
            raise ValueError("This playlist is no longer available. Refresh the playlist list.")
        return choices[payload]
    if path == "resume":
        if payload not in RESUME_OPTIONS:
            raise ValueError("Choose a valid resume mode.")
        return RESUME_OPTIONS[payload]
    if path == "manual_time_mode":
        if payload not in MANUAL_TIME_OPTIONS:
            raise ValueError("Choose a valid manual listening mode.")
        return MANUAL_TIME_OPTIONS[payload]
    if path == "name":
        value = payload.strip()
        if not value or len(value) > 64:
            raise ValueError("Plan names must contain 1 to 64 characters.")
        return value
    if path == "enabled" or re.fullmatch(r"days\.(mon|tue|wed|thu|fri|sat|sun)\.enabled", path):
        if payload.upper() not in {"ON", "OFF"}:
            raise ValueError("The enabled setting must be ON or OFF.")
        return payload.upper() == "ON"
    if re.fullmatch(r"days\.(mon|tue|wed|thu|fri|sat|sun)\.start", path):
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d(?::00)?", payload):
            raise ValueError("Choose a start time in hours and whole minutes.")
        return payload[:5]
    bounds = NUMBER_BOUNDS.get(path)
    if re.fullmatch(r"days\.(mon|tue|wed|thu|fri|sat|sun)\.minutes", path):
        bounds = (1, 120)
    if bounds:
        try:
            value = float(payload)
        except ValueError as error:
            raise ValueError("Enter a whole number.") from error
        if not math.isfinite(value) or value != int(value) or not bounds[0] <= value <= bounds[1]:
            raise ValueError(f"Enter a whole number from {bounds[0]} to {bounds[1]}.")
        return int(value)
    raise ValueError("Unknown plan setting.")


def identity_settings(config: dict[str, Any]) -> dict[str, str]:
    """Return stable MQTT/HA names, preserving IDs for existing installations.

    An omitted instance_id keeps the pre-0.3 entity IDs. New installations can
    opt into a namespace without changing the product's three-plan model.
    """
    instance = config.get("instance_id", "")
    if not isinstance(instance, str) or (instance and not re.fullmatch(r"[a-z0-9][a-z0-9_]{0,47}", instance)):
        raise ValueError("MQTT instance_id must use lowercase letters, digits or underscores.")
    suffix = f"_{instance}" if instance else ""
    prefix = config.get("prefix", "english_listening" + suffix)
    if not isinstance(prefix, str) or not prefix.strip("/") or re.search(r"[+#\x00]", prefix):
        raise ValueError("The MQTT topic prefix is invalid.")
    client_id = config.get("client_id", f"english-listening-{instance}" if instance else "english-listening-service")
    if not isinstance(client_id, str) or not client_id:
        raise ValueError("The MQTT client_id is invalid.")
    return {
        "prefix": prefix.strip("/"),
        "client_id": client_id,
        "entity_prefix": "el" + suffix + "_",
        "unique_id_prefix": "english_listening" + suffix + "_",
        "device_id_prefix": "english_listening" + suffix + "_",
    }


class MQTTBridge:
    def __init__(self, engine: Any, config: dict[str, Any], import_url: str) -> None:
        self.engine = engine
        self.config = config
        self.import_url = import_url
        self.identity = identity_settings(config)
        self.prefix = self.identity["prefix"]
        self.discovery_prefix = str(config.get("discovery_prefix", "homeassistant")).strip("/")
        self.availability_topic = self.prefix + "/availability"
        self._client: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._connected = False
        self._rediscover = True
        self._discovery_signature = None
        self._last_states: dict[str, str] = {}
        self._choices = {EMPTY_PLAYLIST: ""}
        self._messages: dict[str, str] = {}
        self._last_results: dict[str, dict[str, Any]] = {}
        self._request_history: dict[str, OrderedDict] = {}
        self._command_lock = asyncio.Lock()
        self._players: dict[str, dict[str, Any]] = {}
        self._player_options: list[dict[str, Any]] = []
        self._closed = False

    @property
    def connected(self) -> bool:
        return self._connected

    async def start(self) -> None:
        import paho.mqtt.client as mqtt

        self._loop = asyncio.get_running_loop()
        self._closed = False
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                   client_id=self.identity["client_id"],
                                   clean_session=True)
        if self.config.get("username"):
            self._client.username_pw_set(self.config["username"], self.config.get("password"))
        self._client.will_set(self.availability_topic, "offline", qos=1, retain=True)
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.connect_async(self.config.get("host", "127.0.0.1"),
                                   int(self.config.get("port", 1883)), keepalive=30)
        self._client.loop_start()
        self._task = asyncio.create_task(self._publish_loop(), name="ha-mqtt-publisher")

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code != 0:
            code = getattr(reason_code, "value", reason_code)
            log_event("mqtt.connection_rejected", level="WARNING", error_code=code if type(code) is int else "rejected",
                      throttle_key="mqtt:connection_rejected", throttle_seconds=30)
            return
        client.subscribe([(self.prefix + "/+/set/#", 1),
                          (self.prefix + "/+/action", 1), (self.discovery_prefix + "/status", 1)])
        if self._loop:
            self._loop.call_soon_threadsafe(self._mark_connected)

    def _mark_connected(self) -> None:
        if not self._connected:
            log_event("mqtt.connected", source="mqtt")
        self._connected = True
        self._rediscover = True
        self._last_states.clear()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        if self._loop:
            self._loop.call_soon_threadsafe(setattr, self, "_connected", False)

    def _on_message(self, client, userdata, message) -> None:
        if not self._loop or self._closed:
            return
        # A broker can replay retained commands when a client reconnects. Such a
        # replay must never start music or reset progress.
        if message.retain and message.topic != self.discovery_prefix + "/status":
            return
        if len(message.payload) > 16384:
            return
        future = asyncio.run_coroutine_threadsafe(
            self.handle_message(message.topic, bytes(message.payload), retained=bool(message.retain)),
            self._loop,
        )
        future.add_done_callback(self._log_callback_error)

    @staticmethod
    def _log_callback_error(future) -> None:
        try:
            future.result()
        except Exception as error:
            log_event("mqtt.processing_failed", level="ERROR", error_type=type(error).__name__,
                      throttle_key="mqtt:processing_failed", throttle_seconds=30)

    def set_catalog(self, catalog: list[dict[str, Any]]) -> None:
        choices = playlist_options(catalog)
        if choices != self._choices:
            self._choices = choices
            self._rediscover = True
            self._last_states.clear()

    def _all_choices(self) -> dict[str, str]:
        choices = dict(self._choices)
        known = set(choices.values())
        for state in self.engine.states():
            for section in ("config", "draft"):
                uri = state.get(section, {}).get("playlist_uri", "")
                if uri and uri not in known:
                    label = "Selected playlist (temporarily unavailable)"
                    suffix = 2
                    while label in choices:
                        label = f"Selected playlist (temporarily unavailable) ({suffix})"
                        suffix += 1
                    choices[label] = uri
                    known.add(uri)
        return choices

    async def handle_message(self, topic: str, payload: bytes, retained: bool = False) -> None:
        gate = getattr(self.engine, "cutover", None)
        if gate is None:
            return await self._handle_admitted(topic, payload, retained)
        with gate.admission() as admitted:
            if admitted:
                return await self._handle_admitted(topic, payload, retained)
            log_event("mqtt.command_rejected", reason="upgrade_switching")

    async def _handle_admitted(self, topic, payload, retained):
        if topic == self.discovery_prefix + "/status":
            if payload == b"online":
                self._rediscover = True
                self._last_states.clear()
            return
        if retained or len(payload) > 16384:
            return
        if not topic.startswith(self.prefix + "/"):
            return
        match = re.fullmatch(r"(plan_[123])/(action|set/(.+))", topic[len(self.prefix) + 1:])
        if not match:
            return
        plan_id, _, path = match.groups()
        # MQTT QoS 1 may deliver a command twice. Serialize validation, execution
        # and acknowledgement so duplicate saves cannot reset a plan twice.
        async with self._command_lock:
            request_id = None
            digest = None
            history = self._request_history.setdefault(plan_id, OrderedDict())
            cache_result = False
            json_logged = False
            try:
                value = payload.decode("utf-8")
                if path:
                    parsed = _parse_value(path, value, self._all_choices())
                    if path == "volume":
                        self._cache_player(await self.engine.set_volume(parsed, plan_id=plan_id))
                        self._messages[plan_id] = "Player volume updated."
                    else:
                        await self.engine.update_draft(plan_id, path, parsed)
                        self._messages[plan_id] = "Changes pending. Select Edit plan to review and save."
                elif value.lstrip().startswith("{"):
                    body = json.loads(value)
                    request_id = body.get("request_id") if isinstance(body, dict) else None
                    if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
                        request_id = None
                        raise ValueError("Provide a unique request id.")
                    digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                    if request_id in history:
                        previous_digest, previous_result = history[request_id]
                        if previous_digest != digest:
                            raise ValueError("This request id was already used for another action.")
                        self._last_results[plan_id] = copy.deepcopy(previous_result)
                        log_event("mqtt.command_replayed", source="mqtt", plan_id=plan_id, request_id=request_id,
                                  outcome="succeeded" if previous_result.get("ok") else "rejected")
                        self._last_states.pop(plan_id, None)
                        self._publish_plan(plan_id)
                        return
                    cache_result = True
                    json_logged = True
                    await self._json_action(plan_id, body)
                    self._last_results[plan_id] = {"request_id": request_id, "ok": True, "error": ""}
                elif value == "save":
                    await self.engine.save_plan(plan_id, reset_playlist=False)
                    self._messages[plan_id] = "Plan saved."
                elif value == "save_reset_playlist":
                    await self.engine.save_plan(plan_id, reset_playlist=True)
                    self._messages[plan_id] = "New playlist saved. Progress starts from the first track."
                elif value in PLAYBACK_ACTIONS | {"reset"}:
                    await self.engine.command(plan_id, value)
                    self._messages[plan_id] = self._action_message(value)
                else:
                    raise ValueError("Unknown listening action.")
            except Exception as error:
                message = str(error)[:240] or "The operation could not be completed."
                self._messages[plan_id] = message
                if request_id is not None:
                    self._last_results[plan_id] = {"request_id": request_id, "ok": False, "error": message}
                if not json_logged:
                    log_event("mqtt.command_rejected", level="WARNING", source="mqtt", plan_id=plan_id,
                              request_id=request_id, outcome="rejected", error_type=type(error).__name__,
                              reason_code=describe_message(message)["code"],
                              throttle_key="mqtt:rejected:"+plan_id if request_id is None else None,
                              throttle_seconds=30 if request_id is None else 0)
            if cache_result and request_id is not None:
                history[request_id] = (digest, copy.deepcopy(self._last_results[plan_id]))
                while len(history) > 64:
                    history.popitem(last=False)
            self._last_states.pop(plan_id, None)
            self._publish_plan(plan_id)

    @staticmethod
    def _action_message(action: str) -> str:
        return {"play": "Playback requested.", "pause": "Playback paused; progress kept.",
                "skip_today": "Skipped today; progress kept.",
                "undo_skip": "Skip cleared. Playback has not resumed.",
                "reset": "Progress reset."}[action]

    async def _json_action(self, plan_id: str, body: dict[str, Any]) -> None:
        action = body.get("action") if isinstance(body, dict) else None
        label = action if isinstance(action, str) and action in PLAYBACK_ACTIONS | {
            "save", "seek", "volume", "refresh_players", "discard_draft", "reset"} else "unknown"
        started = time.monotonic()
        audit = {"domain_result": False}
        with log_context(source="mqtt", plan_id=plan_id,
                         request_id=body.get("request_id") if isinstance(body, dict) else None):
            log_event("mqtt.command_received", level="DEBUG", action=label)
            try:
                await self._execute_json_action(plan_id, body, _audit=audit)
            except asyncio.CancelledError:
                log_event("mqtt.command_completed", action=label, outcome="cancelled",
                          elapsed_ms=round((time.monotonic()-started)*1000, 3))
                raise
            except Exception as error:
                log_event("mqtt.command_completed", level="DEBUG" if audit["domain_result"] else "WARNING", action=label, outcome="rejected",
                          elapsed_ms=round((time.monotonic()-started)*1000, 3), error_type=type(error).__name__,
                          reason_code=describe_message(str(error))["code"])
                raise
            else:
                log_event("mqtt.command_completed", level="DEBUG" if audit["domain_result"] else "INFO", action=label, outcome="succeeded",
                          elapsed_ms=round((time.monotonic()-started)*1000, 3))

    async def _execute_json_action(self, plan_id: str, body: dict[str, Any], *, _audit=None) -> None:
        def domain_result():
            if _audit is not None:
                _audit["domain_result"] = True

        action = body.get("action")
        if not isinstance(action, str):
            raise ValueError("Choose a valid listening action.")
        if action == "save":
            options = save_options(body, full_config_required=True)
            domain_result()
            await self.engine.save_plan(plan_id, **options)
            self._messages[plan_id] = "Plan saved."
        elif action in PLAYBACK_ACTIONS:
            domain_result()
            await self.engine.command(plan_id, action)
            self._messages[plan_id] = self._action_message(action)
        elif action == "seek":
            options = seek_options(body)
            domain_result()
            await self.engine.seek(plan_id, **options)
            self._messages[plan_id] = "Track position updated."
        elif action == "volume":
            value = body.get("value")
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError("Volume must be a whole number from 0 to 100.")
            expected = body.get("expected_player_id")
            if expected is not None and (not isinstance(expected, str) or not expected.strip()
                    or len(expected) > 256 or any(ord(char) < 32 or ord(char) == 127 for char in expected)):
                raise ValueError("Provide a valid expected output device before changing volume.")
            domain_result()
            self._cache_player(await self.engine.set_volume(value, plan_id=plan_id,
                                                            expected_player_id=expected))
            self._messages[plan_id] = "Player volume updated."
        elif action == "refresh_players":
            # This catalog read happens only for an explicit UI request. Keep the
            # last successful list if MA fails so saved/draft selections survive.
            players = await asyncio.wait_for(self.engine.player_catalog(), timeout=5)
            self._player_options = copy.deepcopy(players)
            self._messages[plan_id] = "Output device list refreshed."
        elif action == "discard_draft":
            revision = body.get("expected_revision")
            if type(revision) is not int or revision < 0:
                raise ValueError("Provide the saved plan revision.")
            await self.engine.discard_draft(plan_id, expected_revision=revision)
            domain_result()
            self._messages[plan_id] = "Pending imported selection discarded."
        else:
            # The destructive legacy reset command deliberately has no new JSON
            # equivalent: the new UI must save an explicitly confirmed reset.
            raise ValueError("Unknown listening action.")

    def _publish_plan(self, plan_id: str) -> None:
        if not self._connected or self._client is None:
            return
        encoded = json.dumps(self.state_payload(self.engine.get_plan(plan_id)), ensure_ascii=False, sort_keys=True)
        self._client.publish(f"{self.prefix}/{plan_id}/state", encoded, qos=1, retain=True)
        self._last_states[plan_id] = encoded

    def discovery(self) -> dict[str, dict[str, Any]]:
        """Build native entity definitions. Pure data allows schema verification."""
        result: dict[str, dict[str, Any]] = {}
        for plan_id in PLAN_IDS:
            entity_base = self.identity["entity_prefix"] + plan_id
            state_topic = f"{self.prefix}/{plan_id}/state"
            config_name = self.engine.get_plan(plan_id).get("config", {}).get("name", plan_id.replace("_", " ").title())
            device = {"identifiers": [self.identity["device_id_prefix"] + plan_id], "name": config_name,
                      "manufacturer": "English Listening", "model": "Listening plan",
                      "configuration_url": self.import_url}

            def entity(platform, key, name, **attributes):
                data = {"name": name, "unique_id": f"{self.identity['unique_id_prefix']}{plan_id}_{platform}_{key}",
                        "default_entity_id": f"{platform}.{entity_base}_{key}",
                        "device": device, "availability_topic": self.availability_topic,
                        "payload_available": "online", "payload_not_available": "offline"}
                if platform != "button":
                    data["state_topic"] = state_topic
                else:
                    data["command_topic"] = f"{self.prefix}/{plan_id}/action"
                if platform in {"switch", "number", "time", "select", "text", "button"}:
                    data["retain"] = False
                    data["qos"] = 1
                data.update(attributes)
                node = re.sub(r"[^a-zA-Z0-9_-]", "_", self.prefix)
                result[f"{self.discovery_prefix}/{platform}/{node}_{plan_id}_{key}/config"] = data

            def editable(platform, key, name, path, **attributes):
                value = _value_template("draft." + path)
                if platform == "switch":
                    value = "{{ 'ON' if value_json.draft." + path + " else 'OFF' }}"
                    attributes.update(payload_on="ON", payload_off="OFF")
                if platform == "time":
                    value = "{{ value_json.draft." + path + " ~ ':00' }}"
                value = attributes.pop("value_template", value)
                entity(platform, key, name, command_topic=f"{self.prefix}/{plan_id}/set/{path}",
                       value_template=value, **attributes)

            editable("text", "name", "Plan name", "name", min=1, max=64, mode="text")
            editable("switch", "enabled", "Automatic playback", "enabled", icon="mdi:calendar-clock")
            editable("select", "playlist", "Playlist", "playlist_uri",
                     options=list(self._all_choices()), value_template=_value_template("playlist_label"))
            for key, name in (("track_repeats", "Plays per track"), ("group_rounds", "Playlist rounds")):
                lo, hi = NUMBER_BOUNDS[key]
                editable("number", key, name, key, min=lo, max=hi, step=1,
                         mode="box")
            entity("number", "volume", "Player volume", min=0, max=100, step=1,
                   mode="slider", unit_of_measurement="%",
                   command_topic=f"{self.prefix}/{plan_id}/set/volume",
                   value_template=_value_template("player.volume_level"))
            editable("select", "resume", "Resume behavior", "resume", options=list(RESUME_OPTIONS),
                     value_template=_value_template("resume_label"))
            editable("select", "manual_time_mode", "Manual listening", "manual_time_mode",
                     options=list(MANUAL_TIME_OPTIONS), value_template=_value_template("manual_time_label"))
            for day, label in zip(DAYS, DAY_NAMES):
                editable("switch", day + "_enabled", label + " enabled", f"days.{day}.enabled")
                editable("time", day + "_start", label + " start", f"days.{day}.start")
                editable("number", day + "_minutes", label + " duration", f"days.{day}.minutes",
                         min=1, max=120, step=1, mode="box", unit_of_measurement="min")
            for key, name, template in (
                ("name", "Saved plan name", "config.name"), ("status", "Status", "status_label"),
                ("current", "Current track", "current_label"), ("progress", "Learning progress", "progress_label"),
                ("next_run", "Next scheduled session", "next_run_label"), ("save_status", "Settings", "save_label"),
                ("message", "Last operation", "message_label"), ("playlist_change", "Playlist changed", "playlist_change_label"),
            ):
                entity("sensor", key, name, value_template=_value_template(template))
            entity("sensor", "state", "Plan state", value_template=_value_template("playback_state"),
                   json_attributes_topic=state_topic)
            for key, name, action, icon in (
                ("save", "Save plan", "save", "mdi:content-save"),
                ("save_reset_playlist", "Use selected playlist and reset progress", "save_reset_playlist", "mdi:playlist-check"),
                ("play", "Listen now", "play", "mdi:play"), ("pause", "Pause", "pause", "mdi:pause"),
                ("skip_today", "Skip today", "skip_today", "mdi:calendar-remove"),
                ("undo_skip", "Undo skip", "undo_skip", "mdi:calendar-check"),
                ("reset", "Reset learning progress", "reset", "mdi:restart"),
            ):
                entity("button", key, name, payload_press=action, icon=icon)
        return result

    def state_payload(self, state: dict[str, Any]) -> dict[str, Any]:
        payload = copy.deepcopy(state)
        draft = state.get("draft", {})
        config = state.get("config", {})
        session_config = state.get("session_config") or config
        progress = state.get("progress") or {}
        choices = self._all_choices()
        reverse = {uri: label for label, uri in choices.items()}
        payload["playlist_label"] = reverse.get(draft.get("playlist_uri", ""), EMPTY_PLAYLIST)
        payload["resume_label"] = next((label for label, key in RESUME_OPTIONS.items() if key == draft.get("resume")), next(iter(RESUME_OPTIONS)))
        payload["manual_time_label"] = next((label for label, key in MANUAL_TIME_OPTIONS.items()
                                             if key == draft.get("manual_time_mode", "separate")), next(iter(MANUAL_TIME_OPTIONS)))
        payload["status_label"] = str(state.get("error") or state.get("status") or "Ready")[:250]
        payload["current_label"] = str(progress.get("track_name") or "No track started")[:250]
        total = int(progress.get("track_count") or 0)
        if progress.get("completed"):
            progress_label = "All playlist rounds completed"
        elif not total:
            progress_label = "No playback progress yet"
        else:
            progress_label = (f"Track {int(progress.get('track_index') or 0)+1}/{total} | "
                              f"Play {int(progress.get('repeat_index') or 0)+1}/{session_config.get('track_repeats',1)} | "
                              f"Round {int(progress.get('round_index') or 0)+1}/{session_config.get('group_rounds',1)} | "
                              f"{int(progress.get('position') or 0)}s")
        payload["progress_label"] = progress_label[:250]
        payload["next_run_label"] = str(state.get("next_run") or "Not scheduled")
        if state.get("dirty"):
            payload["save_label"] = "Unsaved changes"
        elif state.get("session_config") and session_config != config:
            payload["save_label"] = "Saved for the next session"
        else:
            payload["save_label"] = "Saved"
        payload["message_label"] = self._messages.get(state["id"], "Ready. Select a playlist and save your plan.")
        # Presentation metadata is additive; existing English fields, enums,
        # actions and persisted engine state keep their original values.
        payload["status_message"] = describe_message(state.get("status") or "Ready")
        payload["error_message"] = describe_message(state.get("error"))
        payload["message"] = describe_message(payload["message_label"])
        payload["playlist_change_label"] = "Yes" if draft.get("playlist_uri", "") != config.get("playlist_uri", "") else "No"
        payload["playlist_options"] = [{"label": label, "uri": uri} for label, uri in choices.items()]
        player_id = self._state_player_id(state)
        payload["player"] = copy.deepcopy(self._players.get(player_id) or state.get("player") or {
            "player_id": player_id, "available": False, "volume_level": None, "muted": False,
        })
        payload["player_options"] = copy.deepcopy(self._player_options)
        payload["last_result"] = copy.deepcopy(self._last_results.get(state["id"], {
            "request_id": "", "ok": True, "error": "",
        }))
        # HA may coalesce rapid retained state updates. Keep a small acknowledgement
        # window so independent volume and save actions cannot hide each other's result.
        payload["recent_results"] = [copy.deepcopy(result) for _, result in
                                      list(self._request_history.get(state["id"], {}).values())[-16:]]
        for result in [payload["last_result"], *payload["recent_results"]]:
            result["error_message"] = describe_message(result.get("error"))
        payload.setdefault("playback_state", "Completed" if progress.get("completed") else state.get("status", "Ready"))
        payload.setdefault("actions", {"Playing": ["pause", "skip_today"], "Paused": ["play", "skip_today"],
                                       "Skipped today": ["undo_skip"], "Session ended": ["play"],
                                       "Ready": ["play"]}.get(payload["playback_state"], []))
        return payload

    def _state_player_id(self, state: dict[str, Any]) -> str:
        # The engine resolves whether a same-day session remains resumable. Its
        # exposed player identity is authoritative, including after saved edits.
        player_id = (state.get("player") or {}).get("player_id")
        if player_id:
            return player_id
        return (state.get("session_config") or state.get("config") or {}).get(
            "player_id", self.engine.player_id)

    def _cache_player(self, player: dict[str, Any]) -> None:
        player_id = player.get("player_id")
        if player_id:
            self._players[player_id] = copy.deepcopy(player)

    async def _refresh_player_states(self) -> None:
        representatives = {}
        for state in self.engine.states():
            representatives.setdefault(self._state_player_id(state), state["id"])

        async def refresh(player_id, plan_id):
            try:
                player = await asyncio.wait_for(self.engine.player_state(plan_id=plan_id), timeout=5)
                # A plan can be edited while a read is pending. Cache by the ID
                # actually returned, never by a now-stale representative plan.
                self._cache_player(player)
            except Exception:
                self._players[player_id] = {"volume_level": None, "muted": False,
                    **self._players.get(player_id, {}), "player_id": player_id, "available": False}

        # One unavailable output cannot serialize three five-second waits or
        # prevent a different device's available state from being refreshed.
        await asyncio.gather(*(refresh(player_id, plan_id)
                               for player_id, plan_id in representatives.items()))

    async def _publish_loop(self) -> None:
        while True:
            try:
                if self._connected:
                    await self._refresh_player_states()
                    states = self.engine.states()
                    signature = (tuple((s["id"], s.get("config", {}).get("name")) for s in states),
                                 tuple(self._all_choices().items()))
                    if signature != self._discovery_signature:
                        self._rediscover = True
                    if self._rediscover:
                        for topic, data in self.discovery().items():
                            self._client.publish(topic, json.dumps(data, ensure_ascii=False), qos=1, retain=True)
                        self._rediscover = False
                        self._discovery_signature = signature
                    for state in states:
                        encoded = json.dumps(self.state_payload(state), ensure_ascii=False, sort_keys=True)
                        if self._last_states.get(state["id"]) != encoded:
                            self._client.publish(f"{self.prefix}/{state['id']}/state", encoded, qos=1, retain=True)
                            self._last_states[state["id"]] = encoded
                    self._client.publish(self.availability_topic, "online", qos=1, retain=True)
            except Exception as error:
                log_event("mqtt.publish_failed", level="WARNING", source="mqtt", error_type=type(error).__name__,
                          throttle_key="mqtt:publish_failed", throttle_seconds=30)
            await asyncio.sleep(1)

    async def close(self) -> None:
        self._closed = True
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        if self._client:
            if self._connected:
                info = self._client.publish(self.availability_topic, "offline", qos=1, retain=True)
                with suppress(Exception):
                    await asyncio.to_thread(info.wait_for_publish, 2)
            self._client.disconnect()
            await asyncio.to_thread(self._client.loop_stop)
        self._connected = False
