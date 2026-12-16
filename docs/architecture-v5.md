# CuckooCue 5.0 architecture

The 5.0 development branch starts at [v3.0.10](https://github.com/wooo-li/english-listening-community/tree/v3.0.10).
Phase 1 on 3.x captured the v3.0.9 playback contracts and added scheduler
supervision, atomic playback checkpoints and recovery diagnostics. Keep those
guarantees during the refactor. Stable maintenance continues on `main`.
Each Phase 2, 3 and 4 change targets `develop/5.0` separately.

## Target responsibilities

A household has one authority for plans, scheduling and progress, whether
the server runs on a desktop or a NAS. A speaker or browser can disconnect
without moving that authority. Installing another receiver must never create
another scheduler.

```mermaid
flowchart TB
    UI["Browser or compatibility client"] --> API["HTTP or MQTT"]
    API --> App["Application · commands and scheduler"]
    App --> Core["Listening Core · cuckoocue/listening/"]
    App --> Audio["Audio interface"]
    App --> Store["Checkpoint interface"]
    App --> Log["Diagnostic events"]
    MA["Music Assistant adapter"] -. implements .-> Audio
    SQL["SQLite adapter"] -. implements .-> Store
    JSON["JSONL writer"] -. implements .-> Log
```

Solid arrows show calls. Dotted arrows show implementations of the
interfaces the application needs. These boundaries can live in one Python
process. They do not require separate network services.

- **Listening Core** evaluates explicit inputs such as the plan, local time
  and playback observations. Its rules return decisions or updated values.
  They have no dependency on a web framework, host OS, database or player.
- **Application** owns the clock, command ordering, scheduler, cancellation,
  recovery and persistence boundaries. It coordinates effects and records
  their outcomes. A request to play and confirmation from the player remain
  separate events.
- **Adapters** translate between the application and Music Assistant, SQLite
  and the log writer. Introduce each interface alongside its first caller.
  Keep Music Assistant as the playback backend throughout Phase 2.
- **Delivery and deployment** handle HTTP, MQTT, authentication, the UI,
  installers and the updater. The installer chooses how to run the server.
  It does not decide when a listening session should start.

## Phase 2 roadmap

| Step | Responsibility to extract | Evidence required before moving on |
| --- | --- | --- |
| 2.1 Schedule | Local starts, next start, catch-up windows and consumption | Same decisions, estimates and diagnostic reasons at time boundaries |
| 2.2 Plans | Defaults, normalization and validation | Existing plans load unchanged, invalid edits preserve the same errors |
| 2.3 Lifecycle | Creation, edits, schedule toggle, cancellation, completion and cloning | Revision checks still apply, cloning leaves the source untouched and resets progress |
| 2.4 Session | Scheduled and manual budgets, pause, resume and day rollover | Shared and separate budgets match, cues and downtime do not consume listening time |
| 2.5 Progress | Track position, repetitions, rounds and completion | Repeat and seek behavior match, progress survives restart and playlist changes |
| 2.6 Playback | Playback commands and observations behind an audio interface | Preserve output ownership, confirmed stops, offline handling and cue order |
| 2.7 Persistence and recovery | Checkpoint interface and recovery coordination | A failed write cannot split history, cursor, queue ownership and automatic hold |

## Current boundary after 4.6

### Schedule

[Schedule](../cuckoocue/listening/schedule.py) is the first independent part of
Listening Core. It accepts a timezone-aware local clock and existing plan
values. The
[completion estimate](../listening/estimate.py) uses schedule rules directly.
Keep `DAYS`, `calendar_start` and `next_start` importable from
`listening.engine`. In particular the [upgrade check](../tools/pre_upgrade.py)
runs inside the previously installed container.

For a Monday-only plan starting at 18:00 for 30 minutes:

| Question | Answer |
| --- | --- |
| At exactly 18:00, what is the next future start? | Next Monday at 18:00. Today's start is already due. |
| Can a new session start at 18:29:59? | Yes, if the plan and output are eligible and today's start has not been consumed. |
| Can it first qualify at 18:30? | No. The end of the window is exclusive. |
| What if another session was active at 18:00? | An already pending session can still run after the window closes. The engine retains its original settings. |
| What if the user pauses after the window closed? | The engine can still consume today's start and clear pending work. Tomorrow's schedule is unchanged. |

The engine uses the same candidate calculation for logging and execution.
It can log a disabled weekday as skipped. Only eligible plans may start.
A missing local time during a forward clock change is skipped. A repeated
time uses the first occurrence and window duration follows elapsed seconds.
A new local date uses its own rule, including when yesterday's window would
extend past midnight.

### Plans

[Plan settings](../listening/plans.py) provides defaults, normalizes stored
settings and validates edits. [Media URI parsing](../listening/media_uri.py)
is shared with the Music Assistant adapter. These rules need only the Python
standard library. Existing imports of `default_plan` and `validate_config`
from `listening.engine` and `split_uri` from `listening.ma` still work.

| Input | Behavior |
| --- | --- |
| New plan | Each day has independent settings. Weekdays start at 18:00 for 30 minutes and weekends at 09:00 for 45 minutes. Scheduling starts disabled. |
| Stored draft | Keep incomplete edits. An existing draft with no output inherits the saved plan's output. A missing draft starts with instance defaults. |
| Older client saving a plan | Preserve the saved output, cover and voice settings when omitted. Explicit invalid values still produce the same validation errors. |
| Paused session | Keep its own settings, remove obsolete volume and supply missing output and manual timing defaults. |

[Engine](../listening/engine.py) applies the rules under its lock and
coordinates player availability, I/O and logging.
The control page uses the same plan rules for defaults and estimates.

### Plan lifecycle

[Lifecycle rules](../listening/lifecycle.py) validate creation retries, archived
sources, draft edits, revisions and playlist resets. A transition returns
changes for the engine to apply under its lock. An output-only edit preserves
unrelated draft changes. Disabling a schedule clears its pending start and
keeps any listening session. Copies can retain an offline archived output.
The engine supplies fresh progress, the archive time and the catalog, and
coordinates device transfers before committing settings.

### Session time

[Session rules](../cuckoocue/listening/sessions.py) receive the local clock, monotonic
time and observed playback position. A separate manual session leaves the
daily target untouched. Shared and scheduled sessions use the same daily
budget. A resume keeps its original allocation. Accounting caps movement by
elapsed credit, the remaining budget and any receiver rendering limit.
The engine commits changes to both history and progress together, and still
owns the decision to stop a player at midnight.

### Learning progress

[Progress rules](../cuckoocue/listening/progress.py) prepare bounded batches from the
current round's snapshot, identify occurrences for seeking, retain confirmed
positions and advance repeats and rounds. The engine supplies cursor IDs,
confirms actual playback and logs any adjustment at the end of a track.
Changing the position alone never completes a round.

### Playback

[Playback](../listening/playback.py) separates preparation, start and queue
observations. The [Music Assistant adapter](../listening/ma_playback.py)
sets queue options, verifies media order and returns occurrence IDs. The
engine checks ownership and confirms stops before end cues. Managed receiver
permits still belong to the receiver integration. The original MA client
remains available to provider integration code. MQTT uses the engine's
player catalog.

### Persistence and recovery

[CheckpointStore and CheckpointWriter](../listening/checkpoints.py) define
the durability contract and block subsequent writes after a failure. The
[SQLite implementation](../listening/store.py) still commits the plan,
history, queue ownership and automatic hold in a single transaction. Saving a
different plan cannot overwrite another queue's last durable position.

[Recovery](../listening/recovery.py) checks ownership before requesting a
pause. An unconfirmed output transfer stays pending. The engine waits for
offline players, updates the plan and commits before reporting success.
No time is charged for downtime. A managed receiver keeps its own rendering
position even if the server reports a later point.

### Phase 2 scope

The core rules can run without SQLite, network access or a speaker. The engine
remains the coordinating application and owns the clock, lock, scheduler and
event ordering. Production still uses Music Assistant and SQLite. No installer
or database migration is needed for these internal changes.

### Phase 3 concurrency baseline

[Contention tests](../tests/test_contention.py) hold a catalog response with
an event and advance a simulated clock. The initial baseline records waiting
behind an unrelated delete and preflight gaps for due and pending starts.
The same interleavings now require timely independent playback and safe deferral.

### Phase 3.2 Upgrade eligibility

Preflight reads ownership, automatic hold and plan rows in one SQLite read
transaction. The live policy uses the scheduler's calendar and daily budget,
including deferred sessions past their original window. An older installed
image without the module uses a conservative stdin fallback. A read snapshot
alone cannot coordinate replacement with commands that arrive later.

### Phase 3.3 Read interfaces

The engine projects referenced plan names and detached estimate inputs with
their clock sample. Pending settings count as references while queued. HTTP
and MQTT use the playback device catalog. The read-only MediaCatalog provides
items, playlist rows and duration reads for library, artwork and imports.
Provider mutations, sync receipts and protected image downloads remain local
to their respective adapters.

### Phase 3.4 Playlist reservations

One library writer reserves the library and provider keys briefly under the
plan lock. Reads, provider writes and verification run outside that lock. The
engine rejects conflicting plan mutations, keeps the current playback snapshot
and defers a due start until the reservation is released. Cancellation releases
keys synchronously. A delete receipt survives an ambiguous provider response.
A retry checks the provider identity and fails closed if removal cannot be
confirmed. It never repeats a destructive call on an uncertain outcome.

### Phase 3.5 Server and updater handoff

A pull refreshes the worker heartbeat every 12 seconds and leaves commands
available. For a negotiated switch, the worker supplies a fresh attempt ID.
The server closes HTTP and MQTT write admission and drains active handlers.
Under the engine lock the scheduler checks recovery, playback, due and
imminent sessions before acknowledging that exact attempt through SQLite.
The worker takes its backup after admission closes, rechecks the installation,
preflight and live acknowledgement, then uses the existing rollback journal.
A timeout, wrong ID or expired lease prevents replacement. Before a durable commit, 45 seconds
without the worker revokes the attempt and reopens the gate. After commit,
see Phase 4.2 below. Older installations retain their original
preflight protocol until both sides support the acknowledgement. Only the
worker controls Docker. See [cutover tests](../tests/test_cutover.py).

### Phase 3.6 Playback decisions and views

[Playback decisions](../listening/decisions.py) classify pause reasons,
cue eligibility, queue ownership, seek observations and completion evidence
without I/O. [Plan views](../listening/presentation.py) project labels,
available actions, seek controls and player snapshots without changing engine
state. The application wires the concrete adapter into Playback. A legacy
constructor bridge remains for raw-client callers and the exception name
used by existing diagnostic consumers is preserved. The engine executes
commands, verifies ownership and orders durable updates. The adapter still
waits for both the player and its queue to go quiet before an end cue.

### Phase 4.1 Plan validation and scheduling

The [contention suite](../tests/test_contention.py) pauses catalog validation
while another plan requests a pause or reaches its one-minute window. The
baseline reproduces waiting behind a save and a missed start behind creation.
The same ordering now requires both operations to complete before the reads return.

### Phase 4.1b — Creating a plan

Creation reads tracks and devices outside the playback lock. Recheck creation identity and source revision before insertion. Library writes invalidate overlapping validation tickets, even if the write finishes first. Cancellation removes the ticket. `plan.catalog_validation` measures remote read time without logging titles or URLs.

### Phase 4.1c — Saving a plan

Save verifies the revision and session identity again, even for clients without an explicit revision. Only read-only catalog checks overlap playback. Queue checks, stop confirmation, output transfer, resets and persistence stay serialized.

### Phase 4.2 — Commit and recovery

A capable worker durably records preparation, then requests a commit for a specific job, version and attempt. SQLite serializes this decision with lease renewal and the scheduler acknowledgement. A lapsed preparation is revoked. After commit, admission and scheduling stay closed across heartbeat loss and restart. The worker records authorization, stops and checks the old container, changes the pin, then checks health, version and the carried job before recording acceptance. An interrupted preparation is cancelled without replacing a running service. Later interruptions restore the previous pin unless acceptance was durable. Restart the same worker with its private journal to reconcile a crash. Failed recovery requires owner intervention.

The extra capability is negotiated independently of storage compatibility 1. An older peer keeps its previous preflight or lease-only behavior and does not gain the durable fence. Do not downgrade the worker mid-transaction.

### Phase 4.3 — Media mutations

Library and import services retain their own receipts and use the named MediaWriter operations. The adapter owns provider command names. A refused local unlink clears its intent for a fresh validated retry. After a possible side effect, retries only verify the file and paged provider identities. A recreated source, incomplete listing or uncertain outcome cannot authorize another delete. Old receipts remain readable.

### Phase 4.4 — Bootstrap

Startup reads the history boundary, active queue, automatic hold and plan snapshots. It normalizes legacy data in checkpoint order, associates a recovered session only with its owner and prepares archive decisions. The engine retains the serialized checkpoint writer, day transition and restoration events. Fault injection exercises a write failure between plans followed by two reloads, without contacting any output.

### Phase 4.5 — Client commands

HTTP and the compatibility bridge share save, seek, expected revision and volume validation. MQTT retains its own full-save requirement, topic permissions, retained-message handling and deduplication. The standalone card accepts a plan snapshot and sends a typed action directly to the HTTP queue, without an imitation entity or serialized publish. The compatibility card still adapts entity updates and publishes QoS 1, non-retained commands. Both adapters use the same request tracking and result reconciliation.

### Phase 4.6 — Distribution and deployment boundary

The scheduler, session budget, cursor and upgrade eligibility rules live in `cuckoocue/listening/`. The original imports forward to these implementations. [Deployment](../cuckoocue/platform.py) supplies paths and announcement routing. Existing launchers default to container settings. A native launcher can supply its own profile to Config.load without changing saved household JSON. No new launcher or installation mode ships here.

Both Dockerfiles, the source archive and wheel include both packages. CI checks their contents, then [installs a wheel](../tools/check_installed.py) into an isolated environment and runs both CLI entry points, the preflight script and asset checks outside the checkout. Keep the compatibility modules and build inputs together on rollback. Desktop installer kits still use the server image and only bundle the helper modules needed on the host.

## Verification and rollback

Run the independent rules with Python and system timezone data.

```sh
python3 -B -S -m unittest discover -s tests -p 'test_schedule.py'
python3 -B -S -m unittest discover -s tests -p 'test_plans.py'
python3 -B -S -m unittest discover -s tests -p 'test_lifecycle.py'
python3 -B -S -m unittest discover -s tests -p 'test_sessions.py'
python3 -B -S -m unittest discover -s tests -p 'test_progress.py'
python3 -B -S -m unittest discover -s tests -p 'test_checkpoints.py'
```

Run the [project test suite](development.md) with dependencies installed.
Keep the [behavior baseline](../tests/test_phase1_baseline.py),
[scheduler health tests](../tests/test_scheduler_health.py) and
[transaction tests](../tests/test_playback_transactions.py) passing.
Compare the previous and new implementations using fixed clocks and simulated
player observations. Exercise the upgrade guard and distribution builds when
a shared import changes. Preserve the HTTP and MQTT contracts, database format,
[diagnostic events](observability.md) and installer entry points.

Keep each extraction independently reversible. If results differ, capture the
case in a test and resolve it before merging. Propose intentional behavior
changes separately. Bring relevant 3.x fixes and their regression tests into
5.0 before extracting the affected rules.

## Phase 6 · Native previews and migration

The [installation record](../cuckoocue/installation.py) binds a private settings directory to one database. Server ownership is held across scheduler restarts. The [common host](../tools/native_host.py) owns setup and control-page handoff. macOS uses a login agent. Linux and Windows use system services with their own account. Speakers remain independent of the Server session. An external MA is required for these previews.

Native packages use the [signed preview channel](../validation/native-feed.md). Compose continues to use its image worker. Both require a healthy scheduler for cutover. A preview build is never a stable download. See the [offline handoff and recovery procedure](../validation/native-handoff.md) before any rehearsal. It keeps operating-system launch management separate from the data copy and does not enroll an existing household automatically.

## Release channels

Select the highest complete, published release for the installed major from
the most recent 100 GitHub releases. An absent line cannot fall back to
another major. Keep a maintenance release in that window. Pages selects 3.x
until an explicit promotion. Its 5.x catalog is exercised offline.
The standalone Compose worker repeats selection using the running container
version, then verifies the archive digest and immutable image reference.

Reserve `CuckooCue-Server-Compose-5.x.y.zip` for 5.x. Never attach the legacy
`CuckooCue-Compose-5.x.y.zip` name. Published 3.0.10 clients can queue a
cross-major request from GitHub Latest. Keep that global pointer on 3.x
until the maintenance and migration paths are verified. Branch changes
cannot update existing installations.

## Phase 8 installation boundary

A production native installation is a new household or a reopen of the
same installation. Never infer a transfer from a free port. The local
probe only covers the standard port. A user can open another household by
its private address or install a speaker without creating a scheduler.
Creating another household requires explicit confirmation even when the
probe sees nothing. A short-lived pairing callback can only follow that
choice. Automatic transfer is outside the first stable release.

| Deployment | Authority over startup | Reopen | Upgrade scope |
|---|---|---|---|
| Mac | Per-user launchd supervisor after login | Finder, matching instance | Signed native build |
| Windows | Service account at boot | Start menu, matching instance | Signed native build |
| Linux desktop | systemd at boot | Desktop entry, matching instance | Signed native build |
| NAS and Compose | Container runtime | Existing control URL | Same-major locked images |
| Speaker only | Login session | Original household control page | No Server or scheduler |

A local ownership lock cannot exclude an old container using another
volume. Keep [transfer rehearsal](../validation/native-handoff.md) in
isolated previews. Do not enable migration until the old startup jobs,
updater and container have been retired and reboot tests show one
scheduler. Stop if source identity, data or progress changed.
