"""Empty private copies only. No host docker socket or household network."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import native_migration as move
from native_volumes import ParkedVolumes, identify, rehearse
from listening.store import Store


def fixture(platform):
    win = platform == "windows"
    project = "cuckoocue-windows" if win else "cuckoocue"
    return dict(
        Id="8"*64,
        Config=dict(Labels={"com.docker.compose.project": project,
                            "com.docker.compose.service": "listening-service"},
                    Env=["CC_DESKTOP=windows" if win else "CC_DESKTOP=1"]),
        HostConfig=dict(RestartPolicy=dict(Name="no"), NetworkMode="host" if not win else "nat",
                        PortBindings={"19098/tcp": [dict(HostIp="127.0.0.1", HostPort="49130")]}),
        State=dict(Status="exited", FinishedAt="before"),
        Mounts=[dict(Type="volume", Name=project+"_data", Destination="/data"),
                dict(Type="volume", Name=project+"_audio" if win else "cuckoocue-wizard-audio",
                     Destination="/media/english")])


class VolumeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(ParkedVolumes, "registry", return_value=self.root))
        self.original = self.root / "source"
        self.original.mkdir()
        self.dest = self.root / "new"
        db = Store(self.original / move.DB)
        db.set(move.ACCOUNT_KEY, dict(id="family"))
        db.set("plan:plan_3", dict(config=dict(enabled=False), progress=dict(position=31)))
        with db.write_transaction() as tx:
            tx.execute("INSERT INTO listening_history VALUES ('2026-12-01','plan_3',30,1)")
        db.close()
        move.write(self.original / "config.json", dict(auth_mode="local", provider_id="builtin",
                   ma_url="http://ma.example:8095", ma_token="fixture", host="0.0.0.0",
                   public_url="http://127.0.0.1:19098", timezone="Asia/Singapore"))
        move.write(self.original / move.BINDING, dict(client_id="speaker", name="Test"))

    def fake(self, *args):
        if args[0] == "inspect":
            return json.dumps([self.item])
        if args[0] == "ps":
            return self.item["Id"]
        if args[0] == "cp":
            if args[1].endswith(":/data/."):
                shutil.copytree(self.original, args[2], dirs_exist_ok=True)
            else:
                (Path(args[2]) / "track").write_bytes(b"fixture")
            return ""
        self.fail("Unexpected Docker command")

    def test_preflight_is_read_only_and_does_not_export_secrets(self):
        self.item = fixture("windows")
        source = ParkedVolumes("windows", self.item["Id"])
        with patch.object(source, "docker", side_effect=self.fake):
            report = move.inspect_volumes(source)
            self.assertEqual(report, dict(ready=True, plans=1, history_rows=1, media_files=1,
                                          timezone="Asia/Singapore", binding=True))
            self.assertFalse(self.dest.exists())
            self.item["State"]["Status"] = "running"
            with self.assertRaises(ValueError):
                move.inspect_volumes(source)

    def test_park_and_resume_only_verified_desktop(self):
        self.item = fixture("linux")
        state = self.item["State"]
        policy = self.item["HostConfig"]["RestartPolicy"]
        state["Status"], policy["Name"] = "running", "unless-stopped"
        source = ParkedVolumes("linux", self.item["Id"])
        def docker(*args):
            if args[0] == "update":
                policy["Name"] = args[1].split("=")[1]
            elif args[0] in ("stop", "start"):
                state["Status"] = "running" if args[0] == "start" else "exited"
            else:
                return self.fake(*args)
        with patch.object(source, "docker", side_effect=docker):
            source.park()
            source.park()
            self.assertEqual((state["Status"], policy["Name"]), ("exited", "no"))
            rehearse(source, self.dest)
            with self.assertRaises(ValueError):
                source.park(resume=True)
            rehearse(source, self.dest, rollback=True)
            source.park(resume=True)
            self.assertEqual((state["Status"], policy["Name"]), ("running", "unless-stopped"))

    def test_windows_account_history_and_rollback(self):
        self.run_copy("windows")
        self.assertEqual(move.read(self.dest / "config.json")["port"], 49130)
        with move.readonly(self.dest) as db:
            self.assertEqual(db.execute("SELECT scheduled FROM listening_history").fetchone()[0], 30)
        self.assertEqual(move.read(self.dest / move.BINDING)["client_id"], "speaker")
        self.assertEqual((self.dest / "audio/track").read_bytes(), b"fixture")
        rehearse(self.source, self.dest, rollback=True)
        self.assertFalse((self.dest / "config.json").exists())
        self.assertTrue((self.original / "config.json").exists())

    def run_copy(self, platform):
        self.item = fixture(platform)
        self.source = ParkedVolumes(platform, self.item["Id"])
        self.enterContext(patch.object(self.source, "docker", side_effect=self.fake))
        rehearse(self.source, self.dest)
        db = Store(self.dest / move.DB)
        self.assertEqual(db.get(move.ACCOUNT_KEY)["id"], "family")
        self.assertEqual(db.get("plan:plan_3")["progress"]["position"], 31)
        db.close()

    def test_linux_no_rollback_over_new_progress(self):
        self.run_copy("linux")
        db = Store(self.dest / move.DB)
        db.set("plan:plan_3", {"progress": {"position": 32}})
        db.close()
        with self.assertRaises(ValueError):
            rehearse(self.source, self.dest, rollback=True)
        self.assertTrue((self.dest / "config.json").is_file())

    def test_shared_or_changed_source_never_activates(self):
        self.item = fixture("linux")
        source = ParkedVolumes("linux", self.item["Id"])
        for fault in ("shared", "restart"):
            def changed(*args):
                if fault == "shared" and args[0] == "ps":
                    return self.item["Id"] + "\n" + "7"*64
                if fault == "restart" and args[0] == "cp":
                    self.item["State"]["FinishedAt"] = "later"
                return self.fake(*args)
            with self.subTest(fault=fault), patch.object(source, "docker", side_effect=changed):
                with self.assertRaises(ValueError):
                    rehearse(source, self.dest)
                self.assertFalse(self.dest.exists())

    def test_reject_managed_music_or_loopback(self):
        self.item = fixture("windows")
        source = ParkedVolumes("windows", self.item["Id"])
        for url in ("http://managed-ma:8095", "http://127.0.0.2:8095", "http://localhost.:8095"):
            cfg = self.original / "config.json"
            cfg.write_text(json.dumps(dict(move.read(cfg), ma_url=url)))
            with self.subTest(url=url), patch.object(source, "docker", side_effect=self.fake):
                with self.assertRaises(ValueError):
                    rehearse(source, self.dest)
                self.assertFalse(self.dest.exists())

    def test_changed_source_blocks_rollback(self):
        self.run_copy("windows")
        (self.original / move.BINDING).write_text(json.dumps(dict(client_id="other", name="Other")))
        with self.assertRaises(ValueError):
            rehearse(self.source, self.dest, rollback=True)
        self.assertTrue((self.dest / "config.json").exists())

    def test_reject_running_nas_and_unknown_mounts(self):
        for platform in ("linux", "windows"):
            for field in ("desktop", "running", "restart", "volume"):
                item = fixture(platform)
                if field == "desktop":
                    item["Config"]["Env"] = []
                elif field == "running":
                    item["State"]["Status"] = "running"
                elif field == "restart":
                    item["HostConfig"]["RestartPolicy"]["Name"] = "unless-stopped"
                else:
                    item["Mounts"][0]["Name"] = "foreign"
                with self.assertRaises(ValueError):
                    identify(item, platform)
