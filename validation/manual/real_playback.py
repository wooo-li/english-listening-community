#!/usr/bin/env python3
"""Opt-in Chrome/MA playback checks with isolated SQLite fixtures.

No MQTT bridge is created. Production plans are read-only; the selected Chrome
queue and temporary volume are the only shared runtime resources this test uses.
"""
from __future__ import annotations
import argparse
import asyncio
from contextlib import asynccontextmanager
import copy
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import uuid

# File execution in a checkout and stdin execution inside an installed container
# both work, without knowing any operator's checkout or container install path.
if len(Path(__file__).resolve().parents) > 2:
    checkout = Path(__file__).resolve().parents[2]
    if (checkout / "listening").is_dir():
        sys.path.insert(0, str(checkout))

from listening.config import Config
import listening.engine as engine_module
from listening.engine import DAYS, Engine
from listening.ma import MusicAssistant
from listening.store import Store


def require(value, message):
    if not value:
        raise AssertionError(message)


def production_snapshot(config):
    path = config.data_dir / "listening.sqlite3"
    require(path.is_file(), "Start the service once so its production database exists before this manual verification.")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        values = {key: json.loads(value) for key, value in connection.execute("SELECT key,value FROM state")}
    finally:
        connection.close()
    require(not values.get("engine:active"), "A production session is active; playback verification stopped.")
    plans = {key: value for key, value in values.items() if key.startswith("plan:")}
    for plan in plans.values():
        require(not plan["progress"].get("was_running") and
                (plan.get("session") or {}).get("status") != "playing", "A production plan is playing.")
    return plans


class RecordingMA(MusicAssistant):
    def __init__(self, *args, player_id):
        super().__init__(*args)
        self.player_id = player_id
        self.calls = []
        self.starts = []
        self.last_queue = None
        self.test_item_ids = set()

    async def call(self, command, args=None):
        args = args or {}
        if command.startswith("player_queues/") and args.get("queue_id"):
            require(args["queue_id"] == self.player_id, "A queue command targeted a different player.")
        if command.startswith("players/cmd/"):
            require(args.get("player_id") == self.player_id, "A player command targeted a different player.")
        self.calls.append(command)
        if command == "player_queues/play_index":
            self.starts.append({"index": args["index"], "seek_position": args.get("seek_position", 0)})
        result = await super().call(command, args)
        if command == "player_queues/items" and isinstance(result, list):
            self.test_item_ids.update(item.get("queue_item_id") for item in result)
        return result

    async def queue(self, queue_id):
        result = await super().queue(queue_id)
        self.last_queue = copy.deepcopy(result)
        return result


class AccountingEngine(Engine):
    def __init__(self, *args, **kwargs):
        self.charges = []
        super().__init__(*args, **kwargs)

    def _account(self, state, active, queue, index, *, ended=False):
        before = float(state["session"]["remaining_seconds"])
        super()._account(state, active, queue, index, ended=ended)
        amount = before - float(state["session"]["remaining_seconds"])
        if amount > 0:
            entry = active["entries"][index]
            self.charges.append({"seconds": amount, "track_index": entry["track_index"],
                                 "repeat_index": entry["repeat_index"], "ended": ended})


def diagnostics(engine, ma):
    public = engine.get_plan("plan_1")
    queue = ma.last_queue or {}
    active = engine._active or {}
    progress = public["progress"]
    return {"at_monotonic": time.monotonic(), "playback_state": public["playback_state"],
        "status": public["status"], "error": public["error"],
        "track_index": progress["track_index"], "repeat_index": progress["repeat_index"],
        "round_index": progress["round_index"], "completed": progress["completed"],
        "position": progress["position"], "session_status": (public.get("session") or {}).get("status"),
        "remaining_seconds": (public.get("session") or {}).get("remaining_seconds"),
        "queue": {**{key: queue.get(key) for key in ("state", "available", "current_index", "elapsed_time",
                     "elapsed_time_last_updated", "resume_pos", "ended")},
                  "item_id": (queue.get("current_item") or {}).get("queue_item_id")},
        "active": None if not active else {key: active.get(key) for key in
             ("index", "last_position", "account_index", "account_position", "account_credit", "seek_pending")}}


class Verification:
    def __init__(self, config, ma, args, tracks, report):
        self.config, self.ma, self.args, self.tracks, self.report = config, ma, args, tracks, report
        self.player_id = args.player_id or config.player_id

    async def queue_idle(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            queue = await self.ma.queue(self.player_id)
            require(queue.get("available", True), "The Chrome queue is unavailable.")
            if queue.get("state") in ("idle", "paused"):
                return
            await asyncio.sleep(.2)
        raise AssertionError("The Chrome queue did not become idle after pausing.")

    @asynccontextmanager
    async def fixture(self, label, *, repeats=2, rounds=2, scheduled=False):
        production_snapshot(self.config)
        queue = await self.ma.queue(self.player_id)
        require(queue.get("state") in ("idle", "paused"), "The selected queue is already playing.")
        case = {"scenario": label, "pass": False, "events": []}
        self.report["cases"].append(case)
        start_index = len(self.ma.starts)
        with tempfile.TemporaryDirectory(prefix="listening-verification-") as directory:
            store = Store(Path(directory) / "isolated.sqlite3")
            engine = AccountingEngine(store, self.ma, self.player_id, timezone=self.config.timezone)
            try:
                settings = engine.get_plan("plan_1")["config"]
                settings.update(name="Playback verification fixture", enabled=scheduled,
                    playlist_uri=self.args.playlist_uri, track_repeats=repeats, group_rounds=rounds,
                    resume="position", manual_time_mode="separate")
                minutes = max(5, math.ceil(sum(t["duration"] for t in self.tracks) * repeats * rounds / 60) + 1)
                for day in settings["days"].values():
                    day.update(enabled=False, minutes=minutes)
                if scheduled:
                    today = DAYS[engine._now().weekday()]
                    settings["days"][today].update(enabled=True, start=engine._now().strftime("%H:%M"))
                await engine.save_plan("plan_1", config=settings)
                await engine.player_state()
                yield engine, case
                case["pass"] = True
            except Exception as error:
                case["failure"] = diagnostics(engine, self.ma)
                case["error_type"] = type(error).__name__
                if isinstance(error, (AssertionError, ValueError)):
                    case["reason"] = str(error)
                raise
            finally:
                case["charges"] = engine.charges
                case["charge_seconds"] = round(sum(x["seconds"] for x in engine.charges), 6)
                case["play_index"] = self.ma.starts[start_index:]
                try:
                    await engine.close()
                finally:
                    store.close()
        await self.queue_idle()

    async def observe(self, engine, case):
        production_snapshot(self.config)
        await engine.tick()
        event = diagnostics(engine, self.ma)
        case["events"].append(event)
        return engine.get_plan("plan_1")

    async def until(self, engine, case, predicate, *, seconds=30, playing=True):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            public = await self.observe(engine, case)
            if predicate(public):
                return public
            if playing:
                require(engine._active is not None and public["session"]["status"] == "playing",
                        "Playback stopped before the expected condition.")
            await asyncio.sleep(.2)
        raise AssertionError("Timed out waiting for the expected playback state.")

    async def cycle(self):
        async with self.fixture("cycle") as (engine, case):
            await engine.command("plan_1", "play")
            observed = []
            expected = [(r, t, p) for r in range(2) for t in range(3) for p in range(2)]
            deadline = time.monotonic() + sum(t["duration"] for t in self.tracks) * 4 + 90
            while time.monotonic() < deadline:
                public = await self.observe(engine, case)
                progress = public["progress"]
                if progress["completed"]:
                    require(progress["round_index"] == 2, "The cycle did not finish exactly two rounds.")
                    break
                require(engine._active is not None, "The cycle stopped before completing.")
                occurrence = (progress["round_index"], progress["track_index"], progress["repeat_index"])
                if not observed or observed[-1] != occurrence:
                    observed.append(occurrence)
                await asyncio.sleep(.2)
            else:
                raise AssertionError("Timed out waiting for the complete cycle.")
            require(observed == expected, "The cycle skipped or duplicated an occurrence.")
            complete = engine.get_plan("plan_1")["progress"]
            starts = len(self.ma.starts)
            await engine.tick()
            await engine.command("plan_1", "play")
            require(engine.get_plan("plan_1")["progress"] == complete and len(self.ma.starts) == starts,
                    "Completed learning restarted or advanced a second time.")
            expected_audio = sum(track["duration"] for track in self.tracks) * 4
            actual = sum(item["seconds"] for item in engine.charges)
            require(expected_audio - 1 <= actual <= expected_audio + .75, "Cycle accounting differs from the fixture audio duration.")
            case.update(expected_occurrences=expected, observed_occurrences=observed,
                        expected_audio_seconds=expected_audio, tolerance_seconds=1)

    async def eof(self):
        duration = float(self.tracks[2]["duration"])
        safe = max(0, math.floor(duration - 1))
        tail = duration - safe
        for repeat in (0, 1):
            async with self.fixture("eof-repeat-" + str(repeat + 1), rounds=1) as (engine, case):
                state = engine._state("plan_1")
                date = engine._now().date().isoformat()
                state["progress"].update(snapshot=copy.deepcopy(self.tracks), track_index=2,
                    track_name=self.tracks[2]["name"], track_count=3, repeat_index=repeat, round_index=0,
                    position=duration, completed=False, was_running=False,
                    session_date=date, session_remaining=300.0)
                state["session"] = {"id": uuid.uuid4().hex, "kind": "manual", "date": date,
                    "status": "paused", "allocated_seconds": 300.0, "remaining_seconds": 300.0,
                    "shared": False, "config": copy.deepcopy(state["config"])}
                engine._save(state)
                start_count = len(self.ma.starts)
                await engine.command("plan_1", "play")
                public = engine.get_plan("plan_1")
                require(self.ma.starts[-1]["seek_position"] == safe, "Resume did not request a playable integer second.")
                require(public["progress"]["position"] == engine._active["last_position"] == engine._active["account_position"] == safe,
                        "Durable, playback and accounting anchors differ.")
                require(public["progress"]["repeat_index"] == repeat and not public["progress"]["completed"] and
                        public["session"]["remaining_seconds"] == 300, "Resume advanced or spent budget before listening.")
                observed = [repeat]
                def done(value):
                    progress = value["progress"]
                    if not progress["completed"] and observed[-1] != progress["repeat_index"]:
                        observed.append(progress["repeat_index"])
                    return progress["completed"]
                public = await self.until(engine, case, done, seconds=duration + tail + 30)
                require(observed == ([0, 1] if repeat == 0 else [1]), "EOF recovery skipped or duplicated a repeat.")
                require(public["progress"]["round_index"] == 1, "EOF recovery counted the final round incorrectly.")
                complete = public["progress"]
                await engine.tick(); await engine.command("plan_1", "play")
                require(engine.get_plan("plan_1")["progress"] == complete and len(self.ma.starts) == start_count + 1,
                        "EOF recovery restarted or completed more than once.")
                expected = tail + (duration if repeat == 0 else 0)
                charge = sum(item["seconds"] for item in engine.charges)
                require(expected - .75 <= charge <= expected + .1, "EOF recovery double-billed or missed the tail.")
                case.update(seed_position=duration, safe_start=safe, observed_repeats=observed,
                            expected_audio_seconds=expected, completion_count=1)

    async def controls(self):
        require(min(track["duration"] for track in self.tracks) >= 5,
                "The controls scenario requires clips at least five seconds long.")
        async with self.fixture("controls") as (engine, case):
            await engine.command("plan_1", "play")
            await self.until(engine, case, lambda p: p["progress"]["position"] >= 1)
            await engine.command("plan_1", "pause")
            await self.queue_idle()
            paused = engine.get_plan("plan_1")
            remaining = paused["session"]["remaining_seconds"]
            session_id = paused["session"]["id"]
            await asyncio.sleep(1.2)
            await self.observe(engine, case)
            require(engine.get_plan("plan_1")["session"]["remaining_seconds"] == remaining,
                    "Pause did not freeze the listening budget.")
            calls = len(self.ma.calls)
            target = min(2, math.floor(paused["seek"]["duration_seconds"] - 1))
            await engine.seek("plan_1", target, paused["seek"]["track_token"])
            public = engine.get_plan("plan_1")
            require(len(self.ma.calls) == calls and public["playback_state"] == "Paused" and
                    public["progress"]["position"] == target and public["session"]["remaining_seconds"] == remaining,
                    "Paused seek played audio or changed budget.")
            await engine.command("plan_1", "play")
            resumed = engine.get_plan("plan_1")
            require(resumed["session"]["id"] == session_id and resumed["session"]["remaining_seconds"] == remaining,
                    "Resume allocated a new budget or changed the session.")
            await self.until(engine, case, lambda p: p["progress"]["position"] >= target + .4)
            public = engine.get_plan("plan_1")
            seek_target = min(3, math.floor(public["seek"]["duration_seconds"] - 1))
            seek_calls = self.ma.calls.count("player_queues/seek")
            await engine.seek("plan_1", seek_target, public["seek"]["track_token"])
            await self.until(engine, case, lambda p: engine._active is not None and not engine._active.get("seek_pending"))
            require(self.ma.calls.count("player_queues/seek") == seek_calls + 1, "Playing seek was not issued exactly once.")
            await engine.command("plan_1", "skip_today")
            await self.queue_idle()
            skipped = engine.get_plan("plan_1")
            require(skipped["playback_state"] == "Skipped today" and skipped["actions"] == ["undo_skip"],
                    "Skip today exposed an invalid action set.")
            starts = len(self.ma.starts)
            budget = skipped["session"]["remaining_seconds"]
            await engine.command("plan_1", "undo_skip")
            await asyncio.sleep(.6)
            public = await self.observe(engine, case)
            require(public["playback_state"] == "Paused" and len(self.ma.starts) == starts and
                    public["session"]["remaining_seconds"] == budget and engine._active is None,
                    "Undo skip automatically resumed playback or changed budget.")
            case.update(pause_freezes_budget=True, resume_preserves_session=True,
                        paused_seek_has_no_ma_call=True, playing_seek_confirmed=True, undo_skip_does_not_play=True)

    async def budget(self):
        async with self.fixture("scheduled-five-second-budget", scheduled=True) as (engine, case):
            state = engine._state("plan_1")
            state["last_schedule"] = None
            state["daily"].update(initialized=True, target_seconds=5.0, played_seconds=0.0,
                remaining_seconds=5.0, scheduled_started=False, scheduled_pending=False)
            engine._save(state)
            # First tick executes the real scheduler; no play command is sent.
            public = await self.observe(engine, case)
            require(engine._active is not None and public["session"]["kind"] == "scheduled",
                    "The scheduler did not start the fixture automatically.")
            await self.until(engine, case, lambda p: engine._active is None and
                             p["session"]["status"] == "ended", seconds=30)
            await self.queue_idle()
            public = engine.get_plan("plan_1")
            require(abs(public["daily"]["played_seconds"] - 5) < .1 and
                    public["daily"]["remaining_seconds"] == 0 and
                    not public["progress"]["completed"], "Scheduled budget did not stop at its actual listening target.")
            case.update(fixture_target_seconds=5, automatic_start=True, automatic_stop=True,
                        note="A temporary initialized daily target, not a five-second user-configurable day duration.")


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-playback", action="store_true", help="Required: allow replacing the chosen Chrome queue")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--playlist-uri", required=True, help="MA playlist of exactly three short clips with known durations")
    parser.add_argument("--player-id", help="Default: the player_id in the private runtime configuration")
    parser.add_argument("--expect-player-name", default="Chrome", help="Required substring in the Chrome player's name")
    parser.add_argument("--report", type=Path, default=Path(tempfile.gettempdir()) / "listening-playback-report.json")
    parser.add_argument("--scenarios", default="all", help="Comma-separated cycle,controls,eof,budget, or all")
    args = parser.parse_args(argv)
    if not args.allow_playback:
        parser.error("Explicit --allow-playback is required; no network or playback operation was performed.")
    args.selected = ["cycle", "controls", "eof", "budget"] if args.scenarios == "all" else args.scenarios.split(",")
    if not args.selected or any(name not in ("cycle", "controls", "eof", "budget") for name in args.selected):
        parser.error("Use cycle,controls,eof,budget or all for --scenarios.")
    if not args.expect_player_name.strip():
        parser.error("--expect-player-name must not be empty.")
    args.report = args.report.expanduser().resolve()
    allowed = [Path(tempfile.gettempdir()).resolve(), Path("/tmp").resolve(),
               (Path.cwd() / "reports").resolve()]
    if not any(args.report.is_relative_to(directory) for directory in allowed):
        parser.error("Write --report under the temporary directory or this checkout's reports/ directory.")
    return args


def write_report(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".playback-report-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as output:
            json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


async def execute(args):
    import aiohttp
    logging.disable(logging.CRITICAL)
    report = {"pass": False, "cases": [], "production_plan_writes": 0,
              "production_config_writes": 0, "audio_audibility_verified": False}
    config = None
    baseline = None
    report_safe = False
    phase = "preflight"
    try:
        require(args.report.resolve() != args.config.resolve(), "The report cannot overwrite the runtime configuration.")
        # Only schema validation is needed when production mounts are read-only.
        config = Config.load(args.config, check_paths=False)
        for protected in (config.data_dir, config.audio_root):
            require(not args.report.resolve().is_relative_to(protected.resolve()),
                    "The report must be outside production data and audio directories.")
        report_safe = True
        baseline = production_snapshot(config)
        player_id = args.player_id or config.player_id
        report.update(engine_sha256=hashlib.sha256(Path(engine_module.__file__).read_bytes()).hexdigest(),
                      timezone=config.timezone, scenarios=args.selected)
        async with aiohttp.ClientSession(trust_env=False) as session:
            ma = RecordingMA(config.ma_url, config.ma_token, session, player_id=player_id)
            player = await ma.player(player_id)
            require(player.get("available"), "The selected player is unavailable.")
            name = player.get("name", "").casefold()
            require("chrome" in name and args.expect_player_name.casefold() in name,
                    "The selected output does not match the expected Chrome player.")
            require((await ma.queue(player_id)).get("state") in ("idle", "paused"), "The output is already playing.")
            tracks = await ma.playlist_tracks(args.playlist_uri)
            require(len(tracks) == 3 and all(type(t["duration"]) in (int, float) and
                    math.isfinite(t["duration"]) and 3 <= t["duration"] <= 60 for t in tracks),
                    "Use exactly three clips, each 3–60 seconds long, with known durations.")
            old_volume = player.get("volume_level")
            require(type(old_volume) is int and 0 <= old_volume <= 100, "The current output volume cannot be preserved safely.")
            try:
                await ma.set_volume(player_id, 15)
                runner = Verification(config, ma, args, tracks, report)
                for scenario in args.selected:
                    phase = scenario
                    await getattr(runner, scenario)()
                report["pass"] = True
            finally:
                phase_before_cleanup, phase = phase, "volume cleanup"
                current = await ma.player(player_id)
                current_queue = await ma.queue(player_id)
                our_queue = (current_queue.get("current_item") or {}).get("queue_item_id") in ma.test_item_ids
                if current.get("volume_level") == 15 and (our_queue or current_queue.get("state") in ("idle", "paused")):
                    await ma.set_volume(player_id, old_volume)
                    report["volume_restored"] = True
                else:
                    report["volume_restored"] = False
                    report["volume_restore_skipped_user_changed_it"] = True
                phase = phase_before_cleanup
    except Exception as error:
        report.update(failure_phase=phase, error_type=type(error).__name__)
        report["pass"] = False
        if isinstance(error, (AssertionError, ValueError)):
            report["reason"] = str(error)
    finally:
        if config is not None and baseline is not None:
            try:
                report["production_saved_state_unchanged"] = baseline == production_snapshot(config)
            except Exception:
                report["production_saved_state_unchanged"] = False
            report["pass"] = report["pass"] and report["production_saved_state_unchanged"]
            if not report["production_saved_state_unchanged"] and not report.get("failure_phase"):
                report.update(failure_phase="production state comparison",
                              reason="Production saved state changed while verification was running.")
        # Avoid secrets even in a validation exception or server-originated message.
        if config is not None:
            secrets = [config.ma_token, config.mqtt.get("password", "")]
            def redact(value):
                if isinstance(value, dict): return {key: redact(item) for key, item in value.items()}
                if isinstance(value, list): return [redact(item) for item in value]
                if isinstance(value, str):
                    for secret in secrets:
                        if secret: value = value.replace(secret, "[redacted]")
                return value
            report = redact(report)
        if report_safe:
            write_report(args.report, report)
    print(json.dumps({"pass": report["pass"], "cases": len(report["cases"]),
                      "report": str(args.report) if report_safe else None,
                      "failure_phase": report.get("failure_phase"),
                      "reason": report.get("reason"), "error_type": report.get("error_type")}))
    return 0 if report["pass"] else 1


def main(argv=None):
    return asyncio.run(execute(arguments(argv)))

if __name__ == "__main__":
    raise SystemExit(main())
