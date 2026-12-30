# Virtual audio playback · 5.2 local preview

## Enabling a test instance

The default remains the existing MA playback path. Set `CUCKOOCUE_AUDIO_ENGINE=1`
in the **server** environment before starting an isolated local household. Unset it
and restart that instance to revert. No account, database or plan migration is needed.
The experimental path uses the same callback origin as announcements. The speaker
volume setting does not change.

Only the standalone household service accepts the opt-in. It needs FFprobe and
FFmpeg with MP3, PCM and pipe support. The standard server container already
provides them. Native preview builds contain the Python modules, but do not ship
an approved pair of audio tools. The preview can use compatible tools already
available to the server process. Never copy a developer's local tools into a release.
A native release needs reviewed, platform-specific component inputs and a packaging
and update rehearsal before enabling this feature by default.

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

Use the [release checklist](../validation/release-pipeline-v5.md#audio-engine-52-follow-up)
for the native Windows trial and real speaker acceptance. No physical output
is part of the automated tests. In particular, the 20-second English Zeppelin
test at 38% requires a listener, a separate plan and explicit permission.
