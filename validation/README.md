# Validation and acceptance

This directory contains reusable test procedures and sanitized release evidence.
It does not contain a household's live state, media history, personal paths,
credential-bearing database or operational backup locations.

The [Windows speaker-only installer acceptance record](windows-speaker-installer.md) covers pairing from an empty user profile and automatic reconnection after signing back into Windows.

## 2.1 standalone first installation

Verified the 2.1.0.dev4 [installation guide](../docs/installation.md) on Docker Desktop for Mac (Apple silicon) with fresh application data and an existing MA server on a separate NAS. The single service passed the configuration check and reported healthy. The build used the official Python image mirrored on public ECR and a public PyPI mirror for the pinned requirements.

In desktop Chrome, a new household account completed first-run setup, opened an existing MA playlist in Library, saved it to a plan with a Bowers & Wilkins Zeppelin DLNA output, and started manual playback. MA reported both the player and its queue playing; successive queue positions advanced from 3.2 to 11.2 seconds on the same track. The plan saved the advancing position and the speaker reported paused after the test. This verifies device-reported playback. Acoustic output was not independently measured. The test used existing media; it did not exercise new uploads across hosts.

## 2.1 local playlist management

See [2.1.0.dev1](v2.1-playlists.md) for the local backend/UI and isolated real MA
verification. The new line uses MA playlists directly and supports multiple audio
files. NAS promotion and additional actual-browser acceptance are separate.

## 2.0 Web receiver development preview

The [dev13 Web receiver record](v2-web-receiver.md) covers 439 backend passes
locally and in the NAS image, 351 UI passes, actual pinned-SDK playback on Mac
Chrome, the 12-occurrence cycle and separate final three-clip/tail regressions.
NAS controls, immediate reconnect and the state-preserving live v2 upgrade also
passed; existing v1/MA/HA/MQTT services remain unchanged. Windows/iOS, physical
sound, mandatory B&W network-speaker acceptance and background/lock behavior are
not established by these software/deployment results.

## 2.0 schedule UI

The [2.0.0.dev5 banner record](v2-schedule-banner.md) verifies the actual deployed
status strip, edit/save behavior and Simplified Chinese listening terminology. The development lock
removal below remains in effect.

## 2.0 GUI scheduling controls

The [2.0.0.dev4 scheduling record](v2-gui-scheduling.md) supersedes the initial
lock/allowlist profile. Each plan is controlled by its saved GUI switch; shared
MA outputs are available normally. Older counts below remain historical evidence.

## 2.0 standalone development

The [standalone slice verification](v2-standalone-development.md) covers independent
login/controls/Library, shared-MA safeguards, the isolated NAS app, and dedicated
Web control tests. It does not establish a completed family installer or physical
network-speaker acceptance.

The [2.0.0.dev2 language verification](v2-language-switching.md) adds live
English/Chinese preference, cross-tab synchronization, draft/upload preservation
and a separate NAS upgrade record without speaker commands.

The [2.0.0.dev3 password boundary record](v2-password-length.md) verifies the
inclusive 8-character minimum and existing-account compatibility.

## Historical 1.0 maintenance

The bundled reverse proxy was removed on 2026-11-12. Current deployment has four
services; direct URLs replace the former hostname-routing entry points. See the
[proxy-removal verification](1.0-proxy-removal.md). Older proxy results below are
historical evidence for the frozen baseline, not a current supported feature.

## 0.3.0 baseline

| Gate | Status |
| --- | --- |
| Backend suite | 182 passed locally; Python 3.13/3.14 CI passed |
| Actual-card Playwright browser checks | 39 passed across desktop, mobile and dark mode |
| Setup artifacts and Compose validation | Passed; generated HTTP/HTTPS proxy configuration passed Nginx syntax checks |
| Complete backend suite in actual candidate NAS runtime | 182 passed in Python 3.14.7, using the installed application |
| Real MA/player cycle, controls, EOF and budget acceptance | All five Chrome scenarios passed |
| Production HA/MQTT path and saved-state compatibility | Passed; 14 live HA UI views passed; saved state and legacy identities preserved |

See the [sanitized acceptance record](0.3.0.md) for the tested source revision,
runtime, measurements and limits. These are distinct gates: local unit/browser
results alone do not establish a real player or NAS runtime result.

Later Mutagen-retention licensing and artifact preparation is tracked separately
in [license-package verification](license-preparation.md). It preserves the accepted
runtime behavior and does not publish the repository or an image automatically.

## Per-plan output deployment

The per-plan output change was deployed and verified separately from the 0.3.0
baseline. The [per-plan output acceptance record](per-plan-output.md) identifies
the tested source, image and HA card, with the limits of each check.

| Gate | Status |
| --- | --- |
| Local backend suite | 213 passed |
| Actual-card Playwright suite | 72 passed |
| Complete backend suite in the actual NAS image | 213 passed with Python 3.14.7; no skips; installed source verified |
| NAS HTTP/API checks | 16 passed; no production-state writes |
| Real Chrome controls and MA log checks | Passed; production state unchanged; volume restored; zero detected empty-audio warnings or decode errors |
| Upgrade preservation | Progress, budgets and revisions preserved; only expected player-ID migration fields added; private configuration and MQTT identities retained; other containers not restarted |
| Live HA desktop/mobile overview, edit, Refresh and Cancel | Four deployed views passed; no JavaScript errors or playback commands; saved state unchanged |

Multi-device routing, delayed-volume rejection and device-specific recovery are
covered by automated fakes. A second online hardware output was not available for
this run. B&W/Zeppelin still needs real-device acceptance. These software results
do not claim a new human listening or subjective audio-quality confirmation.

## Immediate output switch on Save

The later immediate-switch behavior supersedes the original per-plan rule that
deferred output edits until a new session. Its evidence is tracked separately in
[immediate output-switch acceptance](output-handoff.md); the earlier 213-backend /
72-browser counts above are historical and must not be reused as acceptance of
this behavior.

| Gate | Status |
| --- | --- |
| Local backend suite | 231 passed |
| Actual-card Playwright suite | 87 passed across desktop, mobile and dark mode |
| Complete backend suite in the actual NAS image | 231 passed with Python 3.14.7; no skips; installed source verified |
| NAS HTTP/API checks | 16 passed; no production-state writes |
| Real Chrome controls and MA logs | Passed; production state unchanged; volume restored; zero detected empty-audio warnings or decode errors |
| Seeded paused-session retarget using real MA reads | Passed; immediate target update; state/budget preserved; no MA writes or queue/volume changes |
| Production promotion | Healthy; configuration, budgets, progress, revisions and HA/MQTT identities preserved; other containers not restarted |
| Live HA deployed overview/edit/Refresh/Cancel | Four views passed; draft/selection retention and no extra catalog polling; no JavaScript errors or playback commands; saved state unchanged |

The real paused-session fixture did not transfer audio between two physical
outputs. Playing handoff and its failures are covered by automated multi-player
fakes. B&W/Zeppelin, live two-device routing and human acoustic confirmation remain
separate acceptance work.

## Reproduce

The later [browser receiver technical experiment](browser-receiver-poc.md)
records 12 isolated lifecycle checks, 13 real-Chrome checks locally and again
against an isolated NAS container, plus three nonsecure HTTP decode/disconnect
checks. It does not deploy the proposed family-facing receiver UI, establish
Windows support or replace human confirmation of physical sound.
The integrated v2 receiver now has its own [candidate record](v2-web-receiver.md);
the prototype remains historical evidence and an isolated experiment. The
[direct-file backend](../docs/design/local-playback-backend.md) is deferred and has
no acceptance result. Existing receivers are evaluated first for NAS services
with output on a separate computer.

The [native Mac receiver trial](native-receiver-macos.md) records secure pairing,
10 scoped catalog/Engine control checks and a playing-reconnect observation with
a targeted follow-up. CLI identity/pairing survived restarts; offline time froze
the budget. Reconnection did not automatically play, but the existing engine
needed about 8.08 seconds to settle to Paused; explicit Resume retained the
session. Actual sound, deployed HA UI interaction, login/background startup,
sleep/wake, Windows, MA restart and two-device transfers were not accepted by
this trial. It changed no production listening service or plan.

- Run Python and browser checks using [development](../docs/development.md).
- Generate A/B/C audio with `tools/make_audio_fixture.py`, import it normally and
  run the explicitly enabled [manual playback harness](manual/real_playback.py).
- Use [QNAP operations](../docs/deployment-qnap.md) for installed-image checks,
  consistent backups, production-state comparison and rollback.

A public release report should record version/revision, runtime/component versions,
test type/count, expected and observed sequence/accounting, and limitations.
Use generic fixture labels instead of private filenames or device IDs. Do not
publish raw logs, credentials, database snapshots or private backup paths.

Tests of midnight/session rollover use controlled clocks; actual multi-day usage
is a separate acceptance observation. A supported MA integration does not prove
every output/provider works. Human listening and software stream/state verification
must be described separately.

## 2.0 feasibility only

[Managed MA bootstrap and restart checks](v2-managed-ma-feasibility.md) passed
22 scoped API checks in a disposable isolated instance. This is not independent
UI/auth, consumer installation or network-speaker playback acceptance. 1.0
production state remains separate and unchanged.

- [2.0 logs and diagnostic exports](v2-observability.md): retention, correlation,
  privacy, NAS-owner access and the dev12 compact-history A/B acceptance.
