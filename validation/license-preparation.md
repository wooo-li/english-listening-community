# Mutagen retention and license-package verification

Observed on 2026-11-10. This record covers licensing/package preparation after the runtime acceptance
in [0.3.0](0.3.0.md). Mutagen remains required; no listening, importing, UI or
dependency-version behavior is intentionally changed by this preparation.

## Verification scope

The preparation adds the exact GNU GPL version 3 text, a component/combined-work
licensing explanation, updated notices/contribution/install documentation and
release materials. Project-owned source remains Apache-2.0. The complete Mutagen
application uses the GPLv3 distribution conditions described in
[LICENSING](../LICENSING.md).

Preparation source revision:
`0dfd5964a52c6228a4109180695e5b546f30d650`.
Later evidence-only edits do not change the runtime or license-packaging inputs.

Package metadata, wheel/source-archive contents and the actual NAS image carry
LICENSE, COPYING, LICENSING.md, NOTICE and THIRD_PARTY_NOTICES.md. Their bytes were
compared with the reviewed source. The unmodified GNU GPLv3 text is 35,149 bytes,
SHA-256 `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`,
obtained from [GNU](https://www.gnu.org/licenses/gpl-3.0.txt).

## Preparation gates

| Gate | Status |
| --- | --- |
| Exact GNU GPLv3 text | Verified against GNU-published text |
| Project source/dependency/UI behavior unchanged | Exact input/manifest comparison passed; dependency declarations unchanged |
| Source privacy and documentation links | 88 source files and 89 local links passed before evidence-only updates |
| Wheel/sdist license contents and metadata | Five materials included with matching bytes; Apache source-archive metadata and retained Mutagen requirement verified |
| Standard image license files | GitHub container job passed the five-material check |
| Actual NAS image, health, preserved state and license files | Passed; 182 backend tests and 12 isolated HTTP checks; health/version and installed source/material hashes verified |
| CI provenance | Python 3.13/3.14, package and container checks passed at the preparation revision; use the latest workflow below for the release commit |

## NAS verification

The updated NAS image runs Python 3.14.7 and retains Mutagen 1.48.1 under its
upstream GPL-2.0-or-later metadata. All 182 tests passed without failures, errors or
skips in the actual installed candidate application. The configuration-only check
ran under UID/GID 1000:100 with networking disabled, without creating a database.
Twelve fresh HTTP/API checks used separate temporary state and did not play audio
or commit imports.

Only the listening application container was recreated. Private configuration,
saved plan/draft revisions, learning progress, sessions, daily budgets, skip and
schedule state were preserved. HA/MQTT identities, the card bytes and the other
MA/HA/broker/proxy container identities were unchanged. Sixteen installed runtime
and licensing files matched their source hashes. Consistent private rollback
backups were copied and verified before deployment; the database was not rewound.

Application, dependency, HA/UI and deployment input hashes were compared with the
previously accepted runtime revision `d33eb9d7e955f94403775284fea118ee7a27195d`.
The pinned NAS base and Python dependency declarations are unchanged; only the
image's licensing COPY inputs changed. The engine SHA-256 remains
`821a4857effb0c4c57fa101c6bcbbd186afcce0993ec522526f7b7e3cd36cab5`.

Prior real-player evidence is inherited on that explicit equivalence basis. No
new audible playback test is claimed for this license/package-only update. The
earlier five-scenario Chrome record and its acoustic/device limits remain in
[0.3.0 acceptance](0.3.0.md).

## Publication gate

The release commit must have a successful
[current CI workflow](https://github.com/wooo-li/english-listening-community/actions/workflows/ci.yml?query=branch%3Amain).
Actions history/logs and artifacts must be reviewed privately before a visibility
change. Earlier runtime/UI acceptance is not a substitute for a failed release
workflow. A private draft release records the reviewed target; publishing it and
changing repository visibility remain explicit later actions.

Repository visibility and release publication are separate actions. Preparing
these gates does not publish the repository, an image or a binary bundle. See
[RELEASING](../docs/RELEASING.md).
