# Per-plan output acceptance record

Observed on 2026-11-10. This record covers the per-plan output change after the
original [0.3.0 acceptance](0.3.0.md) and
[license-package verification](license-preparation.md). Those historical records
are retained; their results are not relabeled as tests of the new output behavior.

## Tested artifacts

- Application source revision:
  `d2ab64c7c983685674f4e6e698d6ebbddddf7a09`.
- Actual NAS image ID:
  `sha256:4450dcc47ed074ae321b2952c32da53ddba077493f178d7bb4abacbf9bce8ead`.
- Installed HA plan-card SHA-256:
  `8ec8533209bddadfe6cdc7f46b6f8597946cc18ca8b9e85e95284902ec8cacdd`.
- Actual NAS Python: `3.14.7`. Installed application source was verified against
  the candidate before acceptance. Later evidence-only documentation commits do
  not change the tested application or card bytes.

## Automated and HTTP checks

| Check | Observed result |
| --- | --- |
| Local backend suite | 213 passed |
| Actual-card Playwright suite | 72 passed |
| Complete backend suite in the actual NAS image | 213 passed; no failures, errors or skips; installed source verified |
| NAS HTTP/API integration | 16 checks passed; no production-state writes |

Automated coverage includes per-plan player identities, legacy default migration,
retaining a session's original output after saved edits, player-specific queue and
seek/pause/recovery targets, and availability/volume isolation. A delayed volume
request carrying an old `expected_player_id` is rejected before changing either
device's volume. MQTT catalog refresh is explicit, acknowledged and deduplicated;
a failed refresh retains the previous list. Device-state polling does not poll
the device catalog.

Browser checks cover the saved Output device at the top of Plan settings and the
editing dropdown/Refresh in the same position, initial versus manual catalog
refresh, draft retention, unavailable selections, save/cancel and plan isolation.
These fixture tests establish software behavior; they do not prove discovery or
streaming compatibility for an arbitrary physical speaker.

## Real Chrome controls

The deployed candidate passed the real Chrome control check against MA. The
software report confirmed that production state was unchanged and that temporary
volume was restored (`volume_restored: true`). MA logs for this run contained
zero detected empty-audio warnings and zero detected decode errors.

This is new software control/stream-state evidence. It is not a claim that a
person listened to the result or confirmed subjective sound quality. The earlier
five-scenario cycle/EOF/budget measurements remain separately scoped in the
original 0.3.0 record.

## Deployment and preserved state

The actual candidate image was promoted on the NAS. Progress, listening-time
budgets and saved revisions were compared across promotion and preserved. The
only expected plan-state differences were filling missing `player_id` values in
saved configuration, drafts, session configuration and pending configuration as
part of legacy migration. There was no learning reset or budget/revision change
to make the checks pass.

Private installation configuration and existing HA/MQTT namespace identities were
retained. Only the listening application was redeployed; the other service
containers were not restarted. Public evidence excludes private host paths,
connection details, device identities, recordings and raw state databases.

## Deployed HA interface

Four live HA views passed: desktop Plan 1, Plan 2 and Plan 3, plus mobile Plan 1.
The expected installed card was checked through the real HA/MQTT/service path.

- Output device appeared only in Plan settings; the dropdown appeared only in
  Edit plan, at the matching settings position.
- Manual Refresh preserved both the selected device and an edited plan-name
  draft. Offline options remained disabled and retained in the list.
- The initial catalog load plus one manual Refresh produced two catalog requests
  in the checked interaction; no additional periodic catalog refresh occurred.
- Cancel discarded local edits. Configuration, server-side drafts, revisions,
  progress, sessions and daily state were identical before and after the checks.
- There were zero JavaScript errors and zero playback commands.

These live checks complement the fixture-based browser suite without changing
production plans or starting audio. They do not add a second physical output to
the real-player acceptance scope.

## Limits

Only the available Chrome output was used for the new real-player check. There
was no second online hardware output for live cross-device routing. Multi-device
routing, delayed-volume rejection and device-specific recovery were tested with
automated fakes, not two physical players. B&W/Zeppelin remains pending real-device
acceptance.

The service still permits only one active listening plan. Per-plan output choices
do not imply simultaneous independent multiroom playback. Human audio-quality,
other providers and actual multi-day operation require their own observation.
These checks do not publish a repository, release or container image.
