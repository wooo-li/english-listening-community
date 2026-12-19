"""Fixture shared by the pinned maintenance interpreter and the current tests.

Only the simulated player from the matching checkout is used. No sockets,
device discovery, real credentials, listening runner or installed services.
"""
import asyncio
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

from listening.auth import CSRF_HEADER
from listening.engine import Engine
from listening.local_auth import LocalAuth
from listening.password_reset import issue_code
from listening.store import Store
from test_engine import FakeMA

BASE = "http://127.0.0.1:50123"
NOW = datetime(2026, 12, 17, 12, tzinfo=ZoneInfo("Asia/Singapore"))
PAST = "plan_" + "a" * 32
DB = "listening.sqlite3"


async def authenticate(store, password, *, setup=False, base=BASE):
    auth = LocalAuth(store, base)

    async def chunks(_size):
        yield json.dumps(dict(username="Household", password=password)).encode()

    request = SimpleNamespace(headers={"Origin": base, "X-Requested-With": CSRF_HEADER},
                              remote="127.0.0.1", method="POST", content_length=None,
                              content_type="application/json", content=SimpleNamespace(iter_chunked=chunks))
    response = await (auth.setup if setup else auth.login)(request)
    return response.status


async def populate(root, password):
    import listening
    if listening.__version__ != "3.0.12" or Path(listening.__file__).resolve().parent.parent != Path.cwd():
        raise RuntimeError("Expected the published maintenance checkout")
    data, audio = root / "data", root / "audio"
    audio.mkdir()
    data.mkdir()
    (audio / "故事.mp3").write_bytes(b"fixture")
    (root / "settings.json").write_text(json.dumps(dict(ma_host_url="http://ma.example:8095")))
    (data / "config.json").write_text(json.dumps(dict(auth_mode="local", provider_id="builtin",
        ma_url="http://ma.example:8095", ma_token="fixture", public_url=BASE, timezone=NOW.tzinfo.key)))
    (data / "host-speaker.json").write_text(json.dumps(dict(client_id="speaker", name="Desk")))
    with closing(Store(data / DB)) as store:
        if await authenticate(store, password, setup=True) != 201:
            raise RuntimeError("Fixture registration failed")
        issue_code(store)
        player = FakeMA()
        player.players = AsyncMock(return_value=[{"player_id": "speaker", "available": True}])
        elapsed = 0
        engine = Engine(store, player, "speaker", timezone=NOW.tzinfo.key, now=lambda: NOW,
                        monotonic=lambda: 100 + elapsed, plan_management=True)
        cfg = engine.get_plan("plan_3")["config"]
        cfg.update(name="Tree House", playlist_uri="library://playlist/1", enabled=True,
                   cover_illustration=13, group_rounds=3, announcement_language="zh")
        cfg["days"]["thu"].update(start="17:00", minutes=45)
        await engine.save_plan("plan_3", config=cfg)
        await engine.create_plan(PAST, dict(cfg, name="Archived", enabled=False))
        await engine.cancel_plan(PAST, engine.get_plan(PAST)["revision"])
        await engine.command("plan_3", "play")
        elapsed = 7
        player.select(0, elapsed=elapsed)
        await engine.tick()
        await engine.command("plan_3", "pause")
        await engine.update_draft("plan_3", "name", "Unfinished edit")
        with store.write_transaction() as db:
            db.execute("INSERT INTO listening_history VALUES(?,?,?,?)", ("2026-12-16", PAST, 90.5, 8.25))


if __name__ == "__main__":
    asyncio.run(populate(Path(sys.argv[1]), sys.stdin.read()))
