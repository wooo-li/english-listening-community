# Local playback backend for macOS and Windows

Status: deferred, unimplemented direct-file backend proposal. Earlier on
2026-11-11 this was preferred for local computer audio. The later clarification
was NAS-hosted services with playback on a separate computer, for which existing
[native Sendspin receivers](local-speaker-macos-windows.md) and the
[browser receiver](browser-receiver.md) are suitable options to evaluate first.
Scoped native Mac receiver results do not validate this direct-file backend.
The design below is retained for a future MA-independent playback requirement;
implementation and platform acceptance remain open.

## Purpose and alternatives

A fixed household listening computer should run scheduled sessions without
keeping an audio receiver tab open or handling browser audio activation.
The local player should read audio files and use the computer's system audio
output while retaining the existing listening plans and learning rules.

| Approach | Audio path | Decision |
| --- | --- | --- |
| Existing network speakers | Engine → MA → selected speaker | Keep the shipped behavior |
| Dedicated browser receiver | Engine → MA → browser receiver → system audio | Technically demonstrated; defer production integration |
| Native Sendspin receiver | Engine → MA → native receiver → system audio | Evaluate existing receivers for fixed computers; scoped Mac software validation recorded separately |
| Direct local playback backend | Engine → native player → system audio, reading files or cached media | Defer; consider if direct-file or MA-independent playback is needed |

The browser experiment demonstrated feasibility, not a need to ship the feature.
Its useful case is temporary, installation-free playback on another computer.
For a fixed household device, an existing native receiver may avoid daily tab
lifetime and browser audio activation work while preserving MA integration.
The receiver evaluation takes priority over building a new playback backend.
The browser's tested stream was not found defective; dedicated production UI
integration remains open.

See the [native receiver proposal](local-speaker-macos-windows.md) and
[browser receiver design](browser-receiver.md) for the alternatives and their
separate validation scopes.

## Architecture and responsibilities

```mermaid
flowchart LR
    HA[HA family controls] --> Engine[Listening engine]
    Engine --> MA[MA playback backend]
    MA --> Speaker[Network speaker]
    Engine --> Local[Native local playback backend]
    Files[Local files or NAS files/cache] --> Local
    Local --> OS[System audio output]
```

The engine remains the single authority for plan configuration, per-day schedules,
session budgets, track repetitions, playlist rounds and durable learning progress.
The local backend opens the audio output, decodes/renders media and reports
playback observations. It must not introduce another scheduler or independently
increment repetition/round counters. HA continues to present family controls.

Existing engine code is coupled to MA queue commands, queue-item ownership and
telemetry. Reusing the learning rules therefore requires an explicit playback
backend interface and refactoring; the current MA adapter is not already a
generic local player interface. MA's existing behavior and saved plans must remain
compatible throughout that work.

Local playback here means direct audio output by a native process on the named
listening computer. It does not mean the browser displaying HA, the NAS by
default or a container automatically gaining the host computer's speakers.

### Process location

Start the local proof of concept with the engine and native player on the same
Mac or Windows computer. HA can remain on another host. This separates local
audio/learning validation from a remote-agent control protocol.

Run one authoritative engine per shared plan/state store. Moving a plan to a
desktop engine must not leave the NAS scheduler executing another copy of it.
A remote-agent deployment has one central engine, rather than a scheduler in
every receiving computer.

If the engine later remains on the NAS, the listening computer needs a native
agent with authenticated commands, stable identity and trustworthy playback
observations. The NAS sends control; the agent reads/caches the media and renders
it locally. MA streaming is not required in that audio path. This topology adds
connection ownership, expiry and recovery work and needs separate acceptance.

A fully supported Docker Desktop installation of HA, MA, MQTT and the listening
service is also a separate deliverable. The first local-audio experiment does not
establish that complete desktop installation profile.

## Media resolution and storage

Support local files first, then a configured NAS share or authenticated download
with a local cache. NAS-hosted audio still requires network file access; the
change removes the MA-to-receiver audio stream from the local playback path.

The current Library and playlist import flow use MA catalog identifiers. A local
backend needs a resolver from a playlist/track identity to a readable local file,
share or cache entry. An MA URI is not a filesystem path, and a provider's private
path must not be guessed or exposed in the family UI. Remote agents also cannot
read the NAS container's mount path directly.

It is acceptable for an early local backend to obtain playlist metadata from MA
while playing files directly. A complete local installation with no MA dependency
would additionally require decoupling catalog/import services; that work is not
implicitly delivered by the playback backend.

Resolve missing files, cache readiness, access permissions and cleanup before
starting a session. Keep cache/media configuration outside Git. Define offline
availability explicitly rather than promise that every NAS playlist is cached.

## Proposed backend contract

Exact API names and payloads remain to be designed. The interface needs these
operations and observations:

| Capability | Required meaning |
| --- | --- |
| Identity and availability | Stable backend/device identity and reported audio readiness |
| Prepare and play | Play an engine-selected occurrence from its saved position, with a request/session identity |
| Pause and stop | Confirm quiet, or retain explicit uncertain-stop recovery ownership |
| Seek | Keep paused seeking silent; reject stale occurrence/output requests |
| Position and completion | Report observed position and trustworthy EOF for the exact owned occurrence |
| Volume | Adjust the selected output's live level without copying another device's volume or unmuting OS audio |
| Loss and restart | Preserve the last trustworthy checkpoint and block unconfirmed or stale playback |

The engine should consume normalized observations without inferring completed
repetitions from a queue clock, connection status or mere command acknowledgement.
An abrupt crash can recover a durable checkpoint; sample-exact final-position
recovery is not promised. OS/hardware audibility remains distinct from software
rendering observations.

For a remote native agent, commands and observations also need session/output
identity, request deduplication and connection generations. A stale disconnect
must not pause a replacement session or a different output.

## Playback rules and device selection

Preserve `AA BB CC → AA BB CC` for two plays per track and two rounds. Pause
freezes the listening budget; Resume retains that session. Manual listening has
a separate budget by default, with optional sharing of the scheduled target.
Both advance the same learning cursor. Local midnight expires unused session
time without resetting learning. Skip/Undo skip and confirmed learning reset
retain their current meanings.

The saved output must identify a specific backend and device. Do not save an
ambiguous `local` alias that changes meaning when somebody opens HA on another
computer. MA outputs keep their current `player_id`; any future configuration
schema/migration must preserve those existing targets and avoid changing the
deployment default into an override.

One active plan remains the intended rule across backends. A playing transfer
must stop the old owned output before starting the new one, preserve the cursor
and budget, and report failures accurately. A paused transfer stays paused.
Cross-backend transfer is a new acceptance gate; existing MA-to-MA evidence does
not establish it. No output loss should trigger an automatic fallback speaker.

System-owned interface labels continue to follow HA language; plan, track and
device names remain user/provider content. Native installation should expose a
named ready device rather than add browser-receiver setup actions to daily HA
controls. Final local-device configuration UI remains to be designed.

## Validation plan

The existing [browser experiment](../../validation/browser-receiver-poc.md)
validated identity matching, browser audio activation and managed close/reconnect
behavior only. It is not evidence that this direct-local backend works.

1. Select and pin a native playback library/process for one Mac target. Prove
   local-file playback, position, pause, silent paused-seek and trustworthy EOF.
2. Introduce the backend boundary with meaningful tests for learning/accounting,
   preserving current MA behavior and saved state.
3. Run short A/B/C clips through repeat/round, pause/resume, EOF, loss and restart
   cases. Verify actual sound onsite as well as software telemetry.
4. Repeat on Windows, including the intended interactive user session, audio
   device access, locking, sleep/wake and startup behavior.
5. Validate NAS file/cache access, named output selection and cross-backend
   transfer before integrating family-facing controls or declaring support.
6. Validate any NAS-engine/remote-agent topology separately, including command
   authentication, stale events, disconnection and durable recovery.

macOS and Windows are the primary targets. CPU/OS minimums, playback library,
packaging/startup mechanism, audio-output policy, media resolver and backend
schema are open decisions. License review applies to the actual chosen playback
and codec packages before bundling them. There is no native-backend test result
or deployment associated with this design decision yet.
