# 2.0.0.dev1 standalone development verification

Date: 2026-11-12. Branch: `develop/2.0`. This is an isolated development slice,
not a replacement for stable 1.0 or a finished end-user installer.
The [machine-readable record](v2-standalone-development.json) contains no household
URLs, account credentials, device IDs or private paths.

## Verified behavior

| Gate | Result |
| --- | --- |
| Backend, Python 3.13.5 on Mac | 291 passed, fake/local endpoints |
| Backend, actual NAS Python 3.14.7 runtime | 291 passed in a disposable container with `--network none` and source/test mounts only |
| Standalone browser suite | 27 passed across desktop light, mobile light and desktop dark |
| Existing HA Library browser regression | 15 passed against the mode-aware Library |
| Actual standalone UI against shared MA | First account, device/playlist selection, Save, Play and Pause passed; progress retained; zero page errors |
| Actual NAS HTTP composition against shared MA | Ephemeral QA account/store, catalog, exact device filter, disabled-plan save, enabled-plan rejection, Play/Pause/Resume and 15% volume passed |
| New NAS development app | Separate container, private data and port; healthy before/after its own restart |
| Stable installation | Four container IDs/start times and the 1.0 config hash unchanged |
| Fresh main development account | Unclaimed, with private first-setup code retained across restart |
| Artifact material and UI assets | License metadata/material checks passed; all four UI assets included byte-for-byte |

The dedicated Web receiver connected to the existing MA Sendspin endpoint through
the pinned SDK's public `SendspinPlayer` API. Browser audio was unlocked by an
explicit button gesture. The real NAS smoke test used an ephemeral store rather
than creating or resetting the main development household account. It paused the
receiver before cleanup. No test selected an existing household Web output or
B&W Zeppelin. All output writes passed through the exact-ID development guard.

The physical speaker was not confirmed by a person. Browser/MA state and retained
positions establish software control behavior; they do not establish acoustic
quality or audibility. Prior 1.0 audio results are separate evidence.

## Safeguards exercised

Tests reject foreign/missing output IDs, forwarded/protocol/grouped outputs,
wrong queues, unknown/global/configuration/administration commands and stale
retargeting during asynchronous preflight. Empty selections never fall back.
Scheduling is blocked both on save and at runtime, including persisted enabled
plans and direct scheduled starts. Development rejects HA authentication and
MQTT configuration. Backend tokens and setup codes are absent from public context.

The UI preserves local drafts, focus and slider edits across progress polls,
rejects stale read responses after Save, supports request errors and sign-out,
uses manual device refresh, and keeps Library review/save inside the standalone
interface. Existing HA-mode Library locale behavior remains covered.

## Deployment and limits

The additional app shares only MA and the audio/library content; it has independent
config, sessions, plans, progress and upload staging. No stable container was
restarted or reconfigured. The MA process, version, providers and account setup
were not changed. The main dev instance starts with all three plans disabled;
its schedule lock is active even if stored state later contains an enabled plan.

The app uses the NAS compatibility Dockerfile and existing cached upstream runtime;
no image was published. The immutable deployed image is recorded privately, along
with source hashes, logs, browser evidence and before/after metadata. Only source
and sanitized results belong in this repository.

Remaining gates: family-facing server installation and MA onboarding, one-click
receiver onboarding, account recovery and credential rotation, supported upgrade
and backup workflows, human audio confirmation, and mandatory network-speaker
acceptance. MA cannot make group-check/write atomic; keep the development receiver
ungrouped and exclusively used by the development environment.

## Later control policy update — 2026-11-12

The sections above preserve the exact scope and results of the first restricted
slice. References there to a "stable" or "production" 1.0 installation described
the assumption at that time; the user clarified that both 1.0 and 2.0 are unused
development environments, not household production systems.

The current design removes the system-forced schedule lock and device allowlist.
Users manage Schedule Enabled/Disabled per plan in either GUI. Both apps can
select MA's available outputs and retain independent state, with one active plan
per app and no cross-instance conflict arbiter. The user accepts and coordinates
shared-output conflicts. Retired `dev_mode` and `dev_player_ids` JSON fields are
ignored for migration and provide no restrictions.

See [the current development guide](../docs/v2-standalone-development.md) and
[the latest design decision](../docs/design/v2-feasibility.md#current-deployment-and-control-decision--2026-11-12).
The earlier counts and safeguard results above are not validation of this later
change. New software/NAS checks must be recorded separately; receiver packaging,
installer work, human audio confirmation and network-speaker acceptance remain
unfinished.

The later checks are now recorded in [GUI-controlled scheduling verification](v2-gui-scheduling.md).
