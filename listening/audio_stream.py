"""One revocable, range-readable PCM stream for the current MA queue item."""

import asyncio
import re
import secrets
import struct
import time
from dataclasses import dataclass

from aiohttp import web

from cuckoocue.audio_engine.mp3 import FRAME_BYTES, RATE, DecodeError

from .eventlog import get_log_context, log_event

PREFIX = "/audio-session/"


def wav_header(frames):
    size = frames * FRAME_BYTES
    if not 0 < size <= 0xFFFFFFFF - 36:
        raise DecodeError("Audio is too long for a WAV resource.")
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        2,
        RATE,
        RATE * FRAME_BYTES,
        FRAME_BYTES,
        16,
        b"data",
        size,
    )


def byte_range(value, size):
    """Return an exclusive end, including for suffix and open-ended ranges."""
    if value is None:
        return 0, size
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", value)
    if match:
        a, b = match.groups()
        start = int(a) if a else max(0, size - int(b or 0))
        stop = min(size, int(b) + 1) if a and b else size
        if start < stop:
            return start, stop
    raise web.HTTPRequestRangeNotSatisfiable(headers={"Content-Range": f"bytes */{size}"})


@dataclass(repr=False)
class Stream:
    token: str
    expires: float
    renderer: object
    timeline: object
    header: bytes
    offset: int
    published: float
    context: dict
    requested: bool = False
    sent: bool = False
    failed: bool = False


class AudioStreams:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.current = None
        self._slots = asyncio.Semaphore(3)

    def publish(self, origin, renderer, timeline, offset=0):
        token = secrets.token_urlsafe(32)
        now = self.clock()
        context = get_log_context()
        self.current = Stream(
            token,
            now + 1200 + timeline.frames / RATE,
            renderer,
            timeline,
            wav_header(timeline.frames - offset),
            offset,
            now,
            {key: context[key] for key in ("plan_id", "session_id", "start_attempt_id", "origin_request_id")
             if key in context},
        )
        return f"builtin://track/{origin.rstrip('/')}{PREFIX}{token}.wav"

    def revoke(self):
        self.current = None

    def _live(self, resource):
        return resource is self.current and not resource.failed and self.clock() < resource.expires

    def _mark(self, resource, event, offset):
        now = self.clock()
        log_event(event, **resource.context, monotonic=round(now, 3), byte_offset=offset,
                  since_publish_ms=round((now - resource.published) * 1000, 3))

    async def serve(self, request):
        resource = self.current
        token = request.match_info["token"]
        if (
            not resource
            or not token.isascii()
            or not secrets.compare_digest(resource.token, token)
            or not self._live(resource)
        ):
            raise web.HTTPGone()
        header = resource.header
        size = len(header) + (resource.timeline.frames - resource.offset) * FRAME_BYTES
        raw = request.headers.get("Range")
        start, stop = byte_range(raw, size)
        headers = {
            "Content-Type": "audio/wav",
            "Accept-Ranges": "bytes",
            "Content-Length": str(stop - start),
            "Cache-Control": "no-store, private",
        }
        if raw:
            headers["Content-Range"] = f"bytes {start}-{stop - 1}/{size}"
        response = web.StreamResponse(status=206 if raw else 200, headers=headers)
        if request.method == "HEAD":
            return response
        if not resource.requested:
            resource.requested = True
            self._mark(resource, "audio.first_request", start)
        async with self._slots:
            if not self._live(resource):
                raise web.HTTPGone()
            await response.prepare(request)
            try:
                if start < len(header):
                    await response.write(header[start:stop])
                begin = max(0, start - len(header))
                end = stop - len(header)
                if end > begin:
                    first = begin // FRAME_BYTES
                    chunks = resource.renderer.chunks(
                        resource.timeline,
                        resource.offset + first,
                        resource.offset + (end + FRAME_BYTES - 1) // FRAME_BYTES,
                    )
                    offset = first * FRAME_BYTES
                    while offset < end and self._live(resource):
                        block = await asyncio.to_thread(next, chunks, None)
                        if not block:
                            raise DecodeError("Unexpected end of audio stream.")
                        if not self._live(resource):
                            break
                        await response.write(block[max(0, begin - offset) : end - offset])
                        # MA can probe the header or read ahead of the actual speaker.
                        if not resource.sent:
                            resource.sent = True
                            self._mark(resource, "audio.first_pcm", len(header) + begin)
                        offset += len(block)
                if self._live(resource):
                    await response.write_eof()
                    return response
            except (DecodeError, ValueError, OSError) as error:
                if not isinstance(error, ConnectionError):
                    resource.failed = True
            # Never complete a revoked or failed request with silence or data
            # from the next generation. MA may close its own probe at any time.
            if request.transport:
                request.transport.close()
            return response
