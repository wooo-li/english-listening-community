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

## Windows and loudspeaker follow-up · 2026-12-30

Test input was the local checkout at `5424d02`. No installed service, NAS plan,
production history, or release was changed.

- On physical Windows x64, build and run the preview in an independent directory
  over SSH. A loopback test catalog and a temporary household were used. The
  first smoke harness left a child holding a log when terminating the wrapper.
  Repeating with process-tree cleanup confirmed the control page and login with
  the same test account after restarting the preview with the feature disabled.
  The installed service remained running with automatic startup.
- Without FFmpeg the 188-test selection passed with five media tests skipped.
  With a temporary FFmpeg and FFprobe 9.0.2 package verified against the WinGet
  manifest, all 188 passed. All 12 Windows-specific tests also passed.
  The 42 subprocess launches in the short-range benchmark requested no console
  window. This was a noninteractive check. No audio was output on Windows.
- For live playback, a temporary plan used the Mac test MA 2.10.9 instance
  and a Zeppelin over DLNA at 38%. The source was a local speech recording
  converted to plain MP3 without a fade. The engine rendered both fades and
  the two English messages per session. A listener confirmed complete messages,
  natural transitions and a natural restart. Retain three seconds for each ramp.

| Local time (UTC+8) | Body interval | Fade-out begins | Listening total | Next cursor |
| --- | --- | --- | --- | --- |
| 10:22:30 | 0–20 s | 17 s | 20 s | 17 s |
| 10:23:16 | 17–27 s | 24 s | 30 s | 24 s |

The opening and closing messages lasted 5.396 and 5.215 seconds. In both
sessions about ten seconds elapsed from the observed closing phase until MA
reported queue end. The extra time did not enter the listening total. Queue
telemetry alone cannot measure the acoustic gap. The speaker returned to idle
at its original 34%. The previous local test item was reloaded without playing.
Its MA queue resume field reset from 30 to 0 seconds. Seeking on that idle
queue would start playback, so it was left idle.

## Short-range performance

Forty alternating reads of the two completion prompts, 100 ms of rendered
output per read, already indexed, four dry PCM pages. The working cache was
705,600 bytes. RSS covers the Python process. CPU seconds include child processes.
On Windows the memory measure is peak working set.
The measurements exclude transport and speaker latency.

| Environment | Median | P95 | CPU seconds | Peak RSS |
| --- | ---: | ---: | ---: | ---: |
| macOS arm64 | 79.55 ms | 136.3 ms | 0.78 | 29.92 MiB |
| Linux arm64 | 59.0 ms | 61.7 ms | 2.52 | 28.0 MiB |
| Linux amd64 under emulation | 245.3 ms | 250.1 ms | 10.19 | 40.45 MiB |
| Windows x64 | 29.85 ms | 31.8 ms | 1.08 | 29.85 MiB |

The Mac source tests used locally available FFmpeg and FFprobe tools scoped to
the test process. A build without pipe support failed decoding and was not
used for the successful runs. No third-party tools were redistributed.

## Remaining release checks

The release component manifest remains unchanged. The Windows tools were
temporary, so this check does not establish availability in a clean installation.
Native installs without compatible tools or an accessible mapped MP3 source use
standard playback. Before enabling by default, verify distribution and upgrade
of the approved audio tools with the release candidate. This listening check
covered DLNA only. It did not exercise AirPlay or Windows speaker output.
