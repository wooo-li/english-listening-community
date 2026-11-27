# Immediate output-switch acceptance

This record covers the change that switches a session's output when **Save plan**
succeeds. It supersedes the output-timing behavior in the earlier
[per-plan output record](per-plan-output.md), which deferred a saved output change
until a new session. That earlier record and its test counts remain historical.

## Tested artifacts

- Application source revision:
  `3325dce6bf16109fd9522390656bb9cbce67008c`.
- Actual NAS image ID:
  `sha256:64cca1e03fffd359745a844b666aacf017a9d9869fd943b392c25b59656d622d`.
- Installed HA plan-card SHA-256:
  `714ccabdefcded666bdd9123f17e7d9e75220f74a688866976a6e3d5bf70802d`.
- Actual NAS Python: `3.14.7`. Tests verified the installed application source
  against the candidate. Later documentation-only evidence commits do not change
  the tested runtime/card bytes.

## Observed gates

| Gate | Observed result |
| --- | --- |
| Local backend regression and handoff/failure scenarios | 231 passed |
| Actual-card desktop/mobile/dark-mode checks | 87 passed |
| Complete suite in the actual NAS image | 231 passed; Python 3.14.7; no skips; installed source verified |
| NAS HTTP/API checks | 16 passed; no production-state writes |
| Real Chrome controls and MA logs | Passed; production state unchanged; volume restored; zero detected empty-audio warnings or decode errors |
| Paused-retarget fixture against real MA reads | Passed without MA writes or queue/volume changes; production state unchanged |
| Production promotion | Healthy; settings, budgets, progress and revisions preserved; HA/MQTT identities and other containers retained |
| Deployed HA overview/edit/Refresh/Cancel verification | Four views passed; no JavaScript errors or playback commands; saved state unchanged |

## Automated handoff and failure coverage

Automated multi-player fakes verify that a playing Save stops the old output before
starting the selected one, while a paused Save retargets without sound. Position,
occurrence indices, remaining budget and learning progress survive an output-only
transfer. Streaming waits do not consume listening time. Ready, ended and skipped
plans do not auto-start; saving a paused/inactive plan does not interrupt another
active plan.

Failure checks distinguish destination preflight or an unconfirmed old stop from a
destination-start failure after a confirmed stop. The former keeps the saved target
unchanged and never starts the destination. The latter retains the new saved target
and checkpoint with a paused session or durable stop-recovery gate, and returns a
negative acknowledgement rather than false success. A matching saved configuration
must not hide that negative result. Tests also cover old-player delayed-volume
rejection, destination-volume isolation and restart/recovery ownership.

Ordinary learning/timing edits retain next-session semantics; confirmed playlist or
progress reset retains its existing destructive-reset behavior.

## Real MA paused-retarget check

A disposable paused fixture was seeded with a session target different from its
saved Chrome target. Saving the unchanged configuration immediately retargeted
that session to the saved Chrome output while keeping it paused. The observed
position, repeat/round indices, session identity and 420-second remaining budget
were preserved. The saved round setting was 5 while the current session retained
its original round setting of 2, verifying that only output changed immediately.

The check used actual MA read operations and issued no MA writes. The device's
queue and volume were unchanged, and production state was unchanged. This was a
seeded session-identity test, not a transfer from one real playing device to a
second real device.

The real Chrome controls check separately established working software playback,
pause/resume and preserved state with restored volume and no detected MA stream
warnings. It does not establish real two-device handoff or a new human listening
or subjective audio-quality confirmation.

## Deployment and limits

The candidate was promoted and the resulting service was healthy. Saved
configuration, listening budgets, learning progress and revisions were compared
and preserved. Private installation configuration and HA/MQTT identities were
retained; the other service containers were not restarted.

Live HA checks passed for desktop Plan 1/2/3 and mobile Plan 1. Read-only Output
device and its editor occupied the same Plan settings location. Manual Refresh
preserved both device selection and the edited plan-name draft; unavailable
selections remained present and disabled. Cancel preserved saved settings.
Each tested view sent one initial catalog request and one manual request, with no
extra catalog polling. The run observed no JavaScript errors, blocked writes or
playback commands. Before/after saved configuration, drafts, revisions, progress,
sessions, daily ledgers and skip markers were equal.

These deployed views exercised overview, edit, Refresh and Cancel; they did not
perform a playing output transfer through Save. Playing handoff between devices
is currently established by automated multi-player fakes, not two real outputs.
B&W/Zeppelin still needs real-device acceptance. A short stream-start gap is
possible, and network-failure rollback or automatic resumption on the old speaker
is not promised.

Public evidence excludes private host paths, device IDs, credentials, raw state and
household recordings. Physical routing, acoustic confirmation and long-term use
must remain distinct from the software results above.
