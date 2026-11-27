# 2.0.0.dev13 Web receiver acceptance and deployment

This is the historical dev13 record. See the subsequent
[dev14 navigation and Save recovery validation](v2-web-receiver-ui-fixes.md)
for the UI patch and its own verification scope.

Date: 2026-11-13. Scope: the standalone receiver integrated into the v2
application, using a dedicated browser output on the existing Music Assistant
server. **Deployed as a development preview after Mac software integration,
isolated NAS validation and state-preserving live v2 promotion passed.** This is
not a general platform, consumer-installer or acoustic acceptance claim.

## Source and environment

| Item | Recorded scope |
| --- | --- |
| Tested code source | `develop/2.0`, version `2.0.0.dev13`, commit `31750b0256180f29d2631c5bcb6a8dfd609cea4d` |
| Local host | macOS 26.6.2; Python 3.13.5 |
| Actual browser | Installed Google Chrome 150.0.7871.184, headless and muted |
| Protocol/decoder | Locally bundled Sendspin JS 6.0.0; FLAC and PCM; no advertised Opus codec or runtime CDN |
| Shared backend | Music Assistant 2.10.9; authenticated Web Player transport |
| Isolation | Disposable application state and a verified test-only browser receiver; MA mutations restricted to that output |
| Deployed NAS image | `sha256:d4a0240224311c686348cecaff820684c6cb9aa4a9d4cb8d3eed8e71d27202a1` |
| Source manifest SHA-256 | `ac8fa395e0a19c22c9ff1b72fe398111d88adabe68d19ffaef4a0e5213f70cd4` |

The receiver uses the existing application origin, household login, SQLite
Store and MA configuration. No new HA/MQTT service, database, Node runtime or
container is required. Existing household plans, the v1 application and existing MA/network-speaker
settings were preserved. Temporary QA receiver registrations belonged only to
the isolated tests.
Private receiver IDs, host addresses, fixture names, raw logs and account data
remain outside the public record.

## Automated checks

| Check | Result |
| --- | --- |
| Complete backend suite | 439 passed locally |
| Complete UI suite | 351 passed across desktop light, mobile-sized light and desktop dark projects |
| Real SDK registration on shared MA | Verified current SDK identity/marker and queue relationship; ready; no browser errors |
| Full multi-track integration | 12 observed occurrences, `AA BB CC → AA BB CC`, in a 135-second run; no browser errors |
| First decoded samples | Preserved under an injected 750 ms stream-admission delay; first-sample hash comparison passed |
| Native Web Audio sources | Nonzero audio scheduled at playback rate 1; final scheduled sources drained before completion |
| Receiver tab close | Learning position and remaining listening time froze |
| Reopen and explicit Resume | Same receiver identity; reopened silently; explicit Resume retained the same listening session |
| Pause | Listening timer remained frozen |
| Final renderer-generation/tail regression | Three real clips plus lifecycle checks passed in 37.4 seconds; no browser errors |

The full 12-occurrence run and the final three-clip regression are separate
checks. After the full run, renderer state was further isolated from the SDK's
decoder-generation reset at `stream/end`; the targeted three-clip run exercised
that final tail handling. The three-clip result must not be described as another
12-occurrence run. Local unit/UI results cover the final candidate, including
that refinement. Neither a mobile viewport nor a simulated user agent establishes
iOS or Windows audio support.

Earlier interrupted or nonexecuted validation attempts are historical harness
evidence. They are superseded by these completed runs and are not a current
approval or integration blocker. No pass is attributed to an unexecuted command.

## Isolated NAS candidate checks

The tested image ran in a separate NAS QA application with fresh private data
and guarded MA mutations. It did not replace the existing v2 deployment. The
image and installed Python/static source hashes matched the frozen candidate
source/manifest above; later documentation-only evidence updates do not imply a
different tested runtime image.

| NAS candidate check | Result |
| --- | --- |
| Complete installed-image backend suite | 439 passed under Python 3.14.7 |
| Installed source/static manifest | Matched the reviewed candidate |
| Real receiver playback/lifecycle | Three clips in 37.8 seconds; no browser errors in the completed run |
| First audio and tail | 750 ms admission-delay sample preservation, nonzero rate-1 source output and final draining passed |
| Playing seek | Same session retained; skipped audio did not consume the listening budget |
| Live volume | 15% reached only the selected test receiver |
| Paused seek and Resume | Bookmark changed without playback; Resume used that bookmark |
| Close/reopen/Pause | Position/time freeze, stable receiver identity, silent reopen and explicit same-session Resume passed |
| Actual control-page flow | Open receiver → Enable audio → Back → Save bound the exact verified output, without autoplay; saved schedule flags stayed unchanged |
| Immediate reopen smoke check | Two immediate reconnects passed without starting playback |

The first isolated control-page attempt timed out after 20 seconds. Its cause
was not captured sufficiently to diagnose. The same harness subsequently passed
the complete flow above on retry; this record does not claim that every attempt
was error-free or that the timeout has a proven cause. The successful playback
and controls result files each reported an empty browser-error list for their
completed run. Further acceptance must preserve this distinction.

These isolated results establish candidate-image operation. They do not by
themselves establish a live v2 upgrade, physical sound or new B&W acceptance;
the separate completed promotion gate is recorded below.

## Live NAS v2 promotion

The existing v2 application was upgraded to the same validated dev13 image. Its
health check passed and live installed source/static hashes matched the reviewed
candidate. The original v1 application, Music Assistant, Home Assistant and MQTT
services retained their prior identities/configuration and were not restarted or
reconfigured for this upgrade.

| Preservation/deployment check | Result |
| --- | --- |
| Live v2 version, image and health | dev13, reviewed image above, healthy |
| Installed Python/static source | Matched the source manifest |
| Household account and private app configuration | Preserved |
| Three saved plans and saved revisions | Preserved; no automatic enable/rebind/reset |
| Log retention configuration | Seven total files, 10 MiB each; ordinary rotation retained |
| Log ownership and private modes | Host data-owner access preserved; directory 0700 and files 0600 |
| Original v1/MA/HA/MQTT services | Unchanged |
| Backup and rollback readiness | Pre-upgrade backup created and rollback path prepared |

The previous container was retained during promotion so the upgrade could be
checked before final cleanup. This run did **not** execute a rollback rehearsal
and does not claim that restoring the backup was tested. Normal restart/date
rollover rules still apply to active sessions and daily time; preservation of
saved settings is not a promise to resume old audio automatically.

## Audio behavior and evidence limits

The candidate advertises FLAC/PCM where supported and PCM for Safari/Apple
mobile. SDK code and license notices are served locally. The unused Opus
implementation is excluded; running the application does not fetch a decoder
from a CDN or require a Node service.

The receiver waits for its own audio gesture, time synchronization, a prepared
render permit and a fresh owned-queue stream check. Held first chunks retain
their samples. One constant offset per SDK stream supplies a local scheduling
margin after authorization instead of silently dropping an opening as late.
The pinned adapter selects `quality-local` with explicit correction-threshold
overrides; the tested sources ran at rate 1. SDK clock-source and lifecycle
cutovers still exist, so first/final-sample behavior is verified separately.
This is a managed single-device output;
the added playout delay means it does **not** promise synchronized multiroom
playback with another speaker.

Decoded pending audio is bounded independently by **60 audio seconds, 32 MiB
and 1,024 chunks**. These are memory/audio-queue limits, not a 60-second
connection lease. Browser telemetry normally runs every second; the client and
server use a **five-second freshness threshold**, with the server monitor
checking approximately every half-second. Browser/OS scheduling, frozen event
loops, network delivery and device buffers prevent these settings from being a
guaranteed physical stop deadline.

Render evidence observes actual Web Audio source schedules against the audio
clock, subtracts reported base/output latency, honors stopped sources and counts
overlapping intervals once. Queued or decoded future audio alone gives no
listening-time credit. This remains software evidence: a muted browser can pass
these checks, and the result does not prove that a physical speaker was audible.

### Final EOF and rounded durations

The real six-clip group drained with approximately **59.9719 seconds** of render
evidence against **60 seconds** of library metadata. Requiring exact equality
would keep the completed group waiting forever. Completion now tolerates only a
final metadata tail when all of the following are true:

- MA reports `ended` on the still-owned final queue item.
- The exact current connection/permit reports an authorized, fully drained
  stream, with fresh evidence and a positive render total.
- The difference is no more than **the smaller of 250 ms and 1% of the remaining
  queued media duration**: at least 99% must have been rendered.

The allowance advances the learning occurrence/round; it never rounds listening
time up. The example credits approximately 59.9719 seconds, not 60. Intermediate
track boundaries remain strict. Tests reject 57/60 seconds, missing drain
evidence, zero output and 0.01/0.2 seconds; 0.199/0.2 seconds may complete only
with the same final EOF/drain conditions. Larger deficits remain waiting and
preserve progress rather than claiming completion.

## Recovery and backward compatibility

Durable receiver mappings load before the Engine runner. Leases and permits do
not survive a restart. Managed recovery preserves the last trusted bookmark
and budget instead of advancing them from stale MA time, and only conditionally
pauses a still-owned queue. Stale generations, permits and old stream decisions
cannot stop or authorize a replacement session. Normal audio-ready registration
is distinct from completing an interrupted plan's stop reconciliation; no new
permit starts until the Engine has completed that check.

Automated tests cover first-use authentication, duplicate identities/pages,
ticket/session expiry, logout, late launch results, Save/Cancel and revision
races, owned versus foreign streams, disconnect/restart, unconfirmed pauses,
device transfers, independent/shared budgets and date rollover. New mappings
use additional keys in the existing Store; existing plan configurations and
HA-mode/network-output behavior retain their prior contracts.

## Post-promotion checks and cleanup

Read-only HTTP verification confirmed dev13 health, the existing owner account,
receiver sign-in redirection, unauthenticated API rejection and ten served
frontend/license assets matching the accepted source with `no-store` caching.
The temporary NAS QA container and stopped rollback container were removed after
verification; the private pre-upgrade database backup and prior image remain.

One temporary QA receiver configuration record was retained after the receiver
had unregistered and all test connections closed. It is not referenced by the
household plans. Automatic review did not authorize deleting its configuration,
which would also remove its own DSP/saved queue; that deletion was not executed.
This retained test metadata does not establish an active output or extra service.

## Remaining gates

- Actual Windows Chrome/Edge and real iPhone/iPad foreground audio. Apple mobile
  PCM capability is an implementation path, not a device acceptance result.
- Human confirmation of physical sound and subjective audio quality.
- B&W Zeppelin/network-speaker acceptance remains mandatory; these Web receiver
  tests did not newly validate that hardware or a live two-device transfer.
- Lock-screen/background playback, sleep/wake, long-idle unattended scheduling
  and [WEB-001](browser-receiver-poc.md#web-001--built-in-ma-web-player-after-background-inactivity)
  remain deferred. The candidate handles detected loss conservatively and does
  not promise to prevent browser freezing.

Future code/image changes require a new installed-source/runtime and preservation
record rather than reusing these results automatically. Product behavior is
described in the [receiver design](../docs/design/browser-receiver.md), operational
steps in [v2 development](../docs/v2-standalone-development.md), and family
instructions in the [user guide](../docs/USER_GUIDE.md).
