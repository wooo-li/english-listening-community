# 2.0.0.dev14 receiver navigation and Save recovery

Date: 2026-11-13. This UI patch follows the historical
[dev13 integration and deployment record](v2-web-receiver.md). It does not
extend the platform or acoustic acceptance recorded there.

**Known limitation found after this deployment:** actual Arc interaction showed
that the native Back link could leave its Peek preview visible; dismissing Peek
destroyed the receiver. The Chrome runs below preserved an ordinary receiver
tab and did not reproduce that browser-owned preview lifetime. Their passes
therefore do not establish a working Arc return flow. The Save checks also
changed another plan field, so they did not cover confirming an already-selected
local player ID with no other edits. The
[dev15 persistent receiver candidate](v2-persistent-receiver.md) addresses both
cases and has its own acceptance record. This document remains the historical
dev14 record, not current proof of those fixes.

## Changes

- Back uses a native link targeting the original Controls document, including
  its existing fragment. It no longer depends on the browser honoring
  `opener.focus()`. Unsaved edits and the receiver connection are preserved.
- A newly verified receiver is not vetoed by an older offline playback
  snapshot or an in-flight stale receiver-status response.
- If audio is enabled after the 120-second launch expires, a newer authenticated
  ready hint can initiate fresh launch verification for the same active draft.
  It neither reopens the audio page nor saves/starts playback automatically.
- Instructions explicitly require Enable audio and keeping the receiver open.
  Closing a tab, window or browser overlay disconnects its audio renderer.
- The first launch opens the actual receiver URL. When a verified receiver is
  already known, reacquiring its named window does not reload the audio page,
  including after Controls reloads.

## Local verification

The complete UI suite passed **384 tests** across desktop light, mobile-sized
light and desktop dark projects using installed Chrome. Runtime was about one
minute. Requests were fulfilled by isolated fixtures; no household output was
played. Focused tests also cover an ignored/throwing focus call, original-form
retention, stale offline responses, expired-launch recovery, association
mismatches, cancellation and reuse of an actual named receiver tab after
Controls reloads.

The complete backend suite passed **439 tests** locally using the existing
project virtual environment (12.188 seconds). An initial invocation using
system Python lacked aiohttp and was not a successful test run.

A mobile viewport is not an iOS audio test. Arc's tab/overlay presentation is
browser-controlled and was not reproduced by the Chrome fixture suite. Native
link behavior is tested; actual Arc presentation remains a user acceptance
check. First-time binding still requires Enable audio and server verification.

## NAS validation

The candidate was built from commit `eb81d25`, version `2.0.0.dev14`. Installed
source/static hashes matched, and **439 backend tests** passed inside its NAS
image. The image was then run in a separate guarded QA application with fresh
account/database state. Real browser verification passed, with no browser
errors and no playback started:

- Initial Save remained disabled with explicit Enable audio instructions.
- Native Back retained the original plan and unsaved name.
- Save bound the exact verified receiver without enabling its saved schedule.
- Reloading Controls and selecting the receiver retained its JavaScript state
  and connection generation; the audio page did not reload.
- Closing the receiver disabled Save and showed the disconnected explanation.
- Reopening and enabling audio restored Save, kept the same output identity and
  preserved the current draft.

Only the v2 application was subsequently upgraded. HTTP/container health and
installed source checks passed. Existing account, configuration, saved plan
revisions, log ownership and 10 MiB × 7 retention were preserved. The original
four services and v1 configuration were unchanged. The preceding v2 container
and database backup were retained for rollback; this was not a rollback drill.

| Deployment evidence | Value |
| --- | --- |
| Runtime version | `2.0.0.dev14` |
| Tested code source | `eb81d25` |
| Image | `sha256:79ce7862c42c03ee920a66e5aa3b54baf8b0648e0d8e9042da3c0542711c46fa` |
| Tracked-source manifest | `1bcb6a8e9aeb89e38df2d005c9f3b337555ff9b9aebea00e28b7ffa5f90a4928` |

These checks used muted Chrome. They do not establish audible sound quality,
actual Arc UI behavior, network-speaker playback or mobile background support.

The isolated QA container was stopped after validation. Its exact test-only
receiver configuration, DSP and saved queue were removed; all **10 existing
non-QA device configuration hashes** were unchanged. No provider reload was
performed and no live v1/v2 plan targeted that test receiver.
