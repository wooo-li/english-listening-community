"""Playlist editor over MA's catalog, not a second playlist database.

Only operation receipts are durable here. Writers are serialized and reserve
only the target playlist while a provider playlist is being rebuilt. MA has no atomic replace or
compare-and-swap API: revisions detect changes before starting, receipts prevent
blind retries, and every successful response is verified against MA.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import time
import shutil
import tempfile
from urllib.parse import quote

from aiohttp import web

from .artwork import PlaylistArtwork
from .imports import AUDIO_EXTENSIONS, UploadProblem, UploadTagProblem, _tag_value, _write_audio_tags, clean_title
from .ma import MAError, split_uri
from .media import MediaCatalog, MediaWriter, MusicAssistantCatalog, MusicAssistantWriter
from .queries import playlist_keys
from .eventlog import log_event

PREFIX = "playlist-operation:"


class LibraryProblem(ValueError):
    def __init__(self, code, status=409, **details):
        super().__init__(code)
        self.code, self.status, self.details = code, status, details


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def track_view(item):
    aliases = {item["uri"]}
    for pm in item.get("provider_mappings", []):
        aliases.add(pm["provider_instance"] + "://track/" + quote(str(pm["item_id"]), safe="/"))
    return {"uri": item["uri"], "name": item.get("name", ""), "duration": item.get("duration") or 0,
            "album": (item.get("album") or {}).get("name", ""),
            "available": item.get("available") is not False, "aliases": sorted(aliases)}


def validated_tags(tags):
    if not isinstance(tags, dict) or tags.keys() - {"title", "album"}:
        raise LibraryProblem("invalid_request", 400)
    for key, value in tags.items():
        if (not isinstance(value, str) or len(value) > 512 or any(ord(c) < 32 for c in value)
                or (key == "title" and not value.strip())):
            raise LibraryProblem("invalid_request", 400)
    return {key: value.strip() for key, value in tags.items()}


def same_tracks(left, right):
    return len(left) == len(right) and all(set(a["aliases"]) & set(b["aliases"]) for a, b in zip(left, right))


class Library:
    def __init__(self, ma, importer, engine, store, refresh, *, writer=None):
        self.importer, self.engine, self.store = importer, engine, store
        self.ma = ma  # Existing artwork and read-only catalog routes.
        self.writer: MediaWriter = writer or getattr(importer, "writer", None) or MusicAssistantWriter(ma)
        self.media: MediaCatalog = getattr(importer, 'media', None) or MusicAssistantCatalog(ma)
        self.refresh = refresh
        self.lock = asyncio.Lock()

    async def raw_item(self, uri, kind="playlist"):
        provider, item_id = split_uri(uri, kind)
        return await self.media.item(kind, provider, item_id)

    def source(self, item):
        mappings = item.get("provider_mappings", [])
        if len(mappings) != 1 or not item.get("is_editable") or item.get("is_dynamic"):
            return "readonly", None
        pm = mappings[0]
        if pm.get("available") is False:
            return "readonly", None
        if pm.get("provider_domain") == "builtin":
            return "builtin", pm
        # Only the configured, shared local filesystem can be changed here.
        if pm.get("provider_instance") == self.importer.provider_id and pm.get("provider_domain") == "filesystem_local":
            name = pm.get("item_id", "")
            path = self.importer.audio_root / name
            if (isinstance(name, str) and name == Path(name).name and not name.startswith(".")
                    and path.suffix.lower() in {".m3u", ".m3u8"} and not path.is_symlink()
                    and path.is_file() and os.access(path, os.W_OK) and os.access(path.parent, os.W_OK)):
                return "filesystem", pm
        return "readonly", None

    def references(self, item):
        return self.engine.playlist_references(playlist_keys(item))

    async def catalog(self):
        created = await asyncio.to_thread(self.store.created_playlist_uris)
        items = []
        for offset in range(0, 10000, 250):
            page = await self.media.items("playlist", limit=250, offset=offset)
            if isinstance(page, dict):
                page = page.get("items", [])
            for item in page:
                kind, _ = self.source(item)
                items.append({"uri": item["uri"], "name": item["name"], "editable": kind != "readonly",
                              "source": kind, "created_by_listening": item["uri"] in created,
                              "used_by": self.references(item)})
            if len(page) < 250:
                break
        return items

    async def detail(self, uri):
        item = await self.raw_item(uri)
        if item.get("provider") != "library":
            raise LibraryProblem("not_in_library", 400)
        rows = await self.media.rows(item["item_id"], refresh=True)
        if len(rows) > 2000:
            raise LibraryProblem("too_many_tracks", 400)
        kind, pm = self.source(item)
        audio_only = all(t.get("media_type", "track") == "track" for t in rows)
        tracks = await asyncio.to_thread(self.track_views, rows)
        file_hash = None
        if kind == "filesystem":
            file_hash = hashlib.sha256((self.importer.audio_root / pm["item_id"]).read_bytes()).hexdigest()
        return {"uri": item["uri"], "name": item["name"], "source": kind, "tracks": tracks,
                "editable": kind != "readonly" and audio_only, "rename": kind == "builtin" and audio_only,
                "deletable": kind != "readonly", "used_by": self.references(item),
                "revision": digest([item["name"], [t["uri"] for t in tracks], file_hash]),
                "audio_only": audio_only}

    def tag_source(self, item):
        # Use the provider mapping (its item_id is a literal path, including any %).
        mappings = item.get("provider_mappings", [])
        if len(mappings) != 1 or item.get("media_type", "track") != "track":
            return None
        pm = mappings[0]
        if pm.get("provider_instance") != self.importer.provider_id or pm.get("available") is False:
            return None
        relative = pm.get("item_id", "")
        if not self._import_name(relative):
            return None
        return self.importer.provider_id + "://track/" + quote(relative, safe="/")

    @staticmethod
    def _import_name(name):
        if not isinstance(name, str) or not re.fullmatch(r"imports/[a-f0-9]{32}/.+", name):
            return False
        parts = name.split("/")
        return (not any(part in {"", ".", ".."} for part in parts) and "\\" not in name
                and not any(ord(c) < 32 for c in name)
                and Path(name).suffix.lower() in AUDIO_EXTENSIONS - {".aac"})

    def uploaded_path(self, uri):
        try:
            provider, name = split_uri(uri, "track")
        except ValueError:
            raise LibraryProblem("track_not_editable", 400) from None
        if provider != self.importer.provider_id or not self._import_name(name):
            raise LibraryProblem("track_not_editable", 400)
        _, batch, filename = name.split("/", 2)
        root = self.importer.audio_root
        path = root / name
        marker = root / "imports" / batch / ".import-manifest.json"
        try:
            if path.resolve(strict=True) != path or marker.is_symlink() or not path.is_file():
                raise ValueError
            manifest = json.loads(marker.read_text())
            if manifest["job_id"] != batch or filename not in manifest["files"]:
                raise ValueError
            if not os.access(path, os.W_OK) or not os.access(path.parent, os.W_OK):
                raise ValueError
        except (ValueError, KeyError, TypeError, OSError, RuntimeError):
            raise LibraryProblem("track_not_editable", 400) from None
        return path

    @staticmethod
    @lru_cache(maxsize=2048)
    def _read_tags(path, revision):
        import mutagen
        from mutagen.aac import AAC
        audio = mutagen.File(path, easy=True)
        if audio is None or isinstance(audio, AAC):
            raise ValueError
        return {"title": _tag_value(audio, "title") or path.stem, "album": _tag_value(audio, "album"),
                "filename": path.name, "revision": revision}

    def file_tags(self, uri):
        path = self.uploaded_path(uri)
        try:
            info = path.stat()
            return self._read_tags(path, digest([info.st_ino, info.st_size, info.st_mtime_ns]))
        except Exception as exc:
            raise LibraryProblem("track_not_editable", 400) from exc

    def track_views(self, items):
        # MA built-in playlists embed a snapshot of the tags at insertion time.
        # Resolve our own uploads from disk without changing the playlist or URI.
        rows = []
        for item in items:
            if not item.get("uri"):
                continue
            row = track_view(item)
            uri = self.tag_source(item)
            if uri:
                try:
                    tags = self.file_tags(uri)
                except LibraryProblem:
                    pass  # The MA snapshot remains useful for offline or external media.
                else:
                    row.update(name=tags["title"], album=tags["album"], tags_uri=uri,
                               filename=tags["filename"], tag_revision=tags["revision"])
            rows.append(row)
        return rows

    def replace_file_tags(self, uri, revision, tags):
        path = self.uploaded_path(uri)
        before = self.file_tags(uri)
        changes = {key: value for key, value in tags.items() if value != before[key]}
        if not changes:
            return  # A retry after a successful write still retries the MA sync.
        if revision != before["revision"]:
            raise LibraryProblem("tag_conflict")
        stat = path.stat()
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".retag-", suffix=".tmp", delete=False) as f:
                tmp = Path(f.name)
            try:
                shutil.copy2(path, tmp)
                _write_audio_tags(tmp, changes)
                # MA's filesystem scanner compares integer-second mtimes.
                stamp = max(time.time_ns(), (int(stat.st_mtime) + 1) * 10**9)
                os.utime(tmp, ns=(stat.st_atime_ns, stamp))
                if self.file_tags(uri)["revision"] != revision:
                    raise LibraryProblem("tag_conflict")
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
        except OSError as exc:
            raise UploadTagProblem("tag_write_failed") from exc

    async def edit_tags(self, body):
        if not isinstance(body, dict) or not isinstance(body.get("revision"), str):
            raise LibraryProblem("invalid_request", 400)
        tags = validated_tags(body.get("tags"))
        if not tags:
            raise LibraryProblem("invalid_request", 400)
        uri = body.get("uri")
        async with self.lock:
            await asyncio.to_thread(self.replace_file_tags, uri, body["revision"], tags)
            await self.sync_track_tags()
            return await asyncio.to_thread(self.file_tags, uri)

    async def sync_track_tags(self):
        try:
            tasks = await self.writer.sync(self.importer.provider_id, ["track"])
            for task in tasks or []:
                await self.finish_task({"task_id": task["id"]})
        except (MAError, LibraryProblem) as exc:
            raise LibraryProblem("tag_sync_pending", 503) from exc

    async def audio(self, search, offset=0, provider=None):
        if not 0 <= offset <= 10000 or len(search) > 200:
            raise LibraryProblem("invalid_request", 400)
        args = {"search": search or None, "limit": 51, "offset": offset}
        if provider:
            # Client cannot arbitrarily name a provider or query private config.
            args["reachable_via"] = [self.importer.provider_id]
        rows = await self.media.items("track", **args)
        if isinstance(rows, dict):
            rows = rows.get("items", [])
        return {"items": await asyncio.to_thread(self.track_views, rows[:50]), "more": len(rows) > 50}

    def receipt(self, op):
        self.store.set(PREFIX + op["id"], op)

    async def matches(self, actual, expected):
        if same_tracks(actual, expected):
            return True
        if len(actual) != len(expected):
            return False
        # Provider URIs can change after MA merges identical library records.
        # Resolve only mismatches rather than equating tracks by title/duration.
        for a, b in zip(actual, expected):
            if set(a["aliases"]) & set(b["aliases"]):
                continue
            resolved = track_view(await self.raw_item(b["uri"], "track"))
            if not set(a["aliases"]) & set(resolved["aliases"]):
                return False
        return True

    async def finish_task(self, op):
        task_id = op.get("task_id")
        if not task_id:
            raise LibraryProblem("uncertain_operation", uri=op.get("uri"))
        deadline = time.monotonic() + 90
        while True:
            task = await self.writer.task(task_id)
            state = task.get("status")
            if state == "success":
                return
            if state in {"failed", "failure", "cancelled", "completed_with_errors", "partial_success"}:
                raise LibraryProblem("partial_save", uri=op.get("uri"))
            if time.monotonic() >= deadline:
                raise LibraryProblem("still_working", uri=op.get("uri"))
            await asyncio.sleep(.25)

    async def step(self, op, phase, action, *args):
        # Record intent before dispatch. A missing task receipt after network
        # loss is uncertain; do not send the same destructive command again.
        if op.get("phase") != phase:
            op.update(phase=phase, task_id=None)
            self.receipt(op)
            task = await action(*args)
            if not isinstance(task, dict) or not task.get("id"):
                raise LibraryProblem("uncertain_operation", uri=op.get("uri"))
            op["task_id"] = task["id"]
            self.receipt(op)
        await self.finish_task(op)

    async def resolve_tracks(self, entries, current):
        if not isinstance(entries, list) or len(entries) > 2000:
            raise LibraryProblem("too_many_tracks", 400)
        known = {t["uri"]: t for t in current}
        tracks = []
        jobs = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise LibraryProblem("invalid_request", 400)
            if entry.get("uri"):
                if "tags" in entry and not isinstance(entry.get("tag_revision"), str):
                    raise LibraryProblem("invalid_request", 400)
                continue
            job_id, track_id = entry.get("upload_id"), entry.get("track_id")
            if not isinstance(job_id, str) or not isinstance(track_id, str):
                raise LibraryProblem("invalid_request", 400)
            if job_id not in jobs:
                job = self.importer.job(job_id)
                jobs[job_id] = {t["id"]: t for t in job["tracks"]}, {}
            staged, edits = jobs[job_id]
            tags = validated_tags(entry.get("tags", {}))
            if track_id not in staged:
                raise LibraryProblem("invalid_request", 400)
            if tags:
                if not staged[track_id].get("tags_editable", True):
                    raise LibraryProblem("tag_write_failed", 400)
                edits[track_id] = tags

        uploads = {}
        for job_id, (_, edits) in jobs.items():
            uploads[job_id] = await self.importer.publish_audio(job_id, edits)
        for entry in entries:
            uri = entry.get("uri") or uploads[entry["upload_id"]][entry["track_id"]]
            split_uri(uri, "track")
            if any(c in uri for c in "\r\n\x00"):
                raise LibraryProblem("invalid_request", 400)
            track = known.get(uri)
            if not track:
                raw = await self.raw_item(uri, "track")
                if raw.get("media_type") != "track" or raw.get("available") is False:
                    raise LibraryProblem("audio_unavailable", 400)
                track = (await asyncio.to_thread(self.track_views, [raw]))[0] if entry.get("tags") else track_view(raw)
            if entry.get("uri") and "tags" in entry:
                validated_tags(entry["tags"])
                if not track.get("tags_uri"):
                    raise LibraryProblem("track_not_editable", 400)
                if entry["tag_revision"] != track["tag_revision"]:
                    raise LibraryProblem("tag_conflict")
            if any(set(track["aliases"]) & set(other["aliases"]) for other in tracks):
                raise LibraryProblem("duplicate_audio", 400)
            if not track.get("available", True):
                raise LibraryProblem("audio_unavailable", 400)
            tracks.append(track)
        return tracks

    async def settle_previous(self, uri):
        """Do not edit/delete underneath an earlier MA background mutation."""
        for previous in self.store.items(PREFIX).values():
            if previous.get("uri") != uri or previous.get("phase") not in {"clearing", "adding"}:
                continue
            if not previous.get("task_id"):
                raise LibraryProblem("uncertain_operation", uri=uri)
            task = await self.writer.task(previous["task_id"])
            if task.get("status") not in {"success", "failed", "cancelled", "partial_success"}:
                await self.finish_task(previous)

    async def save(self, body):
        if not isinstance(body, dict) or not re.fullmatch(r"[a-f0-9]{32}", str(body.get("operation_id", ""))):
            raise LibraryProblem("invalid_request", 400)
        op_id = body["operation_id"]
        name = clean_title(body.get("name"))
        signature = digest(body)
        async with self.lock:
            op = self.store.get(PREFIX + op_id)
            if op and op["signature"] != signature:
                raise LibraryProblem("operation_changed")
            if op and op.get("result"):
                return op["result"]
            if not op:
                current = await self.detail(body["uri"]) if body.get("uri") else None
                if current and (not current["editable"] or current["revision"] != body.get("revision")):
                    raise LibraryProblem("readonly" if not current["editable"] else "conflict")
                if current and not current["rename"] and name != current["name"]:
                    raise LibraryProblem("rename_unsupported", 400)
                # Do not stack a second edit on a still-running/uncertain write.
                await self.settle_previous(body.get("uri"))
                tracks = await self.resolve_tracks(body.get("tracks"), (current or {}).get("tracks", []))
                op = {"id": op_id, "signature": signature, "uri": body.get("uri"), "name": name,
                      "tracks": tracks, "original": current, "phase": "prepared"}
                op["tag_edits"] = [
                    {"uri": track["tags_uri"], "revision": entry["tag_revision"], "tags": validated_tags(entry["tags"])}
                    for entry, track in zip(body["tracks"], tracks) if entry.get("uri") and entry.get("tags")
                ]
                self.receipt(op)
            if not op["uri"]:
                await self._create(op)
            keys = playlist_keys(await self.raw_item(op["uri"]))
            async with self.engine.library_operation("save", keys):
                if op["phase"] == "updating_tags":
                    return await self._finish_save(op, await self.detail(op["uri"]))
                return await self._save(op, keys)

    async def _wait_file_tick(self):
        # MA built-in playlist caches use whole-second filesystem mtimes.
        # Cross a tick BEFORE changing the source so another MA task cannot
        # mistake an old cached track list for the new file contents.
        await asyncio.sleep(1.05)

    async def _create(self, op):
        temporary_name = "Listening upload " + op["id"]
        if op["phase"] == "creating":
            found = [p for p in await self.catalog() if p["name"] == temporary_name and p["source"] == "builtin"]
            if len(found) != 1:
                raise LibraryProblem("uncertain_operation")
            op["uri"] = found[0]["uri"]
        else:
            op["phase"] = "creating"
            self.receipt(op)
            item = await self.writer.create(temporary_name)
            op["uri"] = item["uri"]
        op["phase"] = "prepared"
        self.receipt(op)

    async def _save(self, op, keys):
        current = await self.detail(op["uri"])
        raw = await self.raw_item(op["uri"])
        if playlist_keys(raw) != keys:
            raise LibraryProblem("conflict")
        kind, pm = self.source(raw)
        if kind == "readonly":
            raise LibraryProblem("readonly")
        if op["phase"] == "prepared" and op["original"] and current["revision"] != op["original"]["revision"]:
            own_file = (kind == "filesystem" and op.get("file_hash")
                        and hashlib.sha256((self.importer.audio_root / pm["item_id"]).read_bytes()).hexdigest() == op["file_hash"])
            if not own_file:
                raise LibraryProblem("conflict")
        if kind == "filesystem":
            await self._write_file(op, raw, pm, current)
            tasks = await self.writer.sync(pm["provider_instance"], ["playlist"])
            for task in tasks or []:
                await self.finish_task({"task_id": task["id"], "uri": op["uri"]})
        else:
            if not await self.matches(current["tracks"], op["tracks"]):
                if op["phase"] in {"prepared", "clearing"}:
                    if current["tracks"] or op["phase"] == "clearing":
                        if op["phase"] == "prepared":
                            await self._wait_file_tick()
                        await self.step(op, "clearing", self.writer.remove_tracks, raw["item_id"],
                                        list(range(1, len(current["tracks"]) + 1)))
                    # MA 2.10.9's built-in cache checksum uses integer file
                    # mtime. Same-second remove/add can otherwise deduplicate
                    # against the old cached list and append nothing. A forced
                    # read must confirm (and cache) the empty provider list.
                    if (await self.detail(op["uri"]))["tracks"]:
                        raise LibraryProblem("conflict")
                    op["phase"] = "cleared"
                    self.receipt(op)
                if op["phase"] in {"cleared", "adding"} and op["tracks"]:
                    await self.step(op, "adding", self.writer.add_tracks, raw["item_id"],
                                    [t["uri"] for t in op["tracks"]])
                actual = await self.detail(op["uri"])
                if not await self.matches(actual["tracks"], op["tracks"]):
                    raise LibraryProblem("partial_save", uri=op["uri"])
            op["phase"] = "renaming"
            self.receipt(op)
            raw = await self.raw_item(op["uri"])
            if raw["name"] != op["name"]:
                update = copy.deepcopy(raw)
                update.update(name=op["name"], sort_name=op["name"].casefold())
                await self.writer.update(raw["item_id"], update)
        result = await self.detail(op["uri"])
        if result["name"] != op["name"] or not await self.matches(result["tracks"], op["tracks"]):
            raise LibraryProblem("partial_save", uri=op["uri"])
        if op.get("tag_edits"):
            op["phase"] = "updating_tags"
            self.receipt(op)
        return await self._finish_save(op, result)

    async def _finish_save(self, op, result):
        if op.get("tag_edits"):
            if result["name"] != op["name"] or not await self.matches(result["tracks"], op["tracks"]):
                raise LibraryProblem("conflict")
            # Preflighted together in resolve_tracks. Individual writes are atomic and
            # idempotent, so an interrupted batch can replay the same save receipt.
            for edit in op["tag_edits"]:
                await asyncio.to_thread(self.replace_file_tags, edit["uri"], edit["revision"], edit["tags"])
            await self.sync_track_tags()
            result = await self.detail(op["uri"])
        op.update(phase="done", result=result)
        self.receipt(op)
        try:
            await self.refresh()
        except MAError:
            # The write and read-back already succeeded. A separate catalog
            # refresh failure must not turn a confirmed save into a false failure.
            log_event("library.catalog_refresh_failed", level="WARNING")
        log_event("library.playlist_saved", outcome="succeeded", track_count=len(result["tracks"]))
        return result

    async def _write_file(self, op, raw, pm, current):
        # Preserve the original filename/URI. Filesystem providers do not offer
        # persistent rename; the editor therefore disables that field.
        paths = []
        for t in op["tracks"]:
            item = await self.raw_item(t["uri"], "track")
            mappings = [p for p in item.get("provider_mappings", []) if p["provider_instance"] == self.importer.provider_id]
            provider, item_id = split_uri(t["uri"], "track")
            mapping = next((p for p in mappings if provider == self.importer.provider_id and p["item_id"] == item_id),
                           mappings[0] if mappings else None)
            if not mapping:
                raise LibraryProblem("filesystem_audio_only", 400)
            relative = str(mapping["item_id"])
            target = (self.importer.audio_root / relative).resolve()
            if not target.is_relative_to(self.importer.audio_root) or not target.is_file():
                raise LibraryProblem("audio_unavailable", 400)
            paths.append(quote(relative, safe="/"))
        path = self.importer.audio_root / pm["item_id"]
        content = ("#EXTM3U\n" + "\n".join(paths) + "\n").encode("utf-8-sig")
        if op.get("file_hash") and hashlib.sha256(path.read_bytes()).hexdigest() == op["file_hash"]:
            return
        if current["revision"] != op["original"]["revision"]:
            raise LibraryProblem("conflict")
        op["file_hash"] = hashlib.sha256(content).hexdigest()
        self.receipt(op)
        temporary = path.parent / (".playlist-" + op["id"])
        try:
            temporary.write_bytes(content)
            temporary.chmod(path.stat().st_mode & 0o777)
            if (await self.detail(raw["uri"]))["revision"] != current["revision"]:
                raise LibraryProblem("conflict")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    async def delete(self, body):
        async with self.lock:
            uri = body.get("uri", "")
            receipt = "playlist-delete:" + digest([uri, body.get("revision")])
            pending = self.store.get(receipt)
            if pending:
                # An earlier request may have reached MA. Verify by provider
                # identity without replaying either a file unlink or a remove.
                await self._confirm_delete(pending)
                self.store.delete(receipt)
                return {"deleted": True}
            await self.settle_previous(uri)
            keys = playlist_keys(await self.raw_item(uri))
            async with self.engine.library_operation("delete", keys):
                return await self._delete_reserved(body, keys, receipt)

    async def _delete_reserved(self, body, keys, receipt):
        current = await self.detail(body.get("uri", ""))
        raw = await self.raw_item(current["uri"])
        if playlist_keys(raw) != keys:
            raise LibraryProblem("conflict")
        used = self.references(raw)
        if used:
            raise LibraryProblem("in_use", plans=used)
        if not current["deletable"]:
            raise LibraryProblem("readonly")
        if current["revision"] != body.get("revision"):
            raise LibraryProblem("conflict")
        kind, pm = self.source(raw)
        if kind == "readonly":
            raise LibraryProblem("readonly")
        intent = {"provider_instance": pm["provider_instance"], "item_id": pm["item_id"],
                  "filesystem": kind == "filesystem"}
        if kind == "filesystem":
            self.store.set(receipt, dict(intent, phase="unlinking"))
            try:
                (self.importer.audio_root / pm["item_id"]).unlink()
            except PermissionError:
                # The OS refused the unlink. No MA request was dispatched.
                self.store.delete(receipt)
                raise
            self.store.set(receipt, dict(intent, phase="file_removed"))
        self.store.set(receipt, dict(intent, phase="removing"))
        await self.writer.remove(raw["item_id"], file_removed=kind == "filesystem")
        self.store.set(receipt, dict(intent, phase="syncing"))
        # Refresh the source before declaring success; a provider may have
        # sync-back disabled. Never claim physical audio was deleted.
        tasks = await self.writer.sync(pm["provider_instance"], ["playlist"])
        for task in tasks or []:
            await self.finish_task({"task_id": task["id"], "uri": current["uri"]})
        await self.refresh()
        await self._confirm_delete(intent)
        self.store.delete(receipt)
        log_event("library.playlist_deleted", outcome="succeeded")
        return {"deleted": True}

    async def _confirm_delete(self, pm):
        # A source that did not delete may be reindexed under a new library
        # ID; compare its provider identity, not only the previous URI.
        if pm.get("filesystem"):
            # Do not trust a catalog miss if a source still exists or was
            # recreated under the same name, even after a lost response.
            try:
                (self.importer.audio_root / pm["item_id"]).lstat()
            except FileNotFoundError:
                pass
            else:
                raise LibraryProblem("delete_unconfirmed")
        for offset in range(0, 10000, 250):
            page = await self.media.items("playlist", limit=250, offset=offset)
            if isinstance(page, dict):
                page = page.get("items")
            if not isinstance(page, list):
                raise LibraryProblem("delete_unconfirmed")
            for row in page:
                mappings = row.get("provider_mappings")
                if not mappings or any(m.get("provider_instance") == pm["provider_instance"]
                                       and str(m.get("item_id")) == str(pm["item_id"]) for m in mappings):
                    raise LibraryProblem("delete_unconfirmed")
            if len(page) < 250:
                return
        raise LibraryProblem("delete_unconfirmed")


def setup_library_routes(app):
    library = Library(app["ma"], app["importer"], app["engine"], app["store"], app["refresh_catalog"])
    app["library"] = library
    artwork = PlaylistArtwork(library)
    app["ma"].playlist_track_views = library.track_views

    async def handle(request):
        try:
            path = request.match_info["action"]
            if request.method == "POST" and path == "check-upload":
                return web.json_response({"available": await library.importer.can_upload()})
            if request.method == "GET":
                if path == "playlists":
                    result = await library.catalog()
                elif path in {"cover", "track-cover"}:
                    uri = request.query.get("uri", "")
                    cover = await artwork.track_cover(uri) if path == "track-cover" else await artwork.get(uri)
                    if cover.jpeg:
                        return web.Response(body=cover.jpeg, content_type="image/jpeg")
                    if cover.book_url:
                        return web.HTTPFound(cover.book_url)
                    return web.Response(status=204)
                elif path == "playlist":
                    result = await library.detail(request.query.get("uri", ""))
                elif path == "track-tags":
                    result = await asyncio.to_thread(library.file_tags, request.query.get("uri"))
                elif path == "audio":
                    result = await library.audio(request.query.get("search", ""), int(request.query.get("offset", "0")), request.query.get("filesystem"))
                else:
                    raise web.HTTPNotFound()
            elif path == "track-tags":
                result = await library.edit_tags(await request.json())
            elif path == "save":
                result = await library.save(await request.json())
            elif path == "delete":
                body = await request.json()
                if not isinstance(body, dict):
                    raise LibraryProblem("invalid_request", 400)
                result = await library.delete(body)
            else:
                raise web.HTTPNotFound()
            return web.json_response(result)
        except LibraryProblem as error:
            return web.json_response({"error": error.code, "library_error": error.code, **error.details}, status=error.status)
        except UploadProblem as error:
            return web.json_response({"library_error": str(error)}, status=409)
        except MAError:
            return web.json_response({"error": "Music Assistant is unavailable. Your changes are not confirmed.",
                                      "library_error": "ma_unavailable"}, status=503)
        finally:
            if request.method == "POST" and request.match_info["action"] in {"save", "delete", "track-tags"}:
                artwork.invalidate()

    app.router.add_get("/api/library/{action}", handle)
    app.router.add_post("/api/library/{action}", handle)
