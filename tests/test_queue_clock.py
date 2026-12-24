"""Two different wall clocks must not create or consume listening time."""
from email.utils import formatdate
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from listening.engine import Engine
from listening.ma import MusicAssistant, _local_sample_time
from listening.store import Store
from test_adapter_logging import Response, Session
from test_engine import FakeMA


class QueueClockTests(unittest.IsolatedAsyncioTestCase):
    async def replay(self, skew, date=True):
        # Replay the 30 s Windows observation. MA's clock trailed wood-pc by
        # 4.4 s. Its first 0.25 s sample was treated as 4.7 s, then rejected.
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "db")
            try:
                now = 0.0
                ma = FakeMA()
                ma.playlists["library://playlist/1"] = [
                    dict(name="Garden", duration=30, uri="library://track/1")]
                session = Session(None)
                ma.queue = MusicAssistant("http://test", "test", session).queue
                engine = Engine(store, ma, "speaker", monotonic=lambda: now)
                cfg = engine.get_plan("plan_3")["config"]
                cfg.update(playlist_uri="library://playlist/1", announcements=False)
                await engine.save_plan("plan_3", config=cfg)

                def sample():
                    session.response = Response(json.dumps({"message_id": "test", "result": ma.current}))
                    session.response.headers = {"Date": formatdate(1700000000 + now, usegmt=True)} if date else {}

                sample()
                with patch("listening.engine.time.time", side_effect=lambda: 1700000000 + now + skew):
                    await engine.command("plan_3", "play")
                    positions = []
                    for now in (.391, 1.4, 8.4, 19.4, 27.029, 28.4, 29.4):
                        ma.select(0, elapsed=now-.14)
                        ma.current["elapsed_time_last_updated"] = 1700000000 + now - .05
                        sample()
                        await engine.tick()
                        positions.append(engine.get_plan("plan_3")["progress"]["position"])
                    now = 31.0
                    ma.select(0, elapsed=0, state="idle", ended=True)
                    sample()
                    await engine.tick()
                self.assertTrue(engine.get_plan("plan_3")["progress"]["completed"])
                day = engine.get_plan("plan_3")["daily"]["listening_seconds"]
                self.assertAlmostEqual(day["manual"], 30, places=3)
                self.assertEqual(day["scheduled"], 0)
                self.assertEqual(engine.listening_history()["days"][-1]["manual"], 30)
                for pos, wall in zip(positions, (.391, 1.4, 8.4, 19.4, 27.029, 28.4, 29.4)):
                    self.assertAlmostEqual(pos, wall, delta=.25)
            finally:
                store.close()

    def test_old_samples_keep_their_age_on_different_hosts(self):
        date = formatdate(1700000000, usegmt=True)
        with patch("listening.ma.time.time", return_value=1700000005.0):
            self.assertEqual(_local_sample_time(1699999997.5, date), 1700000002.5)
            self.assertEqual(_local_sample_time(1700000000.5, date), 1700000005.0)
        with patch("listening.ma.time.time", return_value=1700000000.9):
            self.assertEqual(_local_sample_time(1700000000.1, date), 1700000000.1)

    def test_malformed_clock_cannot_add_credit(self):
        date = formatdate(1700000000, usegmt=True)
        for stamp in (None, "bad", "nan", "inf", -1):
            self.assertIsNone(_local_sample_time(stamp, date))
        self.assertIsNone(_local_sample_time(1700000000, "not a date"))

    async def test_server_ahead_of_ma(self):
        await self.replay(4.4)

    async def test_server_behind_ma(self):
        await self.replay(-6.5)

    async def test_missing_date_does_not_invent_time(self):
        await self.replay(4.4, date=False)
