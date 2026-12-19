"""Staged, validated audio imports and the small family upload page."""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
from functools import wraps
import math
import os
import re
import shutil
import stat
import time
import unicodedata
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from aiohttp import web

from .media import MediaCatalog, MediaWriter, MusicAssistantCatalog, MusicAssistantWriter
from .messages import describe_message
from .playback import PlaybackError
from .eventlog import log_context, log_event, opaque_id


AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".m4b", ".aac", ".ogg", ".opus", ".wav", ".aif", ".aiff", ".ape"}
MAX_UPLOAD_BYTES = 1024 * 1024 * 1024
MAX_AUDIO_BYTES = 256 * 1024 * 1024
MAX_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024
MAX_AUDIO_FILES = 1000
MAX_ARCHIVE_ENTRIES = 2000
MAX_COMPRESSION_RATIO = 200
CHUNK_SIZE = 256 * 1024
JOB_PREFIX = "import:"


class ImportProblem(ValueError):
    """A safe, user-facing import error."""


def _audit_import(action):
    """Lifecycle events contain counts and opaque job IDs, never media content."""
    def decorate(handler):
        @wraps(handler)
        async def audited(self, job_id, *args, **kwargs):
            identity = opaque_id(job_id) or "unassigned"
            started = time.monotonic()
            reused = False
            if action == "commit" and isinstance(job_id, str) and re.fullmatch(r"[0-9a-f]{32}", job_id):
                prior = self.store.get(JOB_PREFIX + job_id)
                reused = isinstance(prior, dict) and prior.get("status") == "ready"
            with log_context(source="import", job_id=identity):
                if action == "prepare":
                    uploads = args[0] if args else kwargs.get("uploads", [])
                    log_event("import.started", upload_count=len(uploads) if isinstance(uploads, list) else 0)
                elif action == "commit" and not reused:
                    log_event("import.commit_requested", throttle_key="import:commit:"+identity, throttle_seconds=30)
                try:
                    result = await handler(self, job_id, *args, **kwargs)
                except asyncio.CancelledError:
                    log_event("import.interrupted", phase=action, outcome="cancelled")
                    raise
                except Exception as error:
                    cause = error.__cause__
                    log_event("import.failed", level="WARNING", phase=action, outcome="failed",
                              error_type=type(error).__name__, reason_code=describe_message(str(error))["code"],
                              cause_type=type(cause).__name__ if cause is not None else None,
                              elapsed_ms=round((time.monotonic()-started)*1000, 3),
                              throttle_key="import:failed:"+identity+":"+action, throttle_seconds=30)
                    raise
                fields = {"elapsed_ms": round((time.monotonic()-started)*1000, 3)}
                if isinstance(result, dict):
                    for name, key in (("track_count", "tracks"), ("error_count", "errors")):
                        value = result.get(key)
                        fields[name] = len(value) if isinstance(value, list) else 0
                    fields["ignored_count"] = result.get("ignored_count", 0)
                if action == "prepare":
                    log_event("import.preview", outcome="invalid" if result.get("status") == "invalid" else "ready", **fields)
                elif action == "discard":
                    log_event("import.discarded", outcome="succeeded", **fields)
                return result
        return audited
    return decorate


def natural_key(value: str) -> tuple:
    """Sort numeric filename portions numerically, including nested paths."""
    parts = re.split(r"(\d+)", unicodedata.normalize("NFC", value).casefold())
    return tuple((1, int(part)) if part.isdigit() else (0, part) for part in parts)


def safe_relative_name(value: str) -> Path:
    """Reject paths that could escape a job directory on Unix or Windows."""
    if not value or len(value) > 1024 or any(ord(char) < 32 for char in value):
        raise ImportProblem("A file has an invalid name.")
    if value.startswith(("/", "\\")) or "\\" in value or re.match(r"^[A-Za-z]:", value):
        raise ImportProblem("An archive contains an absolute or unsupported file path.")
    parts = PurePosixPath(value).parts
    if ".." in parts:
        raise ImportProblem("An archive contains a path outside its folder.")
    parts = tuple(part for part in parts if part not in {"", "."})
    if not parts:
        raise ImportProblem("A file has an empty name.")
    return Path(*parts)


def ignored_name(relative: Path) -> bool:
    return any(part == "__MACOSX" or part.startswith("._") for part in relative.parts) or relative.name == ".DS_Store"


def clean_title(value: str) -> str:
    title = unicodedata.normalize("NFC", str(value or "")).strip()
    title = " ".join(title.split())
    if not title or title.startswith(".") or len(title) > 120 or any(char in title for char in ("/", "\\", "\x00")):
        raise ImportProblem("Choose a collection name of 1–120 characters without slashes.")
    if len(title.encode("utf-8")) > 200:
        raise ImportProblem("Choose a shorter collection name.")
    return title


def public_job(job: dict) -> dict:
    """Do not expose local paths, provider credentials, or task internals."""
    result = {key: job[key] for key in ("id", "title", "status", "tracks", "errors", "ignored_count", "message") if key in job}
    result["message_i18n"] = describe_message(job.get("message"))
    result["errors"] = [{**item, "error_message": describe_message(item.get("error"))}
                        for item in job.get("errors", [])]
    if job.get("playlist"):
        result["playlist"] = {key: job["playlist"][key] for key in ("uri", "name", "item_id", "provider") if key in job["playlist"]}
    if job.get("committed_order"):
        result["order"] = job["committed_order"]
    return result


def _extract_sources(uploads: list[dict], prepared: Path) -> tuple[list[dict], int]:
    """Extract only regular audio files; validate every ZIP path first."""
    prepared.mkdir(parents=True, exist_ok=False)
    files: list[dict] = []
    seen: set[str] = set()
    expanded = 0
    ignored = 0

    def add_stream(relative: Path, stream, expected_size: int) -> None:
        nonlocal expanded
        if expected_size < 1 or expected_size > MAX_AUDIO_BYTES:
            raise ImportProblem("An audio file is empty or larger than 256 MB.")
        key = unicodedata.normalize("NFC", relative.as_posix()).casefold()
        if key in seen:
            raise ImportProblem("Two audio files have the same path. Rename one and upload again.")
        seen.add(key)
        if len(files) >= MAX_AUDIO_FILES:
            raise ImportProblem("Import at most 1,000 audio files at a time.")
        if expanded + expected_size > MAX_EXPANDED_BYTES:
            raise ImportProblem("The extracted audio exceeds 2 GB.")
        target = prepared / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        written = 0
        with target.open("xb") as output:
            while chunk := stream.read(CHUNK_SIZE):
                written += len(chunk)
                expanded += len(chunk)
                if written > MAX_AUDIO_BYTES or expanded > MAX_EXPANDED_BYTES or written > expected_size:
                    raise ImportProblem("The extracted audio exceeds the import limits.")
                output.write(chunk)
        if written != expected_size:
            raise ImportProblem("An uploaded file is incomplete. Upload it again.")
        files.append({"relative": relative.as_posix(), "path": str(target)})

    for upload in uploads:
        name = safe_relative_name(upload["name"])
        source = Path(upload["path"])
        if source.suffix.lower() == ".zip" or name.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(source) as archive:
                    entries = archive.infolist()
                    if len(entries) > MAX_ARCHIVE_ENTRIES:
                        raise ImportProblem("The archive contains too many entries.")
                    for info in entries:
                        relative = safe_relative_name(info.filename)
                        mode = info.external_attr >> 16
                        kind = stat.S_IFMT(mode)
                        if kind not in {0, stat.S_IFREG, stat.S_IFDIR}:
                            raise ImportProblem("Archives containing links or special files are not supported.")
                        if info.flag_bits & 1:
                            raise ImportProblem("Extract password-protected archives before uploading.")
                        if info.is_dir():
                            continue
                        if ignored_name(relative) or relative.suffix.lower() not in AUDIO_EXTENSIONS:
                            ignored += 1
                            continue
                        if info.file_size > 10 * 1024 * 1024 and info.file_size / max(1, info.compress_size) > MAX_COMPRESSION_RATIO:
                            raise ImportProblem("The archive expands unusually far. Upload the extracted audio instead.")
                        with archive.open(info) as stream:
                            add_stream(relative, stream, info.file_size)
            except (zipfile.BadZipFile, RuntimeError, EOFError) as error:
                raise ImportProblem("The ZIP archive cannot be read. Extract it and upload the audio files.") from error
        elif name.suffix.lower() in AUDIO_EXTENSIONS and not ignored_name(name):
            with source.open("rb") as stream:
                add_stream(name, stream, source.stat().st_size)
        else:
            ignored += 1
    files.sort(key=lambda item: natural_key(item["relative"]))
    return files, ignored


class UploadProblem(ImportProblem):
    """A stable error code for the playlist editor."""


class UploadTagProblem(UploadProblem):
    """The requested tag edits could not be applied to this upload."""


_ID3_KEYS = {"title": "TIT2", "album": "TALB", "artist": "TPE1",
             "albumartist": "TPE2", "tracknumber": "TRCK"}


def _tag_value(audio, key):
    from mutagen.id3 import ID3
    tags = audio.tags
    if not tags:
        return ""
    value = tags.get(_ID3_KEYS[key] if isinstance(tags, ID3) else key)
    if hasattr(value, "text"):
        value = value.text
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    return str(value) if value is not None else ""


async def inspect_audio(path: Path, filename: str) -> dict:
    """Check duration and, when available, decode a sample with ffmpeg."""
    duration = None
    title = album = ""
    editable = False
    try:
        import mutagen
        from mutagen.aac import AAC

        audio = await asyncio.to_thread(mutagen.File, path, easy=True)
        if audio is not None and getattr(audio, "info", None):
            duration = float(audio.info.length)
            title = _tag_value(audio, "title")
            album = _tag_value(audio, "album")
            editable = not isinstance(audio, AAC)
    except Exception:
        pass
    probe = shutil.which("ffprobe")
    if probe:
        command = [probe, "-v", "error", "-protocol_whitelist", "file,pipe", "-show_entries", "format=duration", "-of", "json", str(path)]
        process = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            output, _ = await asyncio.wait_for(process.communicate(), timeout=20)
        except asyncio.TimeoutError:
            process.kill()
            await process.communicate()
            raise ImportProblem("Audio validation timed out.") from None
        try:
            if process.returncode:
                raise ValueError
            duration = float(json.loads(output)["format"]["duration"])
        except (ValueError, KeyError, TypeError):
            raise ImportProblem("This file cannot be read as audio.") from None
    if duration is None or not math.isfinite(duration) or duration <= 0:
        raise ImportProblem("This file has no readable audio duration.")
    decoder = shutil.which("ffmpeg")
    if decoder:
        process = await asyncio.create_subprocess_exec(
            decoder, "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", str(path), "-t", "3", "-f", "null", "-",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, errors = await asyncio.wait_for(process.communicate(), timeout=20)
        except asyncio.TimeoutError:
            process.kill()
            await process.communicate()
            raise ImportProblem("Audio decoding timed out.") from None
        if process.returncode or errors.strip():
            raise ImportProblem("The audio sample could not be decoded cleanly.")
    return {"name": title or Path(filename).stem, "album": album, "tags_editable": editable,
            "duration": round(duration, 2)}


def _write_audio_tags(path: Path, edits: dict, defaults=None) -> None:
    """Apply edits, preserve unrelated tags, and verify explicit changes on disk."""
    import mutagen
    from mutagen.apev2 import APEv2
    from mutagen.id3 import ID3, Frames

    try:
        audio = mutagen.File(path, easy=True)
        if audio is None:
            raise ValueError("Unknown tag format")
        if audio.tags is None:
            audio.add_tags()
        changes = {key: value for key, value in (defaults or {}).items() if not _tag_value(audio, key)}
        changes.update(edits)
        for key, value in changes.items():
            if isinstance(audio.tags, ID3):
                frame = _ID3_KEYS[key]
                audio.tags.delall(frame)
                if value:
                    audio.tags.add(Frames[frame](encoding=3, text=[value]))
            elif value:
                audio[key] = value if isinstance(audio.tags, APEv2) else [value]
            elif key in audio:
                del audio[key]
        if changes:
            audio.save()
        if edits:
            saved = mutagen.File(path, easy=True)
            if any(_tag_value(saved, key) != value for key, value in edits.items()):
                raise ValueError("Tag read-back mismatch")
    except Exception as error:
        raise UploadTagProblem("tag_write_failed") from error


def _fill_missing_tags(path: Path, title: str, track_name: str, number: int, edits=None) -> None:
    defaults = {"title": track_name, "album": title, "artist": "English Listening",
                "albumartist": "English Listening", "tracknumber": str(number)}
    try:
        _write_audio_tags(path, edits or {}, defaults)
    except UploadTagProblem as error:
        if edits:
            raise
        log_event("import.tag_supplement_failed", level="DEBUG", error_type=type(error).__name__)


def _playlist_bytes(job: dict, order: list[str]) -> bytes:
    """Build canonical M3U8 bytes, also usable for a guarded owned-file repair."""
    by_id = {track["id"]: track for track in job["tracks"]}
    lines = ["#EXTM3U", "#PLAYLIST:" + job["title"]]
    for track_id in order:
        item = by_id[track_id]
        label = " ".join(item["name"].split())[:1000]
        relative = (Path("imports") / job["id"] / job["files"][track_id]).as_posix()
        # MA decodes %20 in parse_m3u, then URL-decodes once while resolving.
        # Escaping '%' too preserves literal percent-encoded filenames.
        lines.extend([f"#EXTINF:{int(item['duration'])},{label}", quote(relative, safe="/")])
    # The provider detects charset even for .m3u8; make UTF-8 explicit.
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


class Importer:
    def __init__(self, audio_root: Path, staging_root: Path, ma, provider_id: str, store, *, writer=None, native=False):
        self.audio_root = Path(audio_root).resolve()
        self.staging_root = Path(staging_root).resolve()
        self.ma = ma  # Existing artwork and read-only catalog routes.
        self.writer: MediaWriter = writer or MusicAssistantWriter(ma)
        self.media: MediaCatalog = MusicAssistantCatalog(ma)
        self.provider_id = provider_id
        self.store = store
        self.on_catalog_change = None
        self._commit_lock = asyncio.Lock()
        self._active_jobs: set[str] = set()
        self.native = native
        if not native:
            self.audio_root.mkdir(parents=True, exist_ok=True)
        self.staging_root.mkdir(parents=True, exist_ok=True, mode=0o700)

    async def can_upload(self):
        """Verify both ends of the mapping before accepting household audio."""
        if not self.native:
            return True
        if not self.provider_id.startswith("filesystem_local--"):
            return False
        try:
            async with asyncio.timeout(8):
                return await self._probe_share()
        except (OSError, TimeoutError, RuntimeError, ValueError):
            log_event("import.share_unavailable", level="WARNING")
            return False

    async def _probe_share(self):
        # Use a shipped public clip with a fresh name. A cached MA row, the wrong
        # provider or an unmounted share must not validate the destination.
        path = self.audio_root / ("cc-probe-" + uuid.uuid4().hex + ".mp3")
        def create():
            with path.open("xb") as out:
                out.write((Path(__file__).parent / "static/announcements/en-start.mp3").read_bytes())

        writing = asyncio.create_task(asyncio.to_thread(create))
        try:
            await asyncio.shield(writing)
            row = await self.media.item("track", self.provider_id, path.name)
            return bool(isinstance(row, dict) and row.get("available") is not False and any(
                m.get("provider_instance") == self.provider_id and m.get("item_id") == path.name
                and m.get("available") is not False for m in row.get("provider_mappings", [])))
        finally:
            # Cancellation must not leave a late write on the share.
            try:
                await writing
            finally:
                if not writing.cancelled() and not isinstance(writing.exception(), FileExistsError):
                    await asyncio.to_thread(path.unlink, missing_ok=True)

    def _save(self, job: dict) -> None:
        self.store.set(JOB_PREFIX + job["id"], job)

    def job(self, job_id: str) -> dict:
        if not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise ImportProblem("This import does not exist.")
        job = self.store.get(JOB_PREFIX + job_id)
        if not job:
            raise ImportProblem("This import does not exist or has expired.")
        return job

    async def _remove_stage(self, job_id: str) -> None:
        directory = self.staging_root / job_id
        if directory.is_symlink():
            directory.unlink()
        elif directory.exists():
            await asyncio.to_thread(shutil.rmtree, directory)

    @staticmethod
    def _discardable(job: dict) -> bool:
        return job.get("status") in {"preview", "invalid"} and not any(job.get(key) for key in ("committed_order", "files_moved", "playlist_filename", "playlist"))

    @_audit_import("discard")
    async def discard(self, job_id: str) -> None:
        async with self._commit_lock:
            job = self.job(job_id)
            if job_id in self._active_jobs or not self._discardable(job):
                raise ImportProblem("This import has already started. Its files and recovery information have been preserved.")
            await self._remove_stage(job_id)
            self.store.delete(JOB_PREFIX + job_id)

    async def cleanup_expired(self, now: float | None = None) -> int:
        """Remove abandoned previews only; retain every started/published job."""
        now = time.time() if now is None else now
        removed = 0
        async with self._commit_lock:
            for key, job in self.store.items(JOB_PREFIX).items():
                job_id = job.get("id", "")
                if not re.fullmatch(r"[0-9a-f]{32}", job_id) or job_id in self._active_jobs:
                    continue
                if not self._discardable(job) or now - job.get("created_at", now) < 24 * 3600:
                    continue
                await self._remove_stage(job_id)
                self.store.delete(key)
                removed += 1
        if removed:
            log_event("import.previews_expired", removed_count=removed)
        return removed

    @_audit_import("prepare")
    async def prepare(self, job_id: str, uploads: list[dict], title: str = "") -> dict:
        if not uploads:
            raise ImportProblem("Choose audio files or a ZIP archive first.")
        if not title:
            title = Path(uploads[0]["name"]).stem if len(uploads) == 1 else "New collection"
        title = clean_title(title)
        directory = self.staging_root / job_id
        files, ignored = await asyncio.to_thread(_extract_sources, uploads, directory / "prepared")
        job = {"id": job_id, "title": title, "status": "checking", "tracks": [], "errors": [], "ignored_count": ignored,
               "created_at": time.time(), "files": {}, "message": "Checking audio files."}
        self._save(job)
        for item in files:
            path = Path(item["path"])
            try:
                metadata = await inspect_audio(path, item["relative"])
            except ImportProblem as error:
                job["errors"].append({"filename": item["relative"], "error": str(error)})
                self._save(job)
                continue
            track_id = hashlib.sha256(item["relative"].encode()).hexdigest()[:20]
            job["files"][track_id] = item["relative"]
            job["tracks"].append({"id": track_id, "filename": item["relative"], **metadata})
            self._save(job)
        if not job["tracks"]:
            job["status"] = "invalid"
            job["message"] = "No readable audio files were found."
        else:
            job["status"] = "preview"
            job["message"] = "Review the order, then import the collection."
        self._save(job)
        # The prepared copies are sufficient for preview, commit and retries.
        # Free large original ZIPs immediately rather than retaining both copies.
        await asyncio.to_thread(shutil.rmtree, directory / "incoming", True)
        return public_job(job)

    async def _playlist_items(self, uri: str) -> list:
        try:
            return await self.media.tracks(uri)
        except Exception as error:
            raise ImportProblem("The playlist cannot be checked right now. Try again shortly.") from error

    async def publish_audio(self, job_id: str, edits=None) -> dict[str, str]:
        """Publish a validated batch once, without creating a second playlist.

        The receipt only maps staged IDs to MA track URIs. MA remains the media
        catalog; abandoning a published batch never deletes reusable audio.
        """
        if not await self.can_upload():
            raise UploadTagProblem("shared_folder_required")
        async with self._commit_lock:
            job = self.job(job_id)
            edits = edits or {}
            destination = self.audio_root / "imports" / job_id
            if (destination.exists() or job.get("audio_uris")) and edits != job.get("audio_edits", {}):
                raise UploadTagProblem("upload_already_published")
            if job.get("audio_uris"):
                return job["audio_uris"]
            if job.get("committed_order") or job.get("playlist") or not job.get("tracks"):
                raise ImportProblem("This upload cannot be used by the playlist editor.")
            job.update(status="publishing_audio", audio_only=True, audio_edits=edits)
            self._save(job)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                try:
                    marker = json.loads((destination / ".import-manifest.json").read_text())
                except (OSError, ValueError):
                    marker = {}
                if (destination.is_symlink() or marker != {"job_id": job_id, "files": list(job["files"].values())}
                        or any((destination / p).is_symlink() or not (destination / p).is_file()
                               for p in job["files"].values())):
                    raise ImportProblem("The import destination already exists. No files were replaced.")
            else:
                building = destination.parent / (".upload-" + job_id)
                if building.exists():
                    await asyncio.to_thread(shutil.rmtree, building)
                await asyncio.to_thread(self._copy_valid_files, job, self.staging_root / job_id / "prepared", building)
                try:
                    for index, track in enumerate(job["tracks"], 1):
                        path = building / job["files"][track["id"]]
                        await asyncio.to_thread(_fill_missing_tags, path, job["title"], track["name"],
                                                index, edits.get(track["id"]))
                except UploadTagProblem:
                    await asyncio.to_thread(shutil.rmtree, building)
                    job.update(status="preview", audio_edits={})
                    self._save(job)
                    raise
                os.rename(building, destination)
            job["files_moved"] = True
            self._save(job)
            resolved = {}
            for track in job["tracks"]:
                relative = Path("imports") / job_id / job["files"][track["id"]]
                try:
                    item = await self.media.item("track", self.provider_id, relative.as_posix())
                except PlaybackError as exc:
                    if getattr(exc, "category", None) != "track_unreadable":
                        raise
                    raise UploadProblem("upload_unreadable") from exc
                if not item or not item.get("uri") or item.get("available") is False:
                    raise UploadProblem("upload_unreadable")
                resolved[track["id"]] = item["uri"]
            tasks = await self.writer.sync(self.provider_id, ["track"])
            # MA may merge uploaded tracks with existing library identities.
            # Wait for that indexing before the editor resolves canonical URIs.
            for task in tasks or []:
                deadline = time.monotonic() + 90
                while True:
                    current = await self.writer.task(task["id"])
                    if current.get("status") == "success":
                        break
                    if current.get("status") in {"failed", "cancelled", "partial_success"} or time.monotonic() >= deadline:
                        raise ImportProblem("Music Assistant has not finished indexing the uploaded audio. Retry shortly.")
                    await asyncio.sleep(.25)
            job.update(status="audio_ready", audio_uris=resolved)
            self._save(job)
            await self._remove_stage(job_id)
            return resolved

    async def _wait_playlist(self, uri: str, count: int, timeout: float = 90) -> list:
        deadline = time.monotonic() + timeout
        while True:
            tracks = await self._playlist_items(uri)
            if len(tracks) == count:
                return tracks
            if len(tracks) > count:
                raise ImportProblem("The playlist contains unexpected extra tracks. It was not imported again.")
            if time.monotonic() >= deadline:
                raise ImportProblem("Music Assistant is still preparing the playlist. Retry this import shortly; it will not create a duplicate.")
            await asyncio.sleep(1)

    def _reserve_playlist(self, job: dict) -> Path:
        if job.get("playlist_filename"):
            return self.audio_root / job["playlist_filename"]
        stem = job["title"]
        for number in range(1, 10000):
            name = stem + ("" if number == 1 else f" ({number})") + ".m3u8"
            path = self.audio_root / name
            reservation = self.audio_root / ("." + name + ".el-reserved")
            if path.exists():
                continue
            try:
                with reservation.open("x") as stream:
                    stream.write(job["id"])
            except FileExistsError:
                continue
            job["playlist_filename"] = name
            self._save(job)
            return path
        raise ImportProblem("Choose another collection name; too many collections use this name.")

    @staticmethod
    def _copy_valid_files(job: dict, prepared: Path, building: Path) -> None:
        building.mkdir(parents=True, exist_ok=False)
        for relative in job["files"].values():
            target = building / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(prepared / relative, target)
        marker = {"job_id": job["id"], "files": list(job["files"].values())}
        (building / ".import-manifest.json").write_text(json.dumps(marker))

    async def _publish_playlist(self, job: dict, order: list[str]) -> Path:
        path = self._reserve_playlist(job)
        content = _playlist_bytes(job, order)
        expected = hashlib.sha256(content).hexdigest()
        if path.exists():
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ImportProblem("The playlist file has changed. No existing content was replaced.")
            job["playlist_sha256"] = expected
            job["playlist_encoding"] = "urlencoded-utf8-bom"
            self._save(job)
            return path
        temporary = path.parent / ("." + path.name + "." + job["id"] + ".tmp")
        temporary.write_bytes(content)
        try:
            # Linking a complete sibling file publishes it atomically and refuses
            # to overwrite a file another importer or user created meanwhile.
            os.link(temporary, path)
        except FileExistsError:
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ImportProblem("A collection with this filename was added meanwhile. No files were replaced.") from None
        finally:
            temporary.unlink(missing_ok=True)
        job["playlist_sha256"] = expected
        job["playlist_encoding"] = "urlencoded-utf8-bom"
        self._save(job)
        return path

    async def _wait_library_playlist(self, filename: str, expected_count: int, timeout: float = 120) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            try:
                playlist = await self.media.item("playlist", self.provider_id, filename)
                uri = playlist.get("uri", "")
                if uri.startswith("library://playlist/"):
                    tracks = await self.media.tracks(uri)
                    if len(tracks) == expected_count:
                        return playlist
                    if len(tracks) > expected_count:
                        raise ImportProblem("The playlist contains unexpected extra tracks. No second playlist was created.")
            except ImportProblem:
                raise
            except Exception:
                pass  # A source sync may still be registering the new files.
            if time.monotonic() >= deadline:
                raise ImportProblem("Music Assistant is still indexing this collection. Retry shortly; it will use the same playlist.")
            await asyncio.sleep(1)

    @_audit_import("commit")
    async def commit(self, job_id: str, title: str, order: list[str]) -> dict:
        started = time.monotonic()
        if not await self.can_upload():
            raise UploadTagProblem("shared_folder_required")
        async with self._commit_lock:
            job = self.job(job_id)
            if job.get("audio_only"):
                raise ImportProblem("This upload belongs to the playlist editor.")
            if job["status"] == "ready":
                log_event("import.commit_reused", level="DEBUG", outcome="succeeded",
                          track_count=len(job.get("tracks", [])), error_count=len(job.get("errors", [])),
                          ignored_count=job.get("ignored_count", 0),
                          elapsed_ms=round((time.monotonic()-started)*1000, 3))
                return public_job(job)
            if job["status"] == "invalid":
                raise ImportProblem("This import has no readable audio files.")
            title = clean_title(title or job["title"])
            expected = [track["id"] for track in job["tracks"]]
            if not isinstance(order, list) or len(order) != len(expected) or set(order) != set(expected):
                raise ImportProblem("The audio order is incomplete or contains duplicates. Refresh the preview.")
            if job.get("committed_order") and (job["committed_order"] != order or job["title"] != title):
                raise ImportProblem("This import has already started. Keep the confirmed name and order when retrying.")
            job.update(status="importing", title=title, committed_order=order, message="Adding audio to your library.")
            self._save(job)
            try:
                destination = self.audio_root / "imports" / job_id
                if not job.get("files_moved"):
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    prepared = self.staging_root / job_id / "prepared"
                    if destination.exists():
                        marker_path = destination / ".import-manifest.json"
                        try:
                            marker = json.loads(marker_path.read_text())
                        except (OSError, ValueError):
                            marker = {}
                        if destination.is_symlink() or marker.get("job_id") != job_id or any(not (destination / relative).is_file() for relative in job["files"].values()):
                            raise ImportProblem("The import destination already exists. No files were replaced.")
                    elif not prepared.is_dir():
                        raise ImportProblem("The uploaded files are no longer available. Upload the collection again.")
                    else:
                        building = destination.parent / (".upload-" + job_id)
                        if building.exists():
                            shutil.rmtree(building)
                        await asyncio.to_thread(self._copy_valid_files, job, prepared, building)
                        os.rename(building, destination)
                    job["files_moved"] = True
                    self._save(job)
                if not job.get("resolved_uris"):
                    resolved = []
                    by_id = {track["id"]: track for track in job["tracks"]}
                    for index, track_id in enumerate(order, 1):
                        relative = Path("imports") / job_id / job["files"][track_id]
                        path = self.audio_root / relative
                        await asyncio.to_thread(_fill_missing_tags, path, title, by_id[track_id]["name"], index)
                        track = await self.media.item("track", self.provider_id, relative.as_posix())
                        if not track or track.get("available") is False:
                            raise ImportProblem("Music Assistant could not read one of the imported files. Retry after checking the file.")
                        resolved.append(track.get("uri") or self.provider_id + "://track/" + quote(relative.as_posix(), safe="/"))
                    job["resolved_uris"] = resolved
                    self._save(job)
                playlist_path = await self._publish_playlist(job, order)
                job["message"] = "Music Assistant is indexing the new collection."
                self._save(job)
                await self.writer.sync(self.provider_id, ["track", "playlist"])
                playlist = await self._wait_library_playlist(playlist_path.name, len(order))
                job.update(status="ready", message="The collection is ready to use.", playlist=playlist)
                self._save(job)
                reservation = playlist_path.parent / ("." + playlist_path.name + ".el-reserved")
                if reservation.is_file() and reservation.read_text() == job_id:
                    reservation.unlink()
                if self.on_catalog_change:
                    try:
                        result = self.on_catalog_change()
                        if inspect.isawaitable(result):
                            await result
                    except Exception as error:
                        log_event("import.catalog_refresh_failed", level="WARNING", error_type=type(error).__name__,
                                  throttle_key="import:catalog:"+opaque_id(job_id), throttle_seconds=30)
                await asyncio.to_thread(shutil.rmtree, self.staging_root / job_id, True)
                log_event("import.committed", outcome="succeeded",
                          track_count=len(job.get("tracks", [])), error_count=len(job.get("errors", [])),
                          ignored_count=job.get("ignored_count", 0),
                          elapsed_ms=round((time.monotonic()-started)*1000, 3))
                return public_job(job)
            except ImportProblem as error:
                job.update(status="retry", message=str(error))
                self._save(job)
                raise
            except Exception as error:
                job.update(status="retry", message="The import is not finished yet. Retry shortly; your uploaded files are preserved.")
                self._save(job)
                raise ImportProblem(job["message"]) from error


def setup_import_routes(app: web.Application, importer: Importer, *, page_path="/") -> None:
    async def page(request: web.Request) -> web.Response:
        filename = "library.html" if page_path == "/library" else "import.html"
        content = (Path(__file__).parent / "static" / filename).read_text()
        if page_path == "/library":
            if importer.native:
                content = content.replace('<html ', '<html data-native="true" ', 1)
            # The shared HA import page has no standalone static asset route.
            # Only local mode receives app-icon metadata.
            content = content.replace("<!-- APP_ICONS -->", '''<meta name="theme-color" content="#009ac7">
  <link rel="icon" type="image/png" sizes="16x16" href="/static/icons/favicon-16.png">
  <link rel="icon" type="image/png" sizes="32x32" href="/static/icons/favicon-32.png">
  <link rel="icon" type="image/svg+xml" sizes="any" href="/static/icons/favicon.svg">
  <link rel="apple-touch-icon" sizes="180x180" href="/static/icons/apple-touch-icon.png">''')
        return web.Response(text=content, content_type="text/html", headers={"Cache-Control": "no-store"})

    async def catalog(request: web.Request) -> web.Response:
        try:
            refresh = request.app.get("refresh_catalog")
            items = await refresh() if refresh else await importer.ma.catalog()
            if page_path == "/library":
                created = await asyncio.to_thread(importer.store.created_playlist_uris)
                items = [{**item, "created_by_listening": item["uri"] in created} for item in items]
            return web.json_response(items)
        except Exception:
            return web.json_response({"error": "The music library is unavailable. Try again shortly."}, status=503)

    async def playlist_tracks(request: web.Request) -> web.Response:
        uri = request.query.get("uri", "")
        try:
            known = {item["uri"] for item in await importer.ma.catalog()}
            if uri not in known:
                raise ImportProblem("This playlist is no longer available.")
            items = await importer._playlist_items(uri)
            return web.json_response([{"name": item.get("name", "Audio"), "duration": item.get("duration", 0)} for item in items])
        except ImportProblem as error:
            return web.json_response({"error": str(error)}, status=400)
        except Exception:
            return web.json_response({"error": "The playlist could not be loaded. Try again shortly."}, status=503)

    async def upload(request: web.Request) -> web.Response:
        if not await importer.can_upload():
            return web.json_response({"library_error": "shared_folder_required"}, status=409)
        job_id = uuid.uuid4().hex
        incoming = importer.staging_root / job_id / "incoming"
        incoming.mkdir(parents=True, mode=0o700)
        importer._active_jobs.add(job_id)
        received = 0
        uploads = []
        title = ""
        try:
            reader = await request.multipart()
            count = 0
            while part := await reader.next():
                count += 1
                if count > MAX_ARCHIVE_ENTRIES:
                    raise ImportProblem("There are too many files in this upload.")
                if part.name == "title" and not part.filename:
                    raw = bytearray()
                    while chunk := await part.read_chunk(CHUNK_SIZE):
                        raw.extend(chunk)
                        if len(raw) > 1024:
                            raise ImportProblem("The collection name is too long.")
                    title = raw.decode("utf-8")
                    continue
                if part.name != "files" or not part.filename:
                    raise ImportProblem("Choose audio files or a ZIP archive.")
                safe_relative_name(part.filename)
                if page_path == "/library" and Path(part.filename).suffix.lower() not in AUDIO_EXTENSIONS:
                    raise ImportProblem("Choose audio files. ZIP archives are not supported.")
                path = incoming / (str(len(uploads)) + Path(part.filename).suffix.lower())
                with path.open("xb") as output:
                    while chunk := await part.read_chunk(CHUNK_SIZE):
                        received += len(chunk)
                        if received > MAX_UPLOAD_BYTES:
                            raise ImportProblem("Upload at most 1 GB at a time.")
                        output.write(chunk)
                uploads.append({"path": str(path), "name": part.filename})
            result = await importer.prepare(job_id, uploads, title)
            return web.json_response(result, status=201)
        except (ImportProblem, UnicodeError, ValueError, AssertionError) as error:
            if not isinstance(error, ImportProblem):
                error = ImportProblem("The upload could not be read. Choose the files and try again.")
            shutil.rmtree(incoming.parent, ignore_errors=True)
            importer.store.delete(JOB_PREFIX + job_id)
            body = {"error": str(error)}
            if str(error) == "Choose audio files. ZIP archives are not supported.":
                body["library_error"] = "audio_files_only"
            return web.json_response(body, status=400)
        except (ConnectionError, asyncio.CancelledError):
            shutil.rmtree(incoming.parent, ignore_errors=True)
            importer.store.delete(JOB_PREFIX + job_id)
            raise
        except Exception as error:
            shutil.rmtree(incoming.parent, ignore_errors=True)
            importer.store.delete(JOB_PREFIX + job_id)
            log_event("import.upload_failed", level="WARNING", job_id=opaque_id(job_id),
                      error_type=type(error).__name__, category="upload_preparation")
            return web.json_response({"error": "The upload could not be processed. Check the available storage and try again."}, status=503)
        finally:
            importer._active_jobs.discard(job_id)

    async def status(request: web.Request) -> web.Response:
        try:
            return web.json_response(public_job(importer.job(request.match_info["job_id"])))
        except ImportProblem as error:
            return web.json_response({"error": str(error)}, status=404)

    async def commit(request: web.Request) -> web.Response:
        try:
            data = await request.json()
            result = await importer.commit(request.match_info["job_id"], data.get("title", ""), data.get("order", []))
            return web.json_response(result)
        except ImportProblem as error:
            return web.json_response({"error": str(error)}, status=409)
        except (ValueError, TypeError, AttributeError):
            return web.json_response({"error": "The import request is invalid. Refresh the preview."}, status=400)

    async def discard(request: web.Request) -> web.Response:
        try:
            job_id = request.match_info["job_id"]
            importer.job(job_id)
        except ImportProblem as error:
            return web.json_response({"error": str(error)}, status=404)
        try:
            await importer.discard(job_id)
            return web.json_response({"discarded": True})
        except ImportProblem as error:
            return web.json_response({"error": str(error)}, status=409)

    cleanup_task = None

    async def cleanup_loop() -> None:
        while True:
            await asyncio.sleep(3600)
            try:
                await importer.cleanup_expired()
            except Exception as error:
                log_event("import.cleanup_failed", level="WARNING", error_type=type(error).__name__,
                          throttle_key="import:cleanup", throttle_seconds=300)

    async def start_cleanup(application: web.Application) -> None:
        nonlocal cleanup_task
        await importer.cleanup_expired()
        cleanup_task = asyncio.create_task(cleanup_loop(), name="import-preview-cleanup")

    async def stop_cleanup(application: web.Application) -> None:
        if cleanup_task:
            cleanup_task.cancel()
            await asyncio.gather(cleanup_task, return_exceptions=True)

    app.router.add_get(page_path, page)
    app.router.add_get("/api/playlists", catalog)
    app.router.add_get("/api/playlist-tracks", playlist_tracks)
    app.router.add_post("/api/uploads", upload)
    app.router.add_get("/api/imports/{job_id}", status)
    app.router.add_delete("/api/imports/{job_id}", discard)
    app.router.add_post("/api/imports/{job_id}/commit", commit)
    app.on_startup.append(start_cleanup)
    app.on_cleanup.append(stop_cleanup)
