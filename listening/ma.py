"""Music Assistant 2.x REST adapter. No credentials are included in exceptions."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from email.utils import parsedate_to_datetime
import json
import math
import re
import time
from typing import TYPE_CHECKING
import uuid

if TYPE_CHECKING:
    import aiohttp


from .media_uri import split_uri
from .playback import PlaybackError as MAError
from .host_speaker import has_host_output, queue_owner, read_binding
from .messages import describe_message, host_speaker_name
from .eventlog import get_log_context, log_context, log_event, record_ma_timing


_QUERY_COMMANDS = frozenset({
    "music/playlists/library_items", "music/playlists/playlist_tracks", "music/playlists/get",
    "music/albums/get", "music/audiobooks/get", "music/tracks/get", "players/get", "players/all", "player_queues/get", "player_queues/items",
    "music/tracks/library_items", "providers", "tasks/get", "tasks/list",
})


def _logged_command(command):
    return command if isinstance(command, str) and len(command) <= 128 and re.fullmatch(r"[a-z][a-z0-9_]*(?:/[a-z][a-z0-9_]*){0,5}", command) else "invalid_command"


_END_CUE_STOP_TIMEOUT = 5.0


def _local_sample_time(reported, date):
    """Map MA's sample to our clock without adding the hosts' clock difference.

    HTTP Date is truncated to seconds. Use the lower bound on the sample's
    age, so a fresh reading never gets an extra second of playback credit.
    """
    if not reported or not date:
        return None
    try:
        stamp = parsedate_to_datetime(date)
        if stamp.tzinfo is None:
            return None
        sample = float(reported)
        if not math.isfinite(sample) or sample <= 0:
            return None
        server_second = stamp.timestamp()
        received = time.time()
        # Preserve subsecond precision for same-clock queues, particularly
        # when checking whether a report predates a seek.
        if server_second <= received < server_second + 1:
            return sample
        age = max(0.0, server_second - sample)
    except (ValueError, TypeError, OverflowError, OSError):
        return None
    return received - age


class MusicAssistant:
    def __init__(self, base_url: str, token: str, session: aiohttp.ClientSession, *, announcement_base_url=None):
        self.base_url = base_url.rstrip("/")
        self.announcement_base_url = announcement_base_url
        self.playlist_track_views = None
        self.host_speaker_file = None
        self._host_probes = {}
        self._token = token
        self.session = session

    async def open_receiver_transport(self, client_id=None):
        """Authenticate a browser relay at MA's web endpoint, never in a URL.

        MA 2.10.9 answers ``auth_ok`` before any Sendspin protocol frames. Fail
        closed on other versions/endpoints rather than falling back to the
        unauthenticated LAN port. The returned socket is owned by the caller.
        """
        from urllib.parse import urlsplit, urlunsplit
        import aiohttp

        parsed = urlsplit(self.base_url)
        target = urlunsplit(("wss" if parsed.scheme == "https" else "ws",
                            parsed.netloc, parsed.path.rstrip("/") + "/sendspin", "", ""))
        socket = None
        try:
            socket = await self.session.ws_connect(target, heartbeat=20,
                                                  max_msg_size=2**20)
            message = {"type": "auth", "token": self._token}
            if client_id:
                message["client_id"] = client_id
            await socket.send_json(message)
            answer = await socket.receive(timeout=10)
            if (answer.type != aiohttp.WSMsgType.TEXT
                    or json.loads(answer.data).get("type") != "auth_ok"):
                raise MAError("Music Assistant did not authorize the local receiver.")
            return socket
        except asyncio.CancelledError:
            if socket is not None:
                with suppress(Exception):
                    await socket.close()
            raise
        except Exception:
            if socket is not None:
                with suppress(Exception):
                    await socket.close()
            raise MAError("Cannot open Music Assistant's authenticated receiver connection.") from None

    async def call(self, command, args=None):
        import aiohttp

        payload = {"message_id": uuid.uuid4().hex, "command": command, "args": args or {}}
        label = _logged_command(command)
        mutation = not isinstance(command, str) or command not in _QUERY_COMMANDS
        level = "DEBUG"
        started = time.monotonic()
        outcome, category, http_status, error_code, error_type = "succeeded", None, None, None, None

        def unwrap(value):
            nonlocal category, error_code
            if isinstance(value, dict) and value.get("error_code"):
                category = "backend_error"
                code = value["error_code"]
                if type(code) is int:
                    error_code = code
                elif (isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", code)
                      and self._token not in code):
                    error_code = code
                else:
                    error_code = "unrecognized"
            return self._unwrap(value)

        with log_context(ma_message_id=payload["message_id"]):
            log_event("ma.request", level=level, command=label, mutation=mutation)
            try:
                try:
                    async with self.session.post(
                        self.base_url + "/api", json=payload,
                        headers={"Authorization": "Bearer " + self._token},
                        timeout=aiohttp.ClientTimeout(total=60),
                    ) as response:
                        http_status = response.status
                        if response.status in (401, 403):
                            category = "access_denied"
                            error = MAError("Music Assistant access was denied. Check the server token.")
                            error.category = category
                            raise error
                        if response.status >= 400:
                            category = "http_error"
                            error = MAError(f"Music Assistant rejected {command} (HTTP {response.status}).")
                            if command == "music/tracks/get" and http_status in (400, 404, 422):
                                error.category = "track_unreadable"
                            raise error
                        raw = await response.text()
                except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                    category = "timeout" if isinstance(exc, asyncio.TimeoutError) else "connection_error"
                    error_type = type(exc).__name__
                    raise MAError("Cannot connect to Music Assistant. Check the NAS connection.") from exc
                if not raw.strip():
                    return None
                try:
                    result = json.loads(raw)
                except json.JSONDecodeError:
                    # MA streams async-generator commands as newline-delimited results.
                    try:
                        chunks = [json.loads(line) for line in raw.splitlines() if line.strip()]
                    except json.JSONDecodeError as exc:
                        category = "invalid_response"
                        raise MAError("Music Assistant returned an invalid response.") from exc
                    result = []
                    for chunk in chunks:
                        chunk = unwrap(chunk)
                        result.extend(chunk if isinstance(chunk, list) else [chunk])
                    return result
                result = unwrap(result)
                if command == "player_queues/get" and isinstance(result, dict):
                    # Keep the original MA timestamp for diagnostics. Do not
                    # reuse another request's clock (concurrent players).
                    result["local_sample_time"] = _local_sample_time(
                        result.get("elapsed_time_last_updated"), response.headers.get("Date"))
                return result
            except asyncio.CancelledError:
                outcome, category = "cancelled", "cancelled"
                raise
            except Exception as exc:
                outcome = "failed"
                category = category or "unexpected_error"
                error_type = error_type or type(exc).__name__
                raise
            finally:
                fields = {"command": label, "mutation": mutation, "outcome": outcome,
                          "elapsed_ms": round((time.monotonic()-started)*1000, 3)}
                if http_status is not None:
                    fields["http_status"] = http_status
                if category:
                    fields["category"] = category
                if error_code is not None:
                    fields["error_code"] = error_code
                if error_type:
                    fields["error_type"] = error_type
                context = get_log_context()
                record_ma_timing(label, started, fields["elapsed_ms"], outcome)
                foreground = bool(context.get("request_id")) and not context.get("background_poll")
                throttle = outcome == "failed" and not foreground
                log_event("ma.result", level="WARNING" if outcome == "failed" else level,
                          throttle_key=("ma:" + label + ":" + str(category) + ":" + str(http_status) + ":" + str(error_code)) if throttle else None,
                          throttle_seconds=30 if throttle else 0, **fields)

    @staticmethod
    def _unwrap(result):
        if isinstance(result, dict) and result.get("error_code"):
            raise MAError("Music Assistant could not complete the requested operation.")
        if isinstance(result, dict) and "result" in result and "message_id" in result:
            return result["result"]
        return result

    async def announce(self, player_id, language, cue):
        if not self.announcement_base_url:
            raise MAError("The announcement audio URL is not configured.")
        player = await self.player(player_id)
        if player.get("volume_muted") or player.get("muted") or not player.get("available", True):
            return
        if cue == "end":
            # MA restores the pre-announcement playback state. A pause command
            # can return before the output has actually changed to paused.
            async with asyncio.timeout(_END_CUE_STOP_TIMEOUT):
                while True:
                    queue = await self.queue(player_id)
                    player = await self.player(player_id)
                    if player.get("volume_muted") or player.get("muted") or not player.get("available", True):
                        return
                    stopped = ("paused", "idle")
                    if (isinstance(queue, dict) and queue.get("available", True)
                            and queue.get("state") in stopped
                            and player.get("playback_state", player.get("state")) in stopped):
                        break
                    await asyncio.sleep(0.2)
        args = {"player_id": player_id, "pre_announce": False,
                "url": f"{self.announcement_base_url}/static/announcements/{language}-{cue}.mp3"}
        level = player.get("volume_level")
        if isinstance(level, (int, float)) and 0 <= level <= 100:
            args["volume_level"] = round(level)
        await self.call("players/cmd/play_announcement", args)

    async def connectivity(self):
        """Read-only, bounded probe. Callback configuration is not evidence of a fetch."""
        result = {"announcements": "configured" if self.announcement_base_url else "unreachable"}
        try:
            async with asyncio.timeout(5):
                page = await self.call("music/playlists/library_items", {"limit": 1})
                if isinstance(page, dict):
                    page = page.get("items")
                if not isinstance(page, list):
                    raise MAError("Unexpected playlist response")
                result["has_playlists"] = bool(page)
                players = await self.players()
                result["online_outputs"] = sum(row["available"] and row["enabled"] for row in players)
        except TimeoutError:
            return dict(result, ma="timeout")
        except MAError as error:
            denied = getattr(error, "category", None) == "access_denied"
            return dict(result, ma="access_denied" if denied else "unavailable")
        return dict(result, ma="connected")

    async def catalog(self):
        results = []
        for offset in range(0, 10000, 250):
            page = await self.call("music/playlists/library_items", {"limit": 250, "offset": offset})
            if isinstance(page, dict):
                page = page.get("items", [])
            if not isinstance(page, list):
                raise MAError("Music Assistant returned an invalid playlist list.")
            for playlist in page:
                if playlist.get("uri"):
                    results.append({
                        "uri": playlist["uri"], "name": playlist.get("name", "Untitled playlist"),
                        "item_id": str(playlist.get("item_id", "")),
                        "provider": playlist.get("provider", "library"),
                    })
            if len(page) < 250:
                break
        return results

    async def playlist_tracks(self, uri):
        provider, item_id = split_uri(uri)
        tracks = await self.call("music/playlists/playlist_tracks", {
            "item_id": item_id, "provider_instance_id_or_domain": provider,
            "force_refresh": True, "allow_dynamic_tracks": False,
        })
        if not isinstance(tracks, list):
            raise MAError("Music Assistant returned an invalid playlist.")
        if len(tracks) > 2000:
            raise MAError("This playlist exceeds the 2,000-track limit. Split it into smaller playlists.")
        if any(track.get("media_type", "track") != "track" for track in tracks):
            raise MAError("Listening plans currently support playlists containing audio tracks.")
        if self.playlist_track_views:
            tracks = await asyncio.to_thread(self.playlist_track_views, tracks)
        result = []
        for track in tracks:
            if track.get("uri"):
                result.append({"uri": track["uri"], "name": track.get("name", "Untitled track"),
                               "duration": track.get("duration") or 0})
                if getattr(self, "audio_engine", False) and track.get("tags_uri"):
                    result[-1]["audio_uri"] = track["tags_uri"]
        return result

    async def queue(self, queue_id):
        return await self.call("player_queues/get", {"queue_id": queue_id})

    async def queue_items(self, queue_id):
        return await self.call("player_queues/items", {"queue_id": queue_id, "limit": 1000, "offset": 0})

    async def player(self, player_id):
        """Read the actual output device without changing playback or volume."""
        result = await self.call("players/get", {"player_id": player_id})
        if not isinstance(result, dict):
            raise MAError("Music Assistant returned an invalid player state.")
        return result

    async def _probe_host(self, identity):
        task = self._host_probes.get(identity)
        if task is None or task.done():
            task = asyncio.create_task(asyncio.to_thread(has_host_output, self.host_speaker_file, identity))
            self._host_probes[identity] = task
        return await asyncio.shield(task)

    async def players(self):
        """List registered outputs without starting discovery, playback or volume changes."""
        result = await self.call("players/all", {"return_unavailable": True, "return_disabled": True})
        if not isinstance(result, list) or any(not isinstance(row, dict) for row in result):
            raise MAError("Music Assistant returned an invalid output device list.")
        protocols = {"sendspin": "Sendspin", "airplay": "AirPlay", "chromecast": "Google Cast",
                     "dlna": "DLNA", "sonos": "Sonos", "universal_player": "Network player",
                     "squeezelite": "Squeezelite", "snapcast": "Snapcast"}
        binding = await asyncio.to_thread(read_binding, self.host_speaker_file) if self.host_speaker_file else None
        local_id = queue_owner(result, binding["client_id"]) if binding else None
        devices = {}
        for row in result:
            player_id = row.get("player_id")
            if not isinstance(player_id, str) or not player_id.strip():
                continue
            provider = str(row.get("provider") or "").split("--", 1)[0]
            protocol = protocols.get(provider, "Music Assistant")
            if provider == "universal_player":
                routes = [route for route in (row.get("output_protocols") or [])
                          if isinstance(route, dict) and route.get("protocol_domain") in protocols]
                available = [route for route in routes if route.get("available")] or routes
                direct = [route for route in available if not route.get("derived_from")] or available
                labels = sorted({protocols[route["protocol_domain"]] for route in direct})
                if labels:
                    protocol = " / ".join(labels)
            devices[player_id] = {
                "player_id": player_id,
                "name": str(row.get("display_name") or row.get("name") or "Unnamed device"),
                "protocol": protocol,
                "available": bool(row.get("available", False)),
                "enabled": bool(row.get("enabled", True)),
            }
            # Translate application fallbacks, never actual user device names.
            if not (row.get("display_name") or row.get("name")):
                devices[player_id]["name_message"] = describe_message("Unnamed device")
            if protocol == "Network player":
                devices[player_id]["protocol_message"] = describe_message("Network player")
        if binding:
            saved_id = binding.get("player_id")
            # Keep the last verified queue as a disabled placeholder if MA drops
            # the entire row on disconnect. Never use a name to identify a queue.
            host_id = local_id or (saved_id if isinstance(saved_id, str) else None)
            if host_id:
                host = devices.setdefault(host_id, {"player_id": host_id, "enabled": True, "available": False})
                ready = bool(local_id and host["available"] and host["enabled"]
                             and await self._probe_host(binding["client_id"]))
                label = host_speaker_name(binding["name"])
                host.pop("protocol_message", None)
                host.update(name=label["fallback"], name_message=label, protocol="", available=ready,
                            host_output_unavailable=not ready)
                if host_id != binding["client_id"]:
                    devices.pop(binding["client_id"], None)
        return sorted(devices.values(), key=lambda row: (row["name"].casefold(), row["player_id"]))

    async def set_volume(self, player_id, value):
        """Set live device volume; this is deliberately independent of plans."""
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError("Volume must be a whole number from 0 to 100.")
        return await self.call("players/cmd/volume_set", {
            "player_id": player_id, "volume_level": value,
        })

    async def seek(self, queue_id, position):
        """MA 2.10 uses `position`; seeking restarts a stream, so playing only."""
        if type(position) is not int or position < 0:
            raise ValueError("Track position must be a non-negative whole number of seconds.")
        return await self.call("player_queues/seek", {"queue_id": queue_id, "position": position})
