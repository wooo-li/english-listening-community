# Legacy 1.0 architecture and behavior

This page describes the HA-compatible 1.0 control path. For the current standalone service, see [2.1 system architecture](v2-architecture.md).

```mermaid
flowchart LR
    User[Family browser] --> HA[Home Assistant dashboard]
    HA -->|authenticated mqtt.publish| MQTT[MQTT broker]
    MQTT --> Service[Listening engine]
    Service -->|state and acknowledgements| MQTT
    MQTT --> HA
    User --> Library[Library HTTP page]
    Library -->|HA OAuth and JSON API| Service
    Service --> DB[(Private SQLite)]
    Service --> MA[Music Assistant]
    Service --> Audio[(Audio root)]
    Audio --> MA
    MA --> Player[Plan-selected MA players]
```

## Responsibilities and trust

Music Assistant owns the catalog, player integration, queue and stream. The engine
owns schedules, session budgets, repetition/round cursors and recovery. HA presents
authenticated family controls; its automations do not duplicate the scheduler.
The Library imports content and assigns a playlist to a plan draft.

One service instance has three shared plans, each with a saved output, and at most
one active listening plan. Selecting different outputs does not provide concurrent
multiroom sessions. Household users share the plans and progress rather than
receiving isolated personal data.
There is no per-tenant authorization model. An allowed HA identity or broker control
credential is a meaningful capability. See [security](../SECURITY.md).

## UI language and presentation

The HA cards read the current user's `hass.language`. English and Simplified Chinese
are supported; unrecognized languages use English. There is no application language
control, plan language field or server-wide locale. A translated string is never
used as an action ID, state enum, configuration value or resource identifier.
Plan/playlist/track/device names remain user or provider content. HA's configured
navigation titles are separate from the card's translated interface.

Language changes update existing interface nodes. They do not reinitialize the
card or Library, issue a save/action, discard a draft, reset a seek preview or
replace selected files and in-flight upload/import work. Playback/accounting and
revision-checked acknowledgements continue using the same underlying state.

The Library has a separate HTTP origin and cannot read HA's browser storage.
HA supplies an initial language hint when opening it, then a window-message bridge
keeps an open page in sync. The Library checks both the sender's exact configured
HA origin and its opener; HA sends to the exact configured Library origin. Only
the supported locale values are accepted, and no token or plan state is sent on
this bridge. Direct Library access without a valid HA language hint uses English.
Language handoff through login does not create an independent language preference.

Service-owned messages retain their English compatibility fields and gain
presentation descriptors with stable codes, parameters and an English fallback.
The shared service state does not select one user's display language for everyone.
Known messages can be displayed in Chinese by each client; unknown external or
technical errors retain their original text. See the
[UI language contract](design/ui-language.md) for the client and contributor rules.

## State and concurrency

`listening/engine.py` serializes engine operations through an `asyncio.Lock`.
`store.py` is a SQLite key/value store using JSON, WAL and synchronous durable
writes. Each plan is saved atomically as one value. Active-queue recovery is a
separate key/transaction; do not describe these as one crash-atomic multi-key
transaction. Use one running writer per database.

A plan holds saved configuration, draft, revision, learning progress, daily ledger,
optional session, last operation and request results. The learning cursor contains
track/repeat/round indices, position, a playlist snapshot and completion status.
Internal indices are zero-based; the UI presents one-based values.

Each saved configuration includes the stable MA `player_id`. The deployment
default initializes plans and migrates single-output state; it is not a global
override of an explicit saved plan output. A session owns its current player ID
through pause/resume and restart recovery. Saving a changed output explicitly
retargets that session; it does not replace the other snapshotted learning or
budget settings. Active and recovery queue ownership includes the player identity
as well as queue-item IDs.
Player availability and volume are cached per device, so one plan cannot inherit
another output's state merely because the UI switches plans.

A save submits a full plan configuration with `expected_revision`. Stale clients
receive a conflict rather than overwrite the newer saved plan. Local UI edits can
be cancelled. Dangerous playlist replacement or explicit learning reset requires
the UI's reviewed confirmation path; generic API callers must deliberately supply
the corresponding reset flags.

Request IDs, command deduplication and state acknowledgements connect UI actions
to their outcomes. A repeated transport request must not allocate another budget
or apply a destructive save twice. These mechanisms do not turn separate service
APIs into one distributed transaction.

## Sessions and learning

Each day has an independently configured start time, duration and enabled flag.
A scheduled start has a discovery/catch-up window, but an already-started session
uses actual listening time rather than a fixed wall-clock end. Pause freezes the
remaining budget. Daily clock times use the configured IANA timezone: nonexistent
spring-transition times are skipped, and repeated autumn times trigger only on
their first occurrence. Resume uses the same day's paused session, its learning
configuration snapshot and remaining budget, even if the plan has since been
edited. A saved output change updates that session's device immediately.

Listen now starts a new manual session when no paused session can be resumed.
By default it has an independent budget using that weekday's duration. Shared
manual mode instead consumes the day's scheduled target. Both modes advance the
same learning cursor. Midnight expires the old session's unused time; learning
position and completed occurrences remain.

Tracks follow playlist order. Repetitions happen before the next track; completing
the final track's final repetition advances a round. Playlist contents remain fixed
within a round and refresh at the next round. Total round completion requires an
explicit learning reset before another run.

Skip track verifies the current occurrence token and checkpoints actual playback
before moving past the remaining repeats in the current round. The same session
keeps its date, time budget and listening history. A paused session stays paused.
A playing session resumes from a fresh queue after the previous output stops.

The control page loads track names and durations on demand from
`GET /api/plans/{plan_id}/tracks`. The `select_track` command checks an opaque
token for the plan, day, playback state, occurrence and ordered playlist under
the playback lock. A selection uses the current round's saved order, or pins
the validated order before first play. It resets the track position and repeat
index, then uses the same stop and resume safeguards as Skip track. Content
estimates follow the new cursor. Only observed listening changes the budget.

Skip today pauses and preserves progress. Undo skip only clears today's marker and
does not itself start sound. Explicit Pause or Skip today suppresses immediate scheduler
restart. Manual start may pause the active listening plan and replace the target
player's queue, while scheduled start refuses to interrupt unrelated music.
Pending own-plan schedules
can run after the current session naturally finishes within the same date.

An output change is an exception to next-session configuration snapshots. On
Save, a playing session transfers its current occurrence and position to the
selected device and continues; a paused session is retargeted without starting
audio. Ready, ended and skipped plans do not auto-start. The learning cursor,
session identity and remaining budget are retained, while ordinary learning,
timing and resume-setting edits still apply to the next new session. Saving a
playlist replacement or an explicit reset follows the existing confirmed reset
path instead of promising to retain the old learning cursor.

The destination must be online and enabled. The old output must stop before a
playing transfer starts the destination; a short stream-start gap is possible.
Refresh or a draft selection alone never transfers audio. There is no automatic
fallback when an output is unavailable, and the engine does not copy the old
device's volume. Transfer errors are reported; network/device failures are not
described as an atomic transaction or a guaranteed rollback to audible playback.

Destination catalog checks reject offline/disabled targets. A playing transfer's
queue preflight rejects unrelated busy playback before stopping the old output.
Preflight failure or an unconfirmed
old-output stop leaves the original saved target in place and does not start the
destination. Once the old output is confirmed stopped, the engine persists the new
saved/session target and checkpoint before loading/starting it. A subsequent
destination failure returns an explicit error even though that new output is
already saved. The retained session stays paused on the new target; an uncertain
start/stop instead retains durable recovery ownership and blocks other starts
until stop is confirmed. There is no automatic rollback or resume on the old
speaker. A client must not infer a successful transfer merely because the saved
configuration now matches its submission when the request received a negative
acknowledgement.

## Queue ownership, seeking and accounting

The engine expands an ordered batch of occurrences, disables MA repeat/shuffle/
autoplay/crossfade, loads it and verifies actual item identities/order. It retains
MA queue-item IDs to distinguish its own stream from an externally replaced queue.
Unexpected ownership or implausible transitions cause a conservative pause rather
than an inferred completed repetition.

Listening time is bounded by observed media distance, elapsed observation credit
and remaining budget. Forward seeks do not bill skipped content; replayed audio
can count normally. A same-item position correction cannot move the accounting
anchor backward, even while Playing, and then bill the same audio again. Explicit
seeks and availability recovery reset the anchor through their own guarded paths.
The saved occurrence cursor also retains that confirmed position when terminal
Playing telemetry resets before IDLE/ended, preserving the completion check. A new
queue item starts with its own position, including another play of the same URI.

Paused seek stores a bookmark without calling MA's seek, which starts playback in
the current integration. Playing seek verifies ownership before/after the request,
resets accounting anchors and waits for a fresh matching position. A track token
binds the seek to the current occurrence; a stale token is rejected.

An EOF bookmark is normalized to a playable whole second:
`min(max(0, int(saved_position)), max(0, floor(duration - 1)))`. The durable cursor,
MA start and accounting anchors use that same value. A 10/10-second bookmark starts
at 9 seconds without advancing the occurrence. Fractional duration can cause less
than two seconds of tail replay; subsecond content restarts at zero. Restart-track
mode and one-shot explicit seek overrides retain their own semantics.

## HTTP, MQTT and content

`/health` is an unauthenticated process HTTP check with the package version.
The Library and plan/catalog APIs require HA authentication. Browser login uses
OAuth/PKCE; private server-side sessions can refresh HA access. Writes validate
origin/request headers. Tokens and private local paths are not intended as public
API payloads. MQTT is independently protected by the broker and HA permissions.

Core APIs include `GET /api/plans`, plan save/draft/action operations, live-player
volume, `GET /api/players`, plan-aware `GET /api/player`, `GET /api/playlists`,
`GET /api/playlist-tracks`, `POST /api/uploads`, import
status/discard and import commit. Read the actual route definitions in
`listening/app.py` and `listening/imports.py` when writing clients; MA adapter commands
are tied to its integration version. Normal users should use the HA/Library UI.

`GET /api/players` returns a `players` array with stable `player_id`, display `name`,
`protocol` and availability for MA outputs to authenticated HTTP clients. The HA
card uses its existing authenticated MQTT transport instead of a cross-origin
HTTP fetch: a `refresh_players` action with a request ID updates the plan sensor's
`player_options`; `last_result`/`recent_results` acknowledges the request. The card
requests the catalog when opened and on explicit Refresh, separately from ongoing
plan/status updates. Refresh updates only the catalog and retains local edits
and missing/offline selected devices.
Read-only **Plan settings → Output device** and its editing dropdown occupy the
same location; the read-only value describes the saved configuration. Saving an
output change retargets the current session as described above; save status and
errors must distinguish a confirmed change from a failed or unconfirmed transfer.

`GET /api/player?plan_id=plan_1` reads the actual target for that plan: its current
playing or resumable session's player, otherwise its saved output. Plan-scoped
volume and seek commands use the same target. Device status polling does not
refresh the device dropdown or change the chosen ID. Catalog or status failures
must not choose the first available device as a replacement.
New UI volume requests include `expected_player_id`; the engine checks it against
the actual target while holding its operation lock, rejecting a delayed request
if the session/output changed rather than applying it to a different speaker.

Imports validate upload limits, member paths, duplicates, audio metadata and optional
decoding checks before committing a named playlist. ZIP traversal, symlinks and
unsupported content are rejected/skipped according to the importer. An import job
has a stable ID and resumable commit state to avoid duplicate playlists on retry.
Uploading or assigning a draft does not start playback or automatically save a plan.

## Recovery and limitations

Periodic checkpoints and transition saves limit lost progress after interruption;
they cannot promise exact recovery after abrupt power loss. Recovery pauses only
an owned stream and retains its checkpoint rather than silently replaying on boot.
MA's final-queue debounce can add a gap at batch/round boundaries. Polling and
network calls are not hard-real-time scheduling.

Configuration/identity rules are described in [configuration](configuration.md),
deployment safety in [QNAP operations](deployment-qnap.md), and reproducible checks
in [development](development.md). Keep actual local endpoints, media identifiers,
credentials and operational evidence in private installation files.
