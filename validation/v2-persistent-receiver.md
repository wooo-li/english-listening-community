# Persistent local receiver — dev15 through dev21

Updated: 2026-11-14. Status: **dev21 icon update and dev20 idle-liveness correction
deployed. Stable real lock-screen acceptance passed on dev21 after the dev19
churn correction. Actual OS sleep/wake acceptance remains pending.
Previously, same-document
automatic recovery passed the full receiver UI suite, installed NAS checks and
actual Arc per-tab network-loss recovery/explicit-disconnect opt-out acceptance.
Earlier Arc manual return/reopen/explicit reconnect and dev18 unexpected-loss
recovery retain the scope recorded below.**
This record supersedes the default popup workflow from
[dev14](v2-web-receiver-ui-fixes.md) without relabeling historical test results.
Private logs, receiver identities, accounts and deployment addresses stay outside
the public repository.

## Reproduction and diagnosis

Actual Arc UI interaction reproduced the earlier workflow: select Local receiver
in Edit plan, enable audio in the new receiver preview, observe Ready and return
to Controls. The native Back action could leave Arc Peek visible. Dismissing
that preview destroyed its receiver document and connection; Save then became
unavailable. Opening the receiver again created a new document in Audio not
enabled state. This was not a delayed status label: idle is the receiver's
initial state, while connection-loss paths use disconnected/blocked states.

A separate Save condition rejected an explicit local-output selection when the
verified player ID already matched the saved ID and no other setting changed.
The previous QA flow changed the plan name, masking that no-other-edits case.
Correcting one stale offline query could not resolve these two causes.

## Implemented behavior

- Controls owns one same-origin receiver iframe at `/receiver?embedded=1`.
  Selecting Local receiver or Open local receiver shows an application-owned
  panel; it does not open a browser popup.
- Enable audio remains a direct user action inside the receiver document.
  Existing authenticated admission, identity verification and live readiness
  remain required before saving an unresolved local choice.
- Back, the panel's Back to controls button and Escape hide the panel without
  removing/reloading its iframe. Reopening must retain the same document and
  verified connection generation.
- An explicitly verified local-output selection is a Save confirmation intent,
  including when the player ID is unchanged. No dummy plan-name edit is needed.
- Connections and verification do not save or play automatically. Existing
  revision checks, draft/context fencing, session handling and output-switch
  behavior remain in force.
- Closing, refreshing or navigating away from Controls destroys its embedded
  receiver. Internal plan-tab changes and hiding the panel do not. Logout and
  explicit Disconnect also end the connection.
- Direct `/receiver` remains available as a standalone page with its own
  tab/window lifetime. It is not the normal Controls launch path.

## Acceptance matrix

Actual browser binaries and software integration checks are distinguished below.
Chromium viewport tests alone cannot establish Arc behavior or iOS audio.

| Environment | Required check | Status |
| --- | --- | --- |
| Chrome 150.0.7871.184 | Select → Enable audio → Return → Save | Passed with the actual NAS/MA receiver; no dummy plan-name edit |
| Arc 1.167.0 / Chromium 154.0.8037.93 | Actual browser flow remains inside Controls; no disposable Peek receiver | Passed on deployed dev17: clean Enable audio → Ready → Return → enabled Save; reopening remains Ready; two immediate reconnects passed. No household Save submitted. |
| Firefox 159.0, official Playwright revision 1572 | Same persistent-document and Save workflow | Passed with the actual NAS/MA receiver |
| Chromium and Firefox | Hide/reopen retains document, Ready state and connection generation | Passed; one Controls page, no popup |
| Verified already-selected local ID | Save is available and accepted with no unrelated changes | Passed in real Chrome and Firefox NAS flows; dirty/config-switch predicates were both false |
| Lifecycle | Hide beyond a lease interval, then reopen; explicit Disconnect and page teardown | Passed in actual NAS flows and isolated fixtures |
| Automated regression | Six Chromium/Firefox projects, light/dark and narrow layouts | 798 passed; geometry assertions allow less than 0.01 CSS-pixel rounding |
| Backend regression | Existing local environment and installed NAS image | 439 passed locally; 439 passed inside NAS candidate image |
| NAS candidate and live v2 | Installed-source/image checks, real MA workflow and state-preserving promotion | Passed; existing accounts, plans and services preserved |

Both actual NAS browser runs kept the receiver panel hidden while real MA audio
was decoded and scheduled. Each observed 380 nonzero Web Audio sources, ongoing
heartbeat beyond 6.5 seconds, and decreasing listening budget. Reopening retained
the same receiver document and connection generation. Chrome was muted; Firefox
used zero browser output volume. This is software-rendering evidence, not an
audible listening test.

Firefox probes also confirmed user-gesture AudioContext activation on local HTTP
and a running audio clock plus six heartbeats while its iframe dialog was hidden
for 6.5 seconds. The installed native Firefox 159.0.1 application was inventoried;
the automated runs used the separate official patched 159.0 runtime.

The final six-project run passed after correcting layout tests that compared
fractional coordinates for exact equality. Earlier failures at about 0.00006 CSS
pixels were not visible field movement. Initial real QA Save attempts used empty
plans without a required playlist and were not counted as passes; the completed
runs select valid content and independently test an unchanged output selection.

## NAS build and deployment

| Evidence | Value |
| --- | --- |
| Runtime version | `2.0.0.dev15` |
| Frozen runtime source | `58b0726` |
| Later layout-test-only correction | `92dc429`; runtime sources unchanged |
| Image | `sha256:2bb4aa8972a2dd56a14e5299f5ba6e80ddb6ecae0eb14c3ebdb61a5eb57bee0a` |
| Tracked-source manifest | `a5e1ef1bc88c406d3271f93f62fb5735d1aae05e6f21f48581be1c4f29582ab4` |

The isolated QA process uses its own cookie name so that native-browser QA login
cannot overwrite the existing household login. MA mutations are restricted to
its verified test receivers, and its plans/data are separate. Live promotion and
cleanup are recorded only after their respective checks complete.

The live v2 application was upgraded to the frozen image above. HTTP/container
health, installed-source identity, existing account/configuration/saved plan
revisions, data ownership and log retention checks passed. The original four
services and v1 configuration were unchanged. The previous container and durable
database/configuration backup were retained for rollback, not used in a rollback
drill. The four exact QA device configurations, DSPs and saved queues were
subsequently removed after explicit user authorization. All ten pre-existing
device configuration hashes were unchanged; live v1/v2 targets were protected
and no provider reload was performed. The QA containers and superseded stopped
containers were removed, with private QA evidence, old images and durable
database/configuration/inspect backups retained.

## Follow-up Arc reconnect diagnostics — dev16

Actual Arc confirmed the two original UI failure paths were corrected: the
receiver remains in the application panel, returning makes Save available even
for an unchanged selected output, and opening the panel again remains Ready.
The household plan was not saved or otherwise reconfigured during this check.

A further clean-activation/immediate Disconnect → Reconnect check exposed an
intermittent server-side `ValueError` rejection. A subsequent retry reached Ready,
but this is not evidence of reliable reconnect behavior. Captured WebSocket
frames showed a matching admitted identity, a version-1 `client/init`, valid
running-audio telemetry, then the generic error. The old logs recorded only the
exception type and do not establish its exact rejection branch. Native UI work
was interrupted by the Mac locking again.

`2.0.0.dev16`, runtime source `e4f5db9`, adds bounded application-owned
`reason_code` values to rejection logs and error frames. Unknown exceptions map
to a generic code; raw exception details, credentials and protocol payloads are
not emitted. This patch changes diagnostics only, without relaxing admission or
readiness checks. All 442 backend tests passed locally and in the installed NAS
image, including three new reason/privacy cases. All thirteen UI asset hashes
were unchanged from dev15. The dev16 QA scope was health/source verification
only, without additional receiver registration or playback; live v2 health and
current saved-state preservation checks passed.

| Dev16 deployment evidence | Value |
| --- | --- |
| Image | `sha256:7601e141e4f8af1425a5854ea2233b0990907384f1469a2396b73245122131d5` |
| Tracked-source manifest | `ac1493a38b80ae4f3e7becef838e4a7258a6031155691ea88b99cb66ad7d7647` |

The cause was subsequently captured as `ma_already_connected` immediately after
explicit Disconnect. MA still reported the old client available 58 seconds
later. The following dev17 checks resolve this specific explicit-disconnect
failure; they do not relabel earlier rejected attempts as passes.

## Graceful disconnect correction and actual Arc completion — dev17

Installed aiosendspin 10.2.1 source confirmed a 180-second ordinary-disconnect
cleanup delay. A `USER_REQUEST` or `SHUTDOWN` client goodbye instead schedules
immediate cleanup. MA 2.10.9 unregisters the player on the resulting client-removed
event, not merely the initial disconnected event.

The old UI sent an application `disconnect` frame before asking the SDK to
close. The gateway acted on that frame and closed the relay before the SDK's
encrypted `client/goodbye` could arrive, causing MA to retain the old client for
the ordinary-disconnect grace period. Dev17 removes that redundant application
frame. The SDK now sends goodbye before closing its socket, while the receiver
still stops rendering immediately. Authentication, identity verification, the
duplicate-player guard and listening-time eligibility are unchanged.

A new relay regression verifies source stop before goodbye, delivery of the SDK
farewell, immediate unregister and silent reconnect. Its isolated negative
control restored the old ordering and failed with zero forwarded goodbyes.
All six Chromium/Firefox projects passed the focused case; the complete matrix
then passed **804 tests**. The installed NAS image passed **442 backend tests**;
the only changed static asset relative to dev16 was `receiver.js`.

Actual Arc on the deployed household control page was refreshed to dev17 and
verified through a clean sequence: Edit → Local receiver → Audio not enabled →
Enable audio → Ready → Return → Save enabled → Open local receiver → still Ready.
Two successive explicit Disconnect → immediate Reconnect cycles both reached
Ready without waiting for the old 180-second grace period. Returning again left
Save enabled for the unchanged output selection. The tester cancelled the draft
instead of saving household configuration; the original paused track position
and remaining listening time were preserved, and no media playback was started.

Dev17 runtime source is `fbb0577`. Its installed-source/static checks, live health
and saved-state preservation passed. Temporary QA and superseded stopped
containers were removed, while private evidence and durable rollback backups
were retained. This closes the previously pending native Arc UI/reconnect check.

| Deployed artifact | Verified value |
| --- | --- |
| Runtime version | `2.0.0.dev17` |
| Runtime source | `fbb0577` |
| Image | `sha256:562c2b988a536c7f6c69c24d93dfad8ef7427d111101b280aca78a3eac6ce03c` |
| Source manifest | `842431b049fdba4cadb3345d96a2ab83759a840edf5bf5be18678d9601ec89ba` |

Final read-only checks found three successful `receiver.verified` events and
zero rejections during the final Arc activation/reconnect sequence. All ten
non-QA MA device configuration hashes, actual v1/v2 output targets and complete
stored progress/session/configuration/revisions matched the pre-dev17 backups.
The four explicitly authorized QA receiver configurations and their own DSP
and saved queues were removed; no QA containers remain.

## Unexpected-loss reconnect correction — dev18

The dev17 explicit-Disconnect acceptance did not cover a browser losing its
lease while asleep. A subsequent actual Arc report exposed that gap. Server
logs on 2026-11-13 showed lease expiry at 08:09:59 UTC, followed by 25 attempts
rejected as `ma_already_connected` at 08:12:23–08:12:40 UTC. Those attempts fell
143–161 seconds after lease loss, within MA's 180-second retention window. An
unchanged retry at 08:14:24 UTC succeeded after retention elapsed. The user
confirmed lock/sleep followed by a page refresh; v2 and MA had not restarted.

Dev18 records a separate `last_verified_marker` only after complete MA/queue
verification. It admits the retained row to MA's native same-key reconnection
only for the exact verified browser/receiver/player identity and marker, with
no live competing registry connection. The new authenticated handshake, fresh
marker, correct queue and running audio still gate readiness. A new generation
receives no old rendering permit and never starts or resumes media by itself.
Ticket issuance cannot replace verified proof; older records require one normal
verification to establish it. Foreign, unproved, disabled and live competing
devices remain blocked.

Installed aiosendspin source supports this recovery: the Noise handshake
authenticates the client key before activation, while same-client attachment
cancels the cleanup timer and replaces the old transport. This change neither
deletes MA devices nor resets their DSP or queues. A bounded
`receiver.reconnect_admitted` event distinguishes recovery admission from final
`receiver.verified` readiness. Known connection conflicts now have specific
English/Chinese recovery text; unknown upstream detail remains hidden.

Five additional backend tests cover lease expiry with a retained available MA
row, readiness/queue/audio gates, foreign or unproved rows, interrupted ticket
issuance with durable proof, and preissued tickets competing with a live owner.
The local full backend suite passed **447 tests**, as did the installed NAS
image. Four focused UI regressions covered explicit goodbye, audio suspension,
lease expiry, and known/unknown rejection recovery with live locale changes and
no automatic playback. All six Chrome/Firefox projects passed **24 tests** in
12.4 seconds. The unchanged broader UI matrix remains recorded at dev17's scope.

Runtime source: `d07825d`, version `2.0.0.dev18`. Installed source-scope checks,
full backend validation and health-only QA passed before promotion to NAS v2.
The upgrade did not modify the other services or saved household plans.

Actual Arc accepted both unexpected-loss paths on the deployed service:

- A real background lease expired at 08:31:06.192 UTC. Reconnection was admitted
  at 08:31:53.255 UTC and verified at 08:31:53.399 UTC, only 47.2 seconds after
  loss and well within MA's 180-second retention. Admission-to-verification was
  144 milliseconds. The explicit recovery event proves this was the retained
  owned-row path, rather than an ordinary connection after expiration.
- A separate test used Arc DevTools' per-tab Offline simulation until the
  receiver showed disconnected. Normal networking was restored, Controls was
  refreshed, and the receiver reopened. Enable audio immediately reached Ready.
  No system networking settings were changed. Server evidence was lease expiry
  at 08:32:27.336 UTC, recovery admission at 08:34:02.810 and verification at
  08:34:02.951: 95.615 seconds after loss, with 141 milliseconds from admission
  to verification. Both actual recovery sequences occurred within retention;
  the corresponding 18 receiver events contained zero rejections.

After testing, per-tab No throttling was restored, DevTools closed and the
receiver panel hidden. The overview showed the receiver online and the original
Paused state at 0:04 / 6:23 with 29:57 remaining. No plan edit/save, media command,
volume change or new receiver identity was introduced by these tests.

Final read-only checks confirmed all ten MA device configuration hashes were
identical, and v1/v2 output targets, saved configuration/revisions, complete
progress/session/daily state matched the pre-dev18 backup. The other four
services remained healthy and unchanged.

| Deployed dev18 artifact | Verified value |
| --- | --- |
| Runtime source | `d07825d8c3e389fd0a85828a35102e4efda6ea0e` |
| Image | `sha256:b52b50a2b81a7aabd3e14cda5328c39411ce754193b09dd1a2f58126c93f8a5a` |
| Source manifest | `262682f0c18fbedb37baf21c1786eedfe8a40c9a7c01f2d1002904023176d3be` |

## Same-document automatic recovery — dev19

Following dev18's manual recovery acceptance, the user requested that family
members not have to click Reconnect after ordinary sleep or network loss.
Dev19 adds frontend recovery without changing MA admission, backend code,
SDK/audio rendering, plan configuration or playback accounting.

The receiver remembers successful manual audio enable only in its current
document. Unexpected loss can retry with a fresh SDK, ticket and generation,
using one timer with 1/2/4/8/15 second backoff. Wake/online/visibility/focus events
coalesce; frozen and offline documents wait. Explicit Disconnect cancels both
queued and in-flight attempts. Full reload/new documents require Enable audio;
BFCache restores the existing document intent. A two-second audio unlock deadline
and ten-second abortable ticket request prevent indefinite Connecting states.
Browser audio blocking and terminal admission failures require manual recovery.
Reconnecting does not Save, Play, Resume, restore an old render permit or consume
the paused listening budget.

An independent silent native Web Audio check used disposable Chrome 150 and
Firefox 159 profiles with explicitly restrictive autoplay settings. An initial
unactivated context remained suspended. After a trusted Enable click, the first
context was closed; 6.5 seconds later `userActivation.isActive` was false and
`hasBeenActive` true. A fresh context's resume resolved to running in both
browsers without another gesture. No sound sources or MA identities were created.
This supports same-document recovery, with browser-controlled permission fallback;
it does not establish Safari/iOS, reload or discarded-document authorization.

The complete receiver UI suite passed **270 tests** in 1.3 minutes across all
six Chrome/Firefox projects. It covers initial and denied gestures, automatic
lease recovery, hidden-but-runnable recovery, event storms, stale callbacks,
request cancellation/deadlines, explicit Disconnect during waiting and pending
tickets, rejected/hung/suspended audio unlock, exhausted retry cycles and both
BFCache event orders. These tests also check the absence of playback commands
and unauthorized sample rendering. Runtime source is `47a07e4`.

Installed source verification confirmed only `receiver.js` changed among
runtime/static files, excluding the version number. The backend was byte-for-byte
unchanged from dev18, and the installed NAS image passed **447 backend tests**.
Health-only QA and the subsequent v2 promotion passed. No MA identity was added
and no household playback or Save was performed during deployment.

Actual Arc end-to-end acceptance passed after the user made the browser available:

- Refresh Controls once to load dev19, open its receiver panel and Enable audio
  once. The receiver reached Ready at 10:02:11.145 UTC.
- DevTools per-tab Offline caused the receiver to show disconnected, with
  `transport_lost` at 10:03:24.441 UTC. Restoring No throttling displayed the
  automatic-reconnection message, then Ready at 10:03:58.469 UTC. No Reconnect,
  Enable audio or page refresh occurred between loss and restored readiness.
- Explicit Disconnect was followed by another Offline/No throttling cycle and
  a return to Controls. The receiver remained offline; reopening its panel did
  not reconnect it. This tests the user's intentional-disconnect opt-out.
- A final manual Reconnect rearmed automatic recovery and left the output online.
  The overview remained Paused at 0:11 / 6:23 with 29:49 remaining throughout
  the observed opt-out/rearm phase. No Play, Resume, Save, seek or volume action
  was performed. Network simulation was restored to No throttling and DevTools
  closed before returning control to the user.

The server's earlier initial snapshot recorded MA idle, not application progress.
Do not use the hours-earlier dev18 position as this acceptance's starting cursor.
This native pass covers a runnable Arc document's network recovery; actual OS
sleep/lock and long background availability remain distinct from this simulation.

Final server checks found zero receiver rejections or playback/Save/seek/volume
actions during this acceptance. The explicit-disconnect interval from
10:04:53.262 to the final manual verification at 10:07:17.401 UTC contained no
intermediate verification. All ten MA device configuration hashes and complete
saved configuration/revision/progress/session/daily state matched the protected
dev19 deployment backup, which already contained the current paused cursor.
The service remained healthy with no QA containers.

| Deployed dev19 artifact | Verified value |
| --- | --- |
| Runtime source | `47a07e4011ad38b8d950cf41104301fc0703411c` |
| Image | `sha256:e774201db392f97fb6f4a8d927040b9bfe4d376d0eaad79a2a0f8d946b9ace58` |
| Source manifest | `dfb8468e32aabb72549073e486a57554dca55f90da398a74c307a2dc60c87330` |

## Real lock-screen acceptance and idle-liveness correction — dev20

A fresh pre-lock snapshot at 14:04:43 UTC confirmed dev19's receiver online,
owned-marker verified and paused. The system lock command was sent just before
14:05:11 UTC. The user subsequently reported unlocking at approximately
14:36 UTC without refreshing or clicking Reconnect. Native Arc showed Ready;
the complete saved plan/configuration/progress/session/daily state matched the
fresh phase baseline, and no playback or listening-time credit occurred.

This was a functional automatic-recovery pass but **not stable lock acceptance**.
The server recorded 85 lease-expiry/recovery cycles, beginning with expiry at
14:07:44.167 UTC and verification at 14:07:45.919 UTC. Recoveries took
1.668–2.213 seconds (median 1.920) with zero rejections. Repeated connections
occurred roughly every 19–22 seconds. The older five-second telemetry deadline
was being used to tear down a healthy but idle transport on both sides.

Browser timer throttling is consistent with this observation, although server
logs do not directly measure the browser's timer execution. Chrome's
[timer-throttling documentation](https://developer.chrome.com/blog/timer-throttling-in-chrome-88)
explains why chained background timers do not guarantee one-second callbacks.

Dev20 separates verified idle transport liveness from audio eligibility. Native
WebSocket Ping/Pong still detects actual transport loss. A verified idle
connection with no permit survives stale JS telemetry; `ready()` continues to
require evidence newer than five seconds, so stale idle evidence cannot start
or credit playback. Unverified connections and all issued permits, including
in-flight preparation, retain strict expiry. A delayed idle frontend callback
reports fresh telemetry instead of destroying the socket. Wake events refresh
an existing connection and notify Controls once after acknowledgement.

The missing regression was a delayed timer callback: `clock.runFor()` had
executed every interval normally. New `clock.fastForward(20000)` cases preserve
an idle generation/socket across delayed callbacks and verify that an active
permit still fails closed. Backend tests cover stale idle connected-but-not-ready
state, denied preparation/zero credit and same-generation readiness restoration,
plus unverified and in-flight preparation expiry.

Dev20 passed **450 backend tests**, including its installed NAS image, and
**282 receiver UI tests**. Runtime source `49a417f` was deployed with its then-current
11 MA device configurations and complete saved state preserved. User progress
had advanced before that deployment; the current rollout snapshot, not the earlier
lock-phase cursor, was protected. A new long-lock test and actual OS sleep test
are still required. The new icon request did not supersede those pending gates.

| Deployed dev20 artifact | Verified value |
| --- | --- |
| Runtime source | `49a417f8f067ee02a5a318edc841a61e77b7b1b9` |
| Image | `sha256:50b17e0268f11ab8120aa12f06064e59d889e1c2f0bcc18ee9cd60df917d84e7` |
| Source manifest | `7777debc54adc7cdafe6679bee21cce1025b3c6eb75bace0de7ae5269ba9fa6c` |

## App-icon integration — dev21

The standalone Controls and receiver pages had explicitly empty favicons.
Original in-repository headphone/waveform artwork now supplies SVG and 16/32px
PNG favicons, an opaque 180px Apple touch icon and 192/512px exports. The local
Library receives the same metadata; the shared HA Library does not request
standalone icon assets. Page titles and language handling retain their existing
behavior. This adds no manifest, service worker or installation flow.

Source `0f9d5b7` passed **451 backend tests** and installed-wheel HTTP checks.
The wheel and source archive include all six icon files. The public-source checker
passed 195 files and 244 local links with reviewed PNG hashes. SVG artwork was
visually inspected at app size and 16px in light/dark tab previews. This icon-only
change does not establish iPhone installation or physical audio acceptance.

Dev21 was promoted only after the installed NAS image passed all 451 backend
tests, source/scope checks and health-only QA. All six public icon responses
matched the frozen source bytes and MIME types on QA and the main service;
Controls referenced the new metadata. Actual Arc subsequently displayed the
blue headphone favicon in its sidebar in dark mode. No user plan was edited,
saved or played to inspect the icon.

The then-current eleven MA device configurations, complete saved plans and
progress/session/daily state matched the protected deployment baseline. The
user-selected iPhone output was retained. QA and superseded stopped containers
were removed, with rollback images, data and private evidence preserved.

| Deployed dev21 artifact | Verified value |
| --- | --- |
| Runtime source | `0f9d5b71d67e7f197f5b5c8e87959f3e1fec9c43` |
| Image | `sha256:972828cd5f5a851d8308448b0237faa9293b2bfdebd3ce533adb65b205de4475` |
| Source manifest | `26fdf7bc57e9995ce431d2dda5fbcd96344d089b3d292a56460b79e159c6ff11` |

## Stable real lock-screen retest — dev21, 2026-11-14

The user authorized cancelling the earlier unsaved output draft. The saved
iPhone output was retained. A temporary local-output draft opened the existing
Mac receiver, enabled audio once and reached Ready; that draft was cancelled
without Save before the lock interval. No new receiver identity was introduced.

A fresh post-midnight baseline completed at 00:21:44.546 Singapore time. The
system was confirmed already locked by Computer Use just before 00:24:19; the
attempted lock key was not claimed as executed. The user was asked to remain
locked for at least six minutes and later reported unlocking. The final NAS
observation completed at 08:16:34.849, giving an observed evidence window of
approximately 7 hours 52 minutes. This is a lock-screen observation window,
not an assertion that OS sleep occurred.

A single intermediate check at 00:28:05 found the same verified generation and
matching MA marker. The final check again found that original generation, with
**zero disconnects, reconnects, rejections or other logged operations** throughout
the conservative lock window. This contrasts with the old 85-cycle dev19 run.

After unlock, native Arc opened the existing embedded receiver via an unsaved
local-output selection and displayed Ready. No Enable audio, Reconnect or
page refresh was used to restore readiness. No plan Save, Play, Resume, seek
or volume adjustment was performed. All eleven MA device configuration hashes,
complete plan/configuration/revision/progress/session/daily state and saved
iPhone target matched the fresh baseline.

The previous day's session had already ended naturally before this baseline:
the learning cursor remained about 83.763 seconds, while the old manual-session
remaining time was zero. It was not restored to the pre-midnight paused budget.
The pending OS-sleep phase uses a separate fresh baseline and requires actual
sleep/wake evidence; locked-screen stability does not substitute for that test.

## User-requested Sleep operation — 2026-11-14

The user was asked at 08:22:53 Singapore time to choose the system Sleep menu,
wait about a minute, then wake/unlock without refreshing or enabling/reconnecting
audio. A fresh 08:20:33 baseline retained the existing Mac receiver and saved
iPhone plan output. The later user reply reported completion of that operation.

Independent, read-only system evidence limits this result. Unified logs show
Software Sleep requested at 09:16:56.504, a sleep-state transition beginning
around 09:16:56.511, then user-activity/full-wake requests around 09:16:56.740;
the wake-end timestamp was updated at 09:16:56.969. The transition returned
towards wake within about 0.47 seconds. Sleep Count and Dark Wake Count were zero;
kernel sleep/wake timestamps were zero. This proves a Sleep request and rapid
return, not sustained one-minute system sleep. The activity source is unknown.
Raw system records and hardware identifiers remain private.

NAS transport loss occurred at 09:17:00.569; same-owner recovery was admitted
at 09:17:01.596 and verified at 09:17:01.740, **1.171 seconds** after loss, with
zero rejection. Native Arc showed the existing receiver Ready before any
Enable audio, Reconnect or refresh action. The test-only local-output draft
was cancelled afterwards, preserving the saved iPhone output. No playback,
Save, seek or volume operation was performed for this acceptance.

All eleven MA configuration hashes, saved plan configurations/revisions,
learning progress and session objects matched the baseline. A normal 09:00
schedule attempt changed only daily initialization/start markers, schedule
timestamp and status: the configured iPhone was offline, so playback did not
start. Daily played time remained zero and the full 45-minute daily budget was
preserved; the prior manual session remained ended with zero remaining time.

**Accepted:** automatic receiver readiness after the observed Sleep-operation
interruption. **Still pending:** recovery after demonstrated sustained OS sleep.
The near-eight-hour stable lock-screen result above remains separately accepted.

## Scope limits

This candidate changes receiver hosting, output-confirmation UI and automatic
connection recovery. Historical
MA transport, first-audio and accounting evidence remains scoped to its recorded
version. The new checks must distinguish simulated APIs from actual MA and NAS
integration. No current pass is attributed to tests that have not run.

Physical sound quality, Windows and real iPhone/iPad audio acceptance remain
separate. Mobile foreground use is experimental; lock-screen, long background
operation, browser freezing and always-on scheduled availability are not
established by keeping an iframe mounted. Network speakers remain required
outputs and retain their existing MA path; this UI change does not establish
their acoustic acceptance.
