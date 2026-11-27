# 2.0.0.dev10 logging acceptance

Date: 2026-11-12. Scope: v2 structured business diagnostics and authenticated
export, with shared MA and the existing v1 instance left unchanged.

| Check | Result |
| --- | --- |
| Backend suite, local Python 3.13.5 | 344 passed |
| Backend suite, NAS Python 3.14.7, disposable network-none runtime | 344 passed |
| Complete UI suite, desktop light/mobile light/desktop dark | 222 passed |
| Actual image Python/static source hashes | Matched reviewed source |
| Seven-file rotation and UTF-8 byte accounting | Current plus .1 through .6; bounds passed |
| Log context/privacy/error throttling | Correlation, redaction, safe exception chains and bounded caches passed |
| Actual engine AA BB CC × 2 | Twelve observed occurrence starts/ends reconstructed in order |
| Session recovery and simultaneous save diagnostics | Durable IDs preserved; stale saves do not claim success |
| Diagnostic HTTP authorization/CSRF | Unauthorized and wrong-origin/header requests rejected |
| Corrupt/symlink/hardlink/FIFO log inputs | Skipped or rejected without blocking/private file export |
| Download and translated UI | ZIP download, failure/retry and unsaved draft preservation passed |
| Wheel/source distribution | Five UI assets and five license materials checked |
| Public source/link scan | Passed |

## NAS acceptance using the installed image

A network-none QA container used disposable state and a loopback fake MA. It
configured the real logging handlers, claimed a test account, emitted correlated
control/MA events, exported the ZIP, closed/recreated the app and reopened logs.
Effective settings were INFO, 10485760 bytes/file and seven total files. The
account hash and old event records survived restart. Query success was silent
at INFO. Export included no test credentials, raw output IDs or audio, and made
zero MA calls. Image source hashes matched the reviewed candidate.

The earlier NAS test harness initially resolved a third-party package named
`tests`; imports were made explicit for unittest discovery and the complete
344-case run then passed. A separate acceptance runner path was corrected to
import from the installed image package directory. These were harness issues,
not evidence of real-device playback acceptance.

## Interpretation

No household plan or audio mutation was sent by these checks. Event records
distinguish requested operations, MA acknowledgement and owned-queue Playing
observations. They cannot establish physical audibility. Real Zeppelin/Web
acoustic and long-running lifecycle acceptance remain separate follow-up work.

Operational behavior and privacy limits are documented in
[Logs and diagnostic exports](../docs/observability.md). Raw logs, private
configuration, account state, NAS paths and diagnostic archives remain outside Git.


## Live v2 deployment

The v2-only image upgrade retained private config/account hashes after an offline
backup. Actual startup events reported INFO, seven total files and 10485760
bytes/file. Durable log directory/file modes were 0700/0600; actual stored JSON
contained no configured MA token. Docker stdout was independently configured
for seven 10m files. The actual control/JavaScript assets matched the reviewed
source, unauthenticated diagnostic export returned 401, and the container is
healthy. Original v1/MA/HA/MQTT container identities/start times and v1 config
hash were unchanged. Shared MA's own logging settings were not modified.


## NAS-owner log access — 2.0.0.dev11

A root-running container previously created root-owned 0700/0600 logs, so the
host data owner could not read them over SSH. The writer now derives UID/GID
from the opened data-directory inode and, only when running as root, applies
that owner through opened descriptors before enforcing private modes. Existing
backups, new rotated files and shutdown/reopen paths follow the same policy.
Non-root runs do not call chown, and the data directory itself is not chowned.

27 focused logging checks and all 346 backend checks passed locally and on the
NAS runtime. A disposable root-run NAS check inherited the real host account's
UID/GID, repaired existing root-owned files, forced seven-file rotation and
reopened/reconfigured the writer. A child process dropped to that host identity
and read every retained file. Directory/file modes remained 0700/0600.
The existing live log ownership was repaired for immediate SSH access without
changing private database/config ownership or enabling group/world read access.

Live v2 deployment verified that the SSH data-owner account can open the exact
log path; all log files have inherited UID/GID and private modes. Startup records
from both dev10 and dev11 remain in the same file after container recreation.
Account/config hashes and original service identities/config remain unchanged.

## Compact action history — 2.0.0.dev12

Date: 2026-11-12. Default INFO now keeps business outcomes and real transitions;
HTTP request starts, successful HTTP/MA protocol details, acknowledgement-only
start events and duplicate state summaries remain available at DEBUG. Constant
structured logger names and absent optional correlation scope are omitted. Full
request/session/occurrence/attempt IDs, meaningful zero/false/unknown values,
failure categories, changed field names and occurrence indices remain available.

| Check | Result |
| --- | --- |
| Complete local backend suite, Python 3.13.5 | 370 passed |
| Complete NAS-image backend suite, Python 3.14.7, network none | 370 passed |
| Existing desktop/mobile/dark UI suite | 222 passed; no UI asset changes |
| Reviewed Python/static sources vs built NAS image | All hashes matched |
| Consecutive explicit command and MA failures | Each request retains its final result; full IDs preserved |
| Automatic player polling vs manual refresh | Repeated background warnings coalesce; distinct explicit refresh failures do not |
| Play/Resume acknowledgement | Application Starting/awaiting confirmation, never a premature observed Playing claim |
| Later owned-queue Playing confirmation | Correlates to its start attempt and originating request |
| Pause when offline/unknown | Local ownership release remains distinct from observed quiet output |
| Positive quiet confirmation | Requires an available owned queue explicitly idle or paused |
| Skip/reset and recovery history | Originating reason, session modes and occurrence context retained |
| Privacy, ownership, seven-file rotation, diagnostic export | Existing regression checks passed |

An installed-image A/B acceptance used disposable private state and a loopback
fake MA inside network-none containers. Both dev11 and dev12 ran the same seven
actions: successful Play, Pause, a failed Resume with synthetic upstream HTTP
500, local Pause after the output became unavailable, two further offline Resume
attempts and Save. The new format produced **17 records / 6,867 bytes**, compared
with **74 records / 29,474 bytes** previously (about 77% fewer records and bytes).
Fixture access logging was disabled to match the production CLI; DEBUG was not
enabled. Six command outcomes and the successful save were all present; all three
failed HTTP actions also retained their transport results. Repeated background
state observations did not add duplicate INFO records.

Each corresponding action returned the same HTTP status, application state,
learning cursor, session status and remaining budget in both images. This verifies
that the log changes did not change the tested playback/accounting decisions.
It does not establish physical speaker sound or resolve the separate MA/browser
receiver failure seen earlier. Human listening and network-speaker acceptance
remain separate work.

Fresh successful Play/Resume diagnostics report `application_state: "Starting"`,
`playback_confirmed: false` and `outcome: "awaiting_confirmation"`. A later
`session_playing_confirmed` requires observed Playing in the owned queue and
carries `start_attempt_id` and `origin_request_id`. Local offline pause records
`output_state: "unknown"`, `stop_confirmed: false`. Unknown or missing queue state
also cannot produce a positive stop confirmation. UI/API playback-state semantics
and household timing rules remain unchanged.

The NAS v2-only upgrade was backed up before replacement and is healthy on
2.0.0.dev12. Installed image digest:
`sha256:55a567bd76f329cb742e5e1628f82521ffa901f64bc53944e4ce46bb0438053e`.
Private config/account hashes and all three saved plan configurations/revisions
were preserved. All 19 installed Python/static file hashes match the reviewed
candidate. Existing dev11 records remain beside new compact dev12 startup events.
The data-owner SSH account can still read the private 0700/0600 logs; application
and Docker retention both remain seven files of 10 MiB/10m respectively. Original
v1/shared MA/HA/MQTT container identities/start times and v1 config hash are
unchanged. No real-device Play, seek, volume or library writes were used by the
isolated acceptance checks.
