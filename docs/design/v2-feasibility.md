# 2.0 feasibility: independent controls and managed Music Assistant

Historical 2.0 feasibility notes. For the 2.1 Mac installer and standalone Compose steps, see [Installation](../installation.md). At the time of this study the end-user installer was incomplete. Network speakers, including the B&W Zeppelin scenario,
are mandatory. Both 1.0 and 2.0 are development environments, not household
production systems. Their apps and state remain separate while sharing MA.

The frozen source is `v1.0-baseline` (`889953be582386c7cf15b290482a85296fd36e15`)
on `release/1.0`. That backup label intentionally retains the package's `0.3.0`
identity and actual deployed image/version. See the
[1.0 snapshot record](../release-notes/1.0-baseline.md).

## Product boundary

The user installs one supported Server package and, only for computer speakers,
a Receiver App or a browser receiver. The Server may manage several internal
processes/containers. Users should not need a source checkout, Python, token/ID
copying, JSON/YAML editing or separate MQTT configuration.

Keep the current listening engine's schedules, budgets, repeats, progress and
one-active-plan rule. Give it an independent web interface, authentication and
first-run setup. MA remains an internally managed playback/media component so
network speakers remain supported. HA becomes an optional integration rather
than an installation prerequisite. The original feasibility harness alone does not implement those changes. The
[standalone development slice](../v2-standalone-development.md) now implements
independent sign-in, controls and Library; guided installation remains pending.

## Gates before implementation commitment

| Gate | What must be established |
| --- | --- |
| Fresh managed MA | Provision an administrator and backend credential through supported APIs, without exposing credentials to the family UI |
| Audio directory | Drive MA's setup flow, register a selected mounted directory and retain the returned provider ID |
| State and recovery | Restart with preserved identity/configuration; retry a partial setup without duplicate users/providers |
| Speaker protocols | Configure the required player providers and verify discovery/pairing on a real LAN |
| B&W Zeppelin | Actual playback, pause/resume, seek, volume, reconnect and learning/budget acceptance using an isolated test target |
| Independent controls | Replace HA/MQTT presentation/login coupling while preserving current learning rules and current HA users' migration path |
| Credentials | Define expiry/rotation/recovery and keep backend credentials away from receivers, browser URLs and public logs |
| Delivery | Supported server package, guided setup, receiver installers, upgrades, backup/restore and actionable diagnosis |

The first experiment covers only MA bootstrap/provider/catalog APIs inside a
fresh container using a dedicated internal-only Docker bridge, synthetic media
and a dedicated data volume. The initial `--network none` attempt could not start
MA discovery; see the recorded network requirement below. It must not mount production data, publish ports, run a second household
scheduler or send playback commands. Successful bootstrap cannot establish
network-speaker playback or consumer-ready installation.

## Prototype

`tools/v2-feasibility/bootstrap_ma.py` uses only stdlib and supported MA HTTP APIs.
It requires `--disposable`, `EL_V2_DISPOSABLE=1`, a loopback MA endpoint, an
unconfigured server and no existing private test state. Its public report excludes
passwords, tokens, raw IDs, private URLs and paths; the private state is mode 0600.
Do not run it against a household MA instance.

MA 2.10.9 has setup flows: create providers via `config/providers/setup` and
`config/flows/submit`, retaining the returned instance ID. `config/providers/save`
updates an existing provider rather than creating a new one. Flow objects also
have nullable `result` fields; only unwrap actual RPC envelopes.

No image/container or binary is published by this experiment. Dependency and
redistribution requirements from [LICENSING](../../LICENSING.md) still apply.

## First scoped result — 2026-11-12

This section preserves the initial experiment's terminology and results. The
current environment/control policy is recorded in the final decision below.

The [initial MA feasibility record](../../validation/v2-managed-ma-feasibility.md)
contains 16 fresh-bootstrap checks and six restart/protocol-readiness checks.
They passed using supported MA APIs without HA or MQTT; three synthetic files
were indexed. In this fixture AirPlay became enabled/loaded automatically, so
the protocol check reused that instance instead of creating a duplicate.

Pinned MA discovery could not start with Docker `--network none`, or with an
internal bridge using default interface selection. The supported
`core.discovery.values.zeroconf_interfaces = "all"` option selected the internal
bridge interface explicitly. Only the stopped disposable instance's settings
were seeded with that documented option. Production data was never mounted.
This establishes an installation/network-profile requirement, not LAN speaker
acceptance. The final product installer must choose and validate the appropriate
network configuration rather than ask users to diagnose multicast errors.

The temporary container, network, data and credentials were removed afterward.
All five production containers retained their IDs and start times. The 1.0
source/tag and installed runtime were not changed by the feasibility run.

Remaining gates include independent English Listening UI/auth, actual network
speaker discovery/pairing/audio (B&W Zeppelin is mandatory), partial-setup
recovery, backend credential rotation, receiver packaging and normal-user
installation/upgrade acceptance. Do not describe these 22 API checks as a
finished 2.0 product or completed network-speaker test.


## Initial development deployment decision — 2026-11-12 (superseded)

The first standalone slice shared the existing MA instance and its catalog/audio.
It added only a separate
2.0 listening app, port and private data directory. Keep every 1.0 service and
configuration intact. The development app must use local authentication, no
MQTT, runtime-disabled scheduling, and exact dedicated ungrouped Web outputs.
Do not run a second MA or change router/network configuration for this slice.
Network-speaker acceptance remains a separate future gate.

## Current deployment and control decision — 2026-11-12

Both versions are still development environments and have not entered household
production use. Continue sharing one MA server, its audio files, playlist catalog
and available outputs. Keep separate application containers, ports, configuration,
household sessions, plans, learning progress and upload staging. Standalone 2.0
does not need HA or MQTT for its controls; the 1.0 HA/MQTT app remains intact.

Remove the system-forced development scheduling lock and output allowlist. Users
control every plan through **Edit plan → Schedule → Enabled / Disabled** in either
version and select outputs from MA's device catalog. New plans still default to
Disabled. The former `dev_mode` and `dev_player_ids` keys are ignored only for
loading earlier JSON configs and do not enforce restrictions.

Each app retains one active listening plan internally. There is no cross-instance
device reservation or playback arbiter. Both may address the same device; their
manual commands or schedules can interfere. The user accepts and manages that
conflict through the two GUIs. Ordinary output availability, scheduled-busy checks
and output-switch confirmation still apply, without creating a new global lock.

A dedicated Web receiver remains a useful test tool, not a required target. The
first slice's restricted validation records remain historical and do not prove
the updated behavior; see [the appended record note](../../validation/v2-standalone-development.md#later-control-policy-update--2026-11-12).
Server/Receiver installers, guided MA onboarding and network-speaker acceptance,
including B&W Zeppelin, remain pending.
