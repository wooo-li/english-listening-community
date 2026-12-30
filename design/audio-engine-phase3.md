# Virtual audio playback · 5.2 local preview

## Automatic activation

Standalone 5.2 servers always use continuous playback for eligible local MP3s.
There is no user setting. Browser receivers and Home Assistant retain their
existing paths. MA still handles files outside the supported playback window.

The official Server image includes FFprobe and FFmpeg. Building the image
runs `python -m listening --check-audio` with no household or audio output.
The same offline check runs before first setup and on standalone container
startup. An unusable tool or a failed MP3 decode prevents readiness.
The 5.2 Compose worker checks the target image before stopping the old service.
Older workers rely on the startup health check during the trial. A failed trial
returns to the previous pair. Playback requests never retry the tool check.
The stream uses the same callback origin as announcements.

### Native audio runtime

The installer and the signed web update carry the same one-file program.
Its private archive contains both executables, the exact upstream source,
license and build recipe. No additional component is advertised to older
launchers. No separate updater, speaker install, PATH change or first-boot
download is needed. The existing 95 MiB program limit still applies.

Each service process checks the embedded digest, filenames, architecture,
tool versions and a real MP3 decode before reporting healthy. The same
check runs in the paired update probe before a switch. Failure stops staging
or rejects the trial and restores the previous program with its own tools.
`--check-audio` runs this check without opening a household. The build
uses `tools/build_audio.sh` and pinned FFmpeg source. An offline builder
may set `CC_FFMPEG_SOURCE` to the same verified tar.xz file. Windows uses
MSYS2 UCRT64 with make and GCC, by default under `C:\msys64` (override
with `CC_MSYS2`). Apple silicon uses Apple Clang and Linux uses GCC.
Run `--export-audio-source NEW_DIRECTORY` on the server binary for details.

## Playback and recovery

The coordinator checks the current plan's frozen order and obtains local files
through the existing upload manifest and provider checks. For pre-5.2 snapshots
it may refresh MA references by exact library URI without changing the saved
order. Nonlocal sources, an unavailable callback, unsupported audio, managed
browser receivers and a batch that cannot cover the time budget fall back to
the standard path. A playlist round refresh still belongs to Listening Core.

One MA builtin track contains optional opening audio, the timed body and an
optional end or completion message. The queue identity belongs to MA. Source
positions, repeat numbers, the session date and history belong to Listening Core.
Only a current, owned position observation can advance listening time. The
coordinator maps the observation back to a source checkpoint. A service restart
must never write the composite stream position into the original track.

Each stream uses a fresh, unguessable capability. MA must fetch it without the
household cookie. The URL grants access to that stream until replaced, revoked
or expired. Treat it as private, including in MA diagnostics. The server does
not store the URL in the household checkpoint. No file path is accepted in the
route. HEAD, arbitrary single byte ranges and disconnects during probing are
supported. Unserved data from a revoked resource is discarded. Audio already
buffered by a receiver cannot be retracted by the HTTP server.

Seek and skip replace the owned queue item and keep the remaining budget.
In-process resume can reuse the previous timeline at its exact offset, including
a partially played fade. An unconfirmed play request never triggers a second
play. A failed decode, stalled stream or lost output preserves confirmed progress.
When the reported duration is reached, allow the queue to drain its closing cue.
Only an owned item still reporting playback after the eight-second drain window
gets a pause command. The ordinary path remains available to the next session.

## Local checks

- With project dependencies installed, run `python -m unittest discover -s tests -v`.
  FFmpeg and FFprobe are needed for the real audio tests.
- Run `npm run test:ui -- tests/ui/standalone-ui.spec.js -g 'audio engine phases'`
  for English and Simplified Chinese phase labels on mobile and desktop.
- From the checkout, run the optional MA integration check with the cached test
  image in a disposable offline container. The script starts MA in a temporary
  directory and simulates the speaker, clock and output commands. It compares
  real queue and decoder output before and after pause, resume, seek and skip.
  This does not verify device buffering or audible output.

```sh
docker run --rm --pull=never --network=none --read-only --cap-drop=ALL \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=256m \
  --mount "type=bind,source=$PWD,target=/source,readonly" -w /source \
  -e PYTHONPATH=/source:/source/tests -e OPENBLAS_NUM_THREADS=1 \
  --entrypoint /app/venv/bin/python ghcr.io/music-assistant/server:2.10.9 \
  -B validation/manual/virtual_audio_ma.py
```

## Follow-up before release

See the [local acceptance record](../validation/audio-engine-5.2.md) for the
Windows and Zeppelin results. The [release checklist](../validation/release-pipeline-v5.md#audio-engine-52-follow-up)
tracks remaining native packaging and release checks. No physical output
is part of the automated tests.
