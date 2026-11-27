#!/usr/bin/env python3
"""Exercise playlist mutations only on an explicitly disposable, loopback MA.

Uses generated tones and new operation IDs. Leaves published synthetic audio in
that disposable library, verifies that deletion kept it, and never plays audio.
Supply the private native app config for a fresh isolated local MA instance.
"""
from __future__ import annotations
import argparse
import asyncio
import json
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aiohttp
from listening.config import Config
from listening.engine import Engine
from listening.imports import Importer
from listening.library import Library, LibraryProblem
from listening.ma import MusicAssistant
from listening.store import Store
from make_audio_fixture import create_fixture


async def verify(config):
    checks = []
    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print(json.dumps({"check": label, "passed": True}), flush=True)

    with tempfile.TemporaryDirectory(prefix="playlist-verification-") as folder:
        root = Path(folder)
        create_fixture(root / "fixture", 2)
        async with aiohttp.ClientSession() as session:
            ma = MusicAssistant(config.ma_url, config.ma_token, session)
            store = Store(root / "state.sqlite3")
            try:
                engine = Engine(store, ma, "")
                importer = Importer(config.audio_root, root / "uploads", ma, config.provider_id, store)
                library = Library(ma, importer, engine, store, ma.catalog)
                job = uuid.uuid4().hex
                preview = await importer.prepare(job, [{"name": name, "path": str(root / "fixture" / name)}
                                                       for name in ("A.wav", "B.wav", "C.wav")], "Local verification")
                before = {p["uri"] for p in await ma.catalog()}
                body = {"operation_id": uuid.uuid4().hex, "name": "Verification " + job[:8],
                        "tracks": [{"upload_id": job, "track_id": t["id"]} for t in preview["tracks"]]}
                result = await library.save(body)
                check("three_individual_audio_files_one_ma_playlist", len(result["tracks"]) == 3
                      and len({p["uri"] for p in await ma.catalog()} - before) == 1)
                check("retry_same_identity", (await library.save(body))["uri"] == result["uri"])
                edit = {"operation_id": uuid.uuid4().hex, "uri": result["uri"], "revision": result["revision"],
                        "name": "验证 " + job[:8], "tracks": [{"uri": t["uri"]} for t in reversed(result["tracks"])]}
                changed = await library.save(edit)
                check("rename_reorder_original_list", changed["uri"] == result["uri"] and changed["name"] == edit["name"]
                      and [t["name"] for t in changed["tracks"]] == [t["name"] for t in reversed(result["tracks"])])
                # Do not insert arbitrary waits: exercise MA's same-second
                # playlist cache behavior through consecutive user saves.
                for index in range(2):
                    previous = changed
                    changed = await library.save({"operation_id": uuid.uuid4().hex, "uri": previous["uri"],
                        "revision": previous["revision"], "name": previous["name"],
                        "tracks": [{"uri": t["uri"]} for t in reversed(previous["tracks"])]})
                    check(f"consecutive_reorder_{index + 1}", [t["name"] for t in changed["tracks"]]
                          == [t["name"] for t in reversed(previous["tracks"])])
                engine._plans["plan_1"]["config"]["playlist_uri"] = result["uri"]
                try:
                    await library.delete(changed)
                except LibraryProblem as error:
                    check("referenced_plan_blocks_delete", error.code == "in_use")
                else:
                    raise AssertionError("referenced deletion succeeded")
                engine._plans["plan_1"]["config"]["playlist_uri"] = ""
                await library.delete(changed)
                check("delete_keeps_audio", len(list((config.audio_root / "imports" / job).glob("*.wav"))) == 3)
                check("deleted_source_stays_absent_after_sync", result["uri"] not in {p["uri"] for p in await ma.catalog()})
            finally:
                store.close()
    print(json.dumps({"passed": len(checks), "playback_started": False}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--disposable", action="store_true")
    args = parser.parse_args()
    config = Config.load(args.config)
    if not args.disposable or urlsplit(config.ma_url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("Use --disposable with an isolated MA at a loopback address; never use a shared server.")
    asyncio.run(verify(config))


if __name__ == "__main__":
    main()
