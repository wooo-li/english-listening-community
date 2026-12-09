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
  Requested starts and MA acknowledgements are DEBUG. Saving a plan records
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
