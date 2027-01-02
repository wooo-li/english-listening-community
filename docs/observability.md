# Logs and diagnostic exports

The standalone service records structured JSON events to stdout and to the private
`data_dir/logs/listening.jsonl` file. This is a business history for support,
separate from the mutable SQLite progress/recovery state. Music Assistant retains
its own independent device and streaming logs.

## Retention and privacy

Defaults are `log_level: "INFO"`, `log_max_bytes: 10485760` and `log_files: 7`.
Seven **includes the current file**: `listening.jsonl` and `.1` through `.6`.
Each file has a byte limit of 10 MiB (commonly described as 10 MB); older files
rotate out by size, not after a guaranteed number of days. The directory uses
0700 and files use 0600 permissions. A root-running container assigns the log
directory and files to the mounted data-directory owner, including newly rotated
files and files reopened after restart. Non-root runs retain their service user
ownership. This lets that NAS account read logs without group/world access. If
the data directory itself belongs to root, logs remain root-owned; installers
should create the data mount with its intended host owner. Keep the data volume across upgrades to
retain the event history. File links are rejected by the writer.

The supplied Compose files also rotate container stdout at `10m` with seven
files. Container stdout and the durable application files are separate copies,
with separate limits; recreating a container need not retain its Docker logs,
but does retain application logs when the data volume is preserved. This does
not change the logging configuration of an existing shared MA or HA instance.

Passwords, password reset codes, cookies, authorization headers, known server tokens,
URLs and absolute filesystem paths are masked. Device/media identities are
hashed for correlation; ordinary events do not include account names, playlist
names, track titles or audio contents. Exception records preserve sanitized
class/message chains and source basenames/line numbers, without local variables.
Records, nesting, exception depth and diagnostic caches are bounded. Structured
business events omit the constant `logger: "listening.events"` and unused optional
correlation fields; ordinary library/warning records retain their logger name.
Meaningful unknown/null values, zero and false are preserved.

Logs still disclose operation times, internal plan/session IDs, progress and
pseudonymous identities. Treat diagnostic downloads as private support material.
Provider/exception text can still contain contextual resource descriptions that
generic redaction cannot recognize. Redaction reduces exposure; it is not a claim
that support reports are anonymous.

## What gets recorded

- Lifecycle: application startup/version/effective log settings and shutdown;
  unexpected background-task failures.
- Controls: one final business outcome for each Save, playback, Pause, Resume,
  Skip/Undo, seek, volume and output change. A browser request ID is propagated
  to HTTP handling and MA calls. MQTT controls use the same context. Routine
  request-start and successful transport details, including their elapsed times,
  remain available at DEBUG. Explicit failed HTTP actions retain a transport
  result as well as the engine outcome, when the engine was reached.
- Sessions: durable session ID, manual/scheduled kind, shared/separate budget,
  observed playback, pause/end/recovery and stop reason. Session kind and budget
  mode appear on confirmation/recovery records instead of every operation.
  Start requests are DEBUG. Virtual audio logs one INFO summary at MA start
  acknowledgement. Other start acknowledgements are DEBUG. Saving a plan records
  changed field names rather than raw values.
- Learning: confirmed track occurrences and transitions, with zero-based
  `track_index`, `repeat_index` and `round_index`. The interface displays these
  as one-based counts. Resumes retain their session and occurrence identity;
  gaps between observations are recorded as gaps, not as confirmed listening.
- Scheduling: due/eligible/skipped/deferred decisions and reasons, including
  a disabled plan/day, Skip today, completed learning, recovery and busy sessions.
  Decisions are emitted on transitions rather than every scheduler tick.
- MA: failed calls retain command name, MA message ID, outcome, HTTP/error
  category when applicable, and duration. All request-start and successful
  result records, including mutations, are DEBUG. Ordinary application outcomes
  and observed session/track transitions provide the default INFO history.
- Account/content: login/setup/logout outcomes, rate limiting, import preview,
  commit/failure/discard and cleanup counts, without credentials or content names.

`command_result` describes the application outcome. A fresh successful Play or
Resume reports `outcome: "awaiting_confirmation"`, `application_state: "Starting"`
and `playback_confirmed: false` until the owned queue has actually been observed
Playing. `outcome: "accepted"` for a pause/skip/reset means the application applied
the action; it does not by itself confirm physical output. The interactive API
and UI keep their existing behavior; these diagnostic fields distinguish intent
from observation without changing playback or budget rules.

`session_playing_confirmed` and `track_started` require an observed owned queue
in Playing state. Even that cannot prove a human heard physical sound.
`ma.result` means the MA API returned. `session_paused` includes `confirmation`,
`output_state` and `stop_confirmed`: an offline local pause can release ownership
with `output_state: "unknown"` and `stop_confirmed: false`. Acknowledgement of a
pause API call also does not equal an observed quiet queue.

Each explicit command retains its final outcome, including consecutive failures
from different requests. Failed MA calls belonging to those requests are retained
too. Only repeated background infrastructure failures and unauthenticated noise
are coalesced; the next emitted record includes `suppressed_count` when applicable.
No raw HTTP access log or per-second progress stream is enabled at INFO. DEBUG
is available through private deployment config for a scoped investigation; restore
INFO afterwards because polling increases log volume considerably. Changing log
settings requires a service restart. Historical retained records keep the schema
and verbosity with which they were originally written.

## Check why standard playback was used

A healthy standalone 5.2 Server reports `audio_engine: true` in `/health`.
For a startup failure, check the container log for missing FFmpeg or FFprobe
or a failed audio check. To test the image offline without mounting household
data, run `docker run --rm --network none IMAGE python -m listening --check-audio`
with the installed 5.2 Server image in place of `IMAGE`. A nonzero result
blocks startup. Keep the data volumes and restore a working image.

On `session_playing_confirmed`, the optional `audio_fallback` field records
`source_not_ready` or `virtual_load_failed`. A separate
DEBUG event named `audio_fallback` records the decision before confirmation.
After a stream starts, look for `audio_stream_failed` instead. A read failure
or stall pauses playback to avoid replaying audio without confirmation.

## Investigate a playback clock jump

Match `playback.position` to the session and queue item, then compare the
following readings with `track_started`, `track_resumed` and `seek_confirmed`.

- `reported_seconds` and `reported_at` come from the queue. `projected_seconds`
  includes applicable timestamp and receiver corrections. `prior_seconds`
  and `accepted_seconds` show the position before and after validation.
- `ahead` or `behind` marks an implausible jump. The forward limit uses
  monotonic elapsed time, declared speed, intervening track lengths and a
  three-second tolerance shared across polls. A rejected position cannot
  advance the current track's bookmark or charge the jump. A confirmed
  seek establishes a new baseline. Managed receivers retain their own clock.
- `stalled` indicates no movement with at least five seconds of elapsed credit
  during playback. `non_unit_speed` indicates a reported speed other than 1.
  Warnings appear on changes, and `recovered` marks a return to normal readings.
  These events cannot establish the pitch or speed heard at the speaker.
- `http.slow_poll` records successful background status requests lasting at least
  three seconds, at most once per route every 30 seconds. Inspect `route` and
  `elapsed_ms`. This measures server time only. The control page refreshes
  plan progress independently of the speaker status request.

### Compare the queue and player clocks during standard playback

At the default INFO level, the server keeps the most recent 15 seconds of
owned queue observations in memory. It samples existing polls about once per
second. During playback, a separate read-only player lookup runs at most once
every three seconds per track. Only one lookup can be in flight. Its 1.5-second
timeout never holds up queue polling. Missing fields remain null or absent.
At WARNING or higher the extra lookups and trace records are disabled.

- Look for `session_paused.trace_before` just before a pause. Resume, seek,
  seek confirmation, reconnection and new position anomalies emit
  `playback.trace` with a trigger and any unlogged `before` samples.
  Subsequent owned observations appear as `playback.trace_sample` for up to
  30 seconds. Overlapping triggers extend this window without duplicating
  samples. There are no synthetic readings while paused or offline.
- If you hear a change and the clocks look normal, use **Export diagnostics**
  immediately. This also flushes recent buffered samples with trigger `export`
  without contacting the player or waiting for another 30 seconds.
- Match plan, session, pseudonymous player, round and queue index. Within one
  process, compare `monotonic` seconds. Subtract `player.age` to locate the
  player response. `latency` is the lookup duration. The player can be several
  seconds behind the queue. Use `reported_at` to identify repeated timestamps.
  In flow mode the player may count the whole stream while the queue counts
  just the track, so compare deltas rather than absolute positions.
- `rate` divides the change in playback position by `interval` in seconds.
  With `interval_source=reported_at`, the interval comes from two distinct
  Music Assistant timestamps, up to 30 seconds apart. A response marked
  `cached` or `out_of_order` has no rate and leaves the last valid reading
  in place. For example, a 12-second advance reported after four 3-second
  polls measures 1× when the source timestamps are 12 seconds apart.
- If both timestamps are missing, `interval_source=monotonic` uses the elapsed
  time between observations, up to 10 seconds. A change of clock source, an
  interval under 0.25 seconds or a gap beyond the limit starts a new baseline.
  Two successive valid player rates at or above 1.5 trigger `player_clock_fast`.
  A non-unit processing speed with an absent or normal queue speed triggers
  `processing_speed_changed`. A seek or track change starts a new comparison. `queue.speed` is the
  reported speed. `playback.position.effective_speed` includes the fallback
  used for position calculations if no speed was reported.
- Compare `audio.source`, `audio.pcm`, `audio.processing_speed` and
  `audio.output`. These are the source, internal format, processing speed
  and last known output format reported by Music Assistant. Only a matching
  output is included. The trace excludes audio, paths, URLs, titles, raw
  player IDs and filter arguments. It cannot prove the speaker's physical
  sample clock or pitch. A trace never changes playback or listening credit.

### Trace virtual audio from schedule to pause

Group the INFO records by `plan_id`, `session_id` and `start_attempt_id`.
Resuming or redirecting a stream starts a new comparison. Compare monotonic
seconds only within the same server process. The virtual stream reuses the
existing queue reads without extra player queries.

1. Start with `schedule_start_requested.delay_seconds`. In
   `session_start_acknowledged`, compare `start_monotonic` with `monotonic`.
   The `startup` object contains `prepare_started`, `prepare_ms` and up to 32
   MA commands with start times, durations and outcomes. Check `omitted` before
   treating the list as complete. Durations may overlap during preparation.
2. Compare `audio.first_request` (first valid GET, possibly just a header)
   with `audio.first_pcm` (first successful write of audio bytes). Both include
   `since_publish_ms` and the WAV byte offset. MA may prefetch. Even the later
   `session_playing_confirmed` records an observed queue state and cannot
   establish when sound reached the room.
3. Inspect `audio.clock` at roughly one sample per second for the first 30
   seconds, then once a minute, plus the first body, pause and end samples.
   Up to 15 seconds of unlogged readings are available in
   `session_paused.trace_before` or via an immediate diagnostics export.
   Compare `queue.seconds`, `queue.reported_at` and `queue.state` with
   `stream_seconds` and `phase`. A positive `reported_lead` means the MA
   position is ahead of the accepted stream position. `observed_at` and
   `queue.local_sample_time` use Unix seconds when available.
4. `credited_seconds` covers just the current accounting read. Compare
   cumulative `heard_seconds` across samples. From the first confirmed body
   sample until the outro, `gap_seconds` measures elapsed monotonic time minus
   growth in credited body time. Buffering or a stale report can widen this
   gap and a later position can close it. It does not measure lost audio.
5. For a control-page pause, compare `pause_requested_monotonic` with
   `session_paused.pause_timing` in order of handling (`begin`), final
   accounting read (`sample`), MA pause call (`sent`, `ack`) and suspension
   record (`logged`). Missing steps are omitted. `sample_age_ms` includes
   the time spent waiting for MA after the read. Match `request_id` to
   `playback_control_confirmed.control_request_id` for the later observation
   of quiet output. A missing confirmation leaves the output unverified.

## Investigate a late start or a lost checkpoint

Export diagnostics soon after the incident. Sort events by UTC `ts` across
rotated files. Use `plan_id` and `session_id` to follow playback. The standalone
service assigns a new `run_id` to each startup. An internal restart also records
the last `previous_run_id`.

1. **Timing.** Compare `scheduled_start` and `delay_seconds` in
   `schedule_start_requested` with `schedule_deferred` and `was_deferred`.
   The delay includes any intentional wait for another session. Confirm an
   actual playing queue with `session_playing_confirmed`.
2. **Where time went.** At five seconds or more, `scheduler.scan_gap` records
   two successive local schedule scan times, `scheduler.gap` measures the
   interval from cycle completion to the next start, and `scheduler.lock_wait`
   measures time waiting for the engine lock. `library_operation_at_start`
   identifies a playlist save or delete holding it when the wait began. A
   `scheduler.slow_phase` identifies recovery, day rollover, polling or
   scheduling. These intervals can overlap. A gap alone cannot establish a
   missed session. Look for `engine_poll_failed` if a scan was skipped.
3. **Restart.** After 120 seconds without a completed cycle the service can
   report `scheduler.stalled` while the event loop is responsive. A cycle
   exceeding 300 seconds triggers cancellation. Check `scheduler.failed`
   (`stage`, `timed_out`, `error_type`), `service.background_task_failed`,
   `service.restart_requested`, then the next `service.started` and
   `scheduler.ready`. Readiness confirms a completed cycle. The output may
   still need reconciliation if `recovery_pending` is true.
4. **Storage.** For `checkpoint_failed`, check the write stage, SQLite error
   name and `outcome`. Only `rolled_back` confirms an explicit rollback.
   `no_open_transaction` and `unknown` give no such guarantee.
   `checkpoint_writes_blocked` means the engine will refuse further
   checkpoints until reloaded. Compare `attempted_position_seconds` with
   `position_seconds` at `session_restored` or `recovery_pending`. Check
   `recovery_waiting`, `recovery_completed` or `receiver_output_recovered`
   for the subsequent output check.

A user pause can produce `session_paused` with `checkpoint: "pending"` before
the command saves all changes. Check the final `command_result` for the same
`request_id`. Individual `checkpoint_committed` records are available at DEBUG.

A power loss or a full disk may prevent the final log entry from being written.
Absence of a failure record cannot prove a successful commit.

## View and correlate

The container's stdout is available through its container manager or `docker
logs`. Durable JSONL files are in the application's mounted data directory. Do
not put these files in the audio library or commit them to a repository.

When using SSH, log in as the account that owns the mounted data directory.
For example, use `less` for a retained file or `tail -n 100 -f` for the current
`listening.jsonl`; use the actual host-side mount path supplied by your installer.

Start with `plan_id` and a time interval. Follow the durable `session_id` to see
its lifecycle and occurrence indices, the browser/MQTT `request_id` to connect
one control action to its result, and `ma_message_id` to associate an MA request
with its outcome. A `start_attempt_id` identifies each new start attempt, while
`origin_request_id` connects a later polling confirmation to the initiating
request even after the HTTP response has returned. These identifiers are kept
full length. `occurrence_id` distinguishes repeat occurrences; the hashed
`track_id` identifies the same media across those occurrences. Device and media hashes allow equality comparisons without
copying their original names or paths. A missing event is not proof something
never happened: retained files may have rotated out, and a crash or observation
gap may prevent a final event. Use the persisted progress and MA logs alongside
this history when investigating a failure.

## Export diagnostics

In the authenticated standalone control page, use **Export diagnostics**
at the bottom. Export preserves the active draft and does not send playback,
volume, library indexing or other MA commands. The browser downloads a ZIP with:

- `report.json`: version, Python/platform family, timezone, effective log settings,
  bounded progress/session summaries and export counts;
- `logs/`: sanitized parseable JSON records from the retained application files;
- `README.txt`: privacy and interpretation notes.

The authenticated `POST /api/diagnostics/export` requires the existing CSRF header
and origin checks. It is rate limited and serializes exports. Files are read only
from known log basenames; symlinks, malformed/partial lines and oversize records
are omitted. At most 70 MiB of input is processed per export, even when a custom
retention setting is larger. Export metadata reports skipped/truncated input.
The archive does not contain raw config, SQLite databases, accounts, audio,
uploads or separate MA/HA container logs. Report generation uses a worker thread;
it does not stop the scheduler or replace the UI state.

## Limits

One app process writes one log directory; separate installations need separate
data/log volumes. Rotation and error throttling are process local. Logging is
best-effort: a disk-full/write error is reported through a bounded stderr event,
but storage faults or sudden power loss can still lose recent records. Docker
and application logs are useful diagnostics rather than a tamper-proof audit
ledger. Do not change playback decisions or grant access based on log contents.
