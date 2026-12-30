# Audio Engine 5.2 local acceptance

Tested branch `feature/5.2-audio-timeline`, commits `12c4870` and `c3985a7`.
Native preview version `5.2.0.dev1`. No public release or household deployment.

## Verified locally

- Python 3.13.5 on macOS arm64 ran 1,044 tests with the historical 5.1.2
  launcher baseline required. 1,041 passed. One Win32-specific test and two
  release operator handoff tests were skipped. Wheel, source distribution
  and isolated installed-package checks passed.

- [Reproducible MA 2.10.9 check](../design/audio-engine-phase3.md): disposable
  MA server, built-in provider, queue, decoder and loopback HTTP stream. Player
  commands and the output clock were simulated. Each of the eight loads
  produced exactly one queue item. All decoded PCM bytes matched the local
  reference. Before any playback observation the full prefetch counted zero.
- Both languages used 20 seconds of body audio. Listen for four seconds,
  pause, resume for one, seek to eight seconds, listen for one, skip, then
  listen for the remaining 14 seconds. History was 20 seconds and the saved
  position was 11 seconds into the second track. The original one-frame error
  after a fractional-length opening message is covered by a regression test.
- A separate uninterrupted 20-second test crosses a track boundary at second
  18. The timed checkpoint goes back to second 17 in the previous track.
  A completed plan stays complete, including a pause in its closing message.
- Real upload manifest resolution, expired addresses, arbitrary byte ranges,
  revoking an in-flight decode, missing decoder, invalid source, lost output,
  third-party takeover, startup ambiguity, buffering, stall, recovery and
  scheduler ownership checks are covered by the application tests.
- Chromium and Firefox, light desktop, dark desktop and light mobile. 126
  targeted UI checks passed. The two guide screenshots are from those fixtures.
- Mac arm64 app and Linux arm64 and amd64 deb previews built and reported
  the expected version. With separate temporary data and a loopback catalog,
  the control page opened, a test household was created, and the same data
  directory remained configured after process restart with the feature off.
  Linux package checks used disposable containers, not systemd boot tests.
- Linux arm64 and emulated amd64 each passed 188 focused tests, including
  the renderer, virtual stream, engine, output switch and managed receiver.

## Short-range performance

Forty alternating reads of the two completion prompts, 100 ms of rendered
output per read, already indexed, four dry PCM pages. The working cache was
705,600 bytes. RSS covers the Python process. CPU seconds include child processes.
The measurements exclude transport and speaker latency.

| Environment | Median | P95 | CPU seconds | Peak RSS |
| --- | ---: | ---: | ---: | ---: |
| macOS arm64 | 79.55 ms | 136.3 ms | 0.78 | 29.92 MiB |
| Linux arm64 | 59.0 ms | 61.7 ms | 2.52 | 28.0 MiB |
| Linux amd64 under emulation | 245.3 ms | 250.1 ms | 10.19 | 40.45 MiB |

The Mac source tests used locally available FFmpeg and FFprobe tools scoped to
the test process. A build without pipe support failed decoding and was not
used for the successful runs. No third-party tools were redistributed.

## Open checks

- The original Windows VM was left stopped. The available Parallels edition
  did not support automatic clone, start or guest command execution. A disposable
  Windows environment or an authorized Windows SSH target is still needed.
- The release component manifest remains unchanged. Native installs without
  compatible tools or an accessible mapped MP3 source use standard playback.
- Network speaker output, actual cue gaps, audible fade and acoustic resume
  require a listener. Run only with approval, using a disposable plan and an
  independent MA instance. Do not change the production queue or history.
