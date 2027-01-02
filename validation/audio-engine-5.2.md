# Audio Engine 5.2 local acceptance

## Issue #156 · scheduled startup and pause timing

Local regression on the v5.2.2 base with an injected clock, simulated MA queue,
temporary SQLite store and local HTTP stream. All times below are synthetic.
The two runs trigger the scheduler at +0.359 s, acknowledge playback at
+8.780 s, observe 5.865 s of stream at +9.787 s (4.298 s intro, 1.567 s
body), record suspension at +65.322 s and confirm a quiet device at +67.240 s.
Preparation and call delays are test inputs. They do not assign a cause to
the original household observation.

| Scenario | Last read (s) | Body growth (s) | Gap at read (s) | Read to log (s) |
| --- | ---: | ---: | ---: | ---: |
| Delayed pause response | 57.810 | 48.023 | 0 | 7.512 |
| Stalled queue position | 65.322 | 48.023 | 7.512 | 0 |

Both runs saved 49.590 s as the source position and scheduled listening time,
leaving 1,750.410 s. A separate slow-control test distinguishes 1.5 s waiting
for the engine lock and 0.5 s waiting for a queue read. Other cases cover an
ahead-of-clock first report, a rewind, repeated timestamps, buffering, a
gap growing to 2 s then returning to zero, and a fresh baseline on resume.

With 1 Hz queue reports over a full 30-minute body, 63 `audio.clock` records
were emitted in the fixture. No growing gap was observed. The first end
timestamp rounded to milliseconds left one 44.1 kHz frame, resolved on the
next EOF poll. History credited 1,800 s, the remaining budget reached zero
and the checkpoint stayed at 1,797 s (fade start). Neither cue was charged.
Stream tests cover HEAD, rejected ranges, a header-only probe, multiple
reads and a replacement stream. Diagnostics exclude capabilities, paths,
credentials and MA call arguments.

Reproduce with `PYTHONPATH=tests:. python -m unittest test_virtual_audio test_adapter_logging test_diagnostics`
in a development environment with FFmpeg and FFprobe. On a future real
occurrence, follow the [timing guide](../docs/observability.md#trace-virtual-audio-from-schedule-to-pause)
and compare successive gaps and saved positions. These simulations cannot
determine speaker latency or establish whether the original session lost time.

## Required audio tools · local follow-up, 2026-12-30

The follow-up to `c440a48` requires working audio tools before startup.
Earlier opt-in or opt-out checks below describe older builds. No switch or
per-playback tool recovery remains. The tests used isolated containers on
arm64 and emulated amd64 with changed Python modules overlaid on the previous
local 5.2.0 image. The 5.1.3 image stayed cached. No official candidate was
rebuilt and there was no access to a real NAS or speaker.

- Both builds passed the silent MP3 check. The Compose ZIP and NAS Server
  template on both architectures passed fresh installation and migration
  from 5.1.3 data. The CLI returned 5.2.0. All 24 checks of the new Server
  after setup, upgrade, restart or recreation showed the engine enabled.
- Simulated missing and nonworking FFmpeg and FFprobe separately. All eight
  image checks rejected startup. A missing tool prevented both fresh wizards
  from serving setup. A worker regression test checks rejection before backup,
  changing the image pin or stopping the service.
- Exercised the original 5.1.3 launcher logic with a temporary signed journal,
  simulated worker and local image mapping. A real 5.2.0 container with an
  invalid tool path exited before serving. On both architectures the launcher
  selected the prior pair and the test host started the real 5.1.3 container.
  Verified login, Plan 3 settings, seven seconds of progress and history,
  1,793 seconds remaining, SQLite integrity and the audio mount against an
  initialized 5.1.3 baseline. This did not test an online download.
- Repeat the release checklist on replacement candidate bytes, including the
  Windows timezone and Inno Setup tests. Previous sealed files predate this change.

## Earlier development builds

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

## Native distribution

Local rehearsal on 2026-12-30. The 5.1.3 source baseline was `23af267`.
Server 5.2.0 test programs used the audio changes in `d50a0de` with disposable
keys and local test households. No release credentials, live household,
speaker output or NAS were needed.

| Platform | Paired program bytes | Fresh data, no PATH tools | Update and restart | Damaged trial |
| --- | ---: | --- | --- | --- |
| Mac arm64 | 28,714,272 | pass | 5.2.0 | 5.1.3 |
| Windows x64 | 33,421,294 | pass | 5.2.0 | 5.1.3 |
| Linux arm64 | 33,551,424 | pass | 5.2.0 | 5.1.3 |
| Linux amd64, emulated | 34,862,344 | pass | 5.2.0 | 5.1.3 |

- Build FFmpeg 8.1.4 from the upstream release. Check the detached signature
  against the FFmpeg release key and pin the source SHA-256. Mac used Apple
  Clang. The Windows and Linux labs used the same feature set cross-compiled
  with Zig 0.13.0 instead of installing build tools in the guests. Only the
  scratch build step substituted these locally compiled tools.
- Package into the one-file application and run `--check-audio` with an empty
  search path. Verify the exported source hash and empty external component
  inventory. Use a loopback MA fixture to start the service with a fresh
  directory, check the control page and default engine, create an account,
  restart with the engine disabled and log in again. The Mac DMG was mounted
  read-only and checked against the application. Both Linux DEBs were
  extracted in isolated containers. Windows used an isolated Server EXE
  over SSH without registering a system service.
- Run the signed paired path in disposable build trees. Supply notices,
  inventory and payload via local files instead of the GitHub transport.
  Keep signature, hash, version and platform checks. Use the HTTP upgrade
  endpoint and the Plan 3 fixture from `tools/check_candidate_v5.py`. Verify
  both selected versions with `--inspect` after restarting the original
  launcher. Check login, instance, plan settings, seven-second position,
  seven seconds of scheduled history and the pre-upgrade backup.
- Repeat in a second household with a bad audio digest injected only in
  the trial service after staging. Each trial failed before health, then
  the launcher recovered both previous roles and the same user data.
- A separate preview-channel rehearsal on Windows reproduced a write-open
  failure twice after the identity probe. With only the bounded retry
  backported to the disposable preview parent, upgrade and rollback passed.
  The stable paired rehearsal did not need that parent change.
- With the Mac archive extracted from the application, compare random access
  against sequential decoding for all six cues and 125-second CBR, VBR
  and 48 kHz mono MP3s. Samples matched, including late seeks and the tail.

The full Mac suite with the mandatory 5.1.2 baseline and both offline
operator handoff tests passed (1,051 passed and one Windows-only skip).
The local age tool used the previous test harness for the CI recipient
format with disposable keys. A follow-up test of default activation and
opt-out passed with the native application and real WAV endpoint selection
(10 passed). Wheel and source archive checks passed.

### Windows x64 packaging follow-up

On 2026-12-30 the isolated Windows build used Server source `5ed7155`,
the installer fix in `d747e54`, and the same locally cross-compiled FFmpeg
8.1.4 tools. The build ran over SSH with a disposable test key. It did not
install a second service or play through a speaker.

- All 22 native audio and Windows tests passed on Windows, including the
  packaged timezone check and distinct uninstall IDs for stop and delete.
  The six release staging tests passed on Mac.
- The preview Server passed the empty-PATH decoding check, offline source
  export and a fresh loopback household smoke test. The control page and
  account were available again after relaunch with the engine disabled.
- Inno Setup rebuilt `CuckooCue-Server-Preview-5.2.0.dev1-x64.exe` without
  compiler warnings. The 34,917,302-byte EXE had SHA-256
  `cd25d46836ca5d0b04b5f3ddf57e7a459343f4cb795e94ee19784aea24165f67`.
  All eight unpacked files matched the build inputs, including server.exe,
  Service.exe, Open.exe and the five license and notice files.
- Removed the isolated build tree and temporary keys on Windows. The installed
  service was still running with the same process ID after cleanup.
- This was an archive and payload check. Test a repeated install and
  uninstall in a disposable Windows guest with the sealed release candidate.
  Verify the service stops and is removed once, and household data remains.

## Remaining release checks

Repeat with sealed installer bytes and hosted native build toolchains.
Check GUI installation, OS service accounts, cold boot and actual download
endpoints in the [release checklist](release-pipeline-v5.md#audio-engine-52-follow-up).
The earlier listening check covered DLNA only. It did not exercise AirPlay or
Windows speaker output. A household still needs a readable, mapped upload
for continuous playback. A remote MA library alone does not supply that file.

### Windows service acceptance on the sealed candidate

The 2026-12-30 test of main `5e08775` used Windows 11 ARM64 with x64
compatibility, the original 5.1.3 installer and the sealed 5.2.0 installer
(SHA-256 `0752f1d0c72c12605133464b77780e1b711c0b8bc9375fbafc52b34d28c90029`).
Each run used an isolated household, a simulated Music Assistant and a
disabled schedule. No audio was played.

| Installation sequence | Stop / delete invocations on uninstall | Result |
| --- | --- | --- |
| 5.1.3 → 5.2.0 → 5.2.0 | 2 / 2 | Service removed, duplicate actions returned 2 and 1060 |
| 5.2.0 → 5.2.0 → 5.2.0 | 1 / 1 | Passed |

Both runs retained the same household within each sequence. Login, Plan 3
configuration, 7 seconds of progress, 1,793 seconds remaining, listening
history, the service account, automatic startup setting, service restart,
the bundled audio runtime and reopening the control page passed. After
uninstall the service was absent and the retained database passed integrity,
progress and history checks. This was a service restart, not a machine reboot.

The 5.1.3 uninstall log already contains two actions without RunOnceId.
Adding IDs to subsequent entries does not deduplicate those older records.
The follow-up installer change reuses cleanup already recorded for the
installed service and retains file ownership history. It cannot remove
duplicates already recorded by several legacy installations.

Repeat both rows with the rebuilt installer. Use an absolute path for
`/LOG`, count actual executions rather than skipped entries, require one
successful stop and delete each, and check the retained database again.
Keep the original candidate evidence separate from the rebuild.
