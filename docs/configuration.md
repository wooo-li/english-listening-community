# Configuration

The graphical installers prepare the configuration during Music Assistant authorization. For a manual installation using `compose.yaml` in the Compose ZIP, there are two configuration layers. `.env` is consumed by Compose and selects host
paths/runtime settings. The private JSON passed to `--config` is consumed by the
application. Neither is read from a maintainer's home directory.

Copy the examples and replace every placeholder. Store the real files outside
source control with restricted permissions. The current application reads JSON at
startup; editing a copy or restarting a browser does not reload the running service.

For a manual standalone installation, copy `.env.example` and `app-config.example.json` as described in [Installation](installation.md). Compose publishes `EL_PORT` (default `19098`) on `EL_BIND_ADDRESS` (default `0.0.0.0`) and forwards to container port `8098`. The default data mount is `./data/standalone` and the audio mount is `./audio`.

## Application JSON

| Field | Meaning |
| --- | --- |
| `ma_url` | Required MA HTTP(S) base URL, reachable from the application |
| `ma_token` | Required private access token for Music Assistant |
| `ha_url` | Required in HA mode for OAuth and token validation; optional in local-mode JSON |
| `public_url` | Required browser-facing Library origin; root only, no URL subpath |
| `player_id` | Initial and legacy-plan MA output ID; required in HA mode, optional in local-mode JSON |
| `provider_id` | Required MA local-files provider instance for the audio root |
| `audio_root` | Existing readable/writable audio directory; default `/media/english` |
| `data_dir` | Private database/uploads directory; default `/data` |
| `timezone` | IANA timezone for schedules and midnight rollover; default `UTC` |
| `host` | Application bind address; default `0.0.0.0` |
| `port` | Integer HTTP port from 1 to 65535; default `8098` |
| `mqtt` | Keep `{}` for standalone installations. Broker settings apply to the optional legacy integration |
| `auth_mode` | Set to `local` for standalone installations. Omitting this field selects legacy `ha` authentication |

URLs must not contain inline credentials, query strings or fragments. MA/HA base
URLs can include a path prefix; `public_url` must be an origin at the service root.
Use URLs that are reachable from their required clients. An unresolved example
hostname is not made reachable by copying a template.

String credentials and IDs reject obvious `REPLACE_*`, `YOUR_*`, `<...>` and similar
placeholders. Unknown top-level fields are rejected, except the two retired
development flags described below, which the JSON loader ignores for migration.
Booleans are not accepted as
ports. An invalid timezone fails validation instead of silently choosing another
timezone. Error messages identify a field rather than echoing its secret value.

Daily times use that IANA timezone. A start time that does not exist during a
spring daylight-saving transition is skipped for that date. A repeated autumn
time uses only its first occurrence. Start/catch-up windows use elapsed minutes;
an already-started session still uses its remaining listening-time budget.

### Per-plan output selection

The deployment JSON's `player_id` supplies the initial output; each saved plan
also has a `config.player_id` in the private state database. Users select that
device in **Plan settings → Change device → Save** or while editing the full plan. The
normal Plan settings view shows the saved device in the same position. A display
name is descriptive only; the stable MA player ID is persisted.

The device list comes from the connected MA server, not a separate browser scan
of the LAN. The card reads the list on opening/connection and provides a manual
**Refresh** beside the editing dropdown. It does not poll the list every ten
seconds. Playback progress and live device status still synchronize independently.
Refreshing preserves the current draft selection, including a saved device that
is offline or temporarily absent. It neither saves a plan nor starts playback.

An existing session stores its current `config.player_id`. Saving a changed output
updates the session's target immediately. Playing transfers to the new device
while preserving the occurrence, track position and remaining budget; Paused
changes target without starting audio, so the next Resume uses the new device.
Saving a ready, ended or skipped plan does not start playback. Other session
settings retain their snapshots until a new session; playlist replacement and
explicit progress reset still follow their confirmation/reset rules.

A newly selected target must be online and enabled. A playing transfer also
checks that the destination is not playing unrelated audio before stopping the
old output. A failed preflight or an unconfirmed old-output stop rejects the
output edit and never starts the new device. A paused or inactive save does not
replace the destination's queue or interrupt its audio. After the old output is
confirmed stopped, the new saved/session target
and checkpoint are persisted before startup. If startup then fails, the request
reports an explicit error although the new selection is already saved; the
session remains paused on that target, or waits for recovery if its stop cannot
be confirmed. Review the actual device/status before retrying. The service does
not automatically roll back or restart the old speaker.

A short streaming gap is possible. No unavailable device is replaced automatically.
Volume remains a live operation on the session's actual player and is not copied
from the old output or stored as a per-plan default.

`audio_root` and `data_dir` can be absolute or relative. Relative paths resolve
against the JSON file's directory, not the shell's current working directory.
`~` expands for native-process configurations. The private data directory must not
equal or be nested inside the audio root, because MA can read the audio library.
Validation creates no directories. Application startup creates `data_dir` after
validation; `audio_root` must already exist. Runtime validation checks directory
read/write/traversal access for the process identity, including the nearest existing
parent when the private data directory does not exist yet.

### Container versus native paths

The example targets Docker: host `AUDIO_DIR` mounts to `/media/english`, and host
`DATA_DIR` mounts to `/data`. The JSON uses those container paths even if the checkout
or persistent files are somewhere else on the host. MA's local-files provider must
see the same imported files under the configured audio-root path.

For native development, create a separate private JSON and use appropriate relative
or absolute host paths. Do not replace another instance's working file with a development
example. The command below checks paths on the machine where it is executed:

```sh
python -m listening --config local/config.json --check
```

The setup helper's `check` subcommand uses schema validation without container-path
existence checks. `--host-audio-dir` can separately validate an intended bind source.

## MQTT and installation identity (optional HA integration)

| Field | Meaning / default |
| --- | --- |
| `host`, `port` | Broker connection; existing default behavior uses localhost/1883 |
| `username`, `password` | Broker credentials; a password requires a username |
| `instance_id` | Optional stable installation namespace, such as `listening` |
| `prefix` | Optional command/state topic prefix; otherwise derived from instance ID |
| `client_id` | Optional MQTT client ID; otherwise derived from instance ID |
| `discovery_prefix` | HA MQTT discovery prefix; default `homeassistant` |

Instance IDs match `[a-z0-9][a-z0-9_]{0,47}`: lowercase letters, digits and underscores,
starting with a letter or digit. Hyphens are excluded from this field so generated
HA entity names do not rely on ambiguous slug normalization. MQTT client IDs/topic
prefixes may still use hyphens. Topic prefixes are relative and must not contain
wildcards, empty levels or whitespace. Different installations sharing
a broker need unique identities, topic prefixes and MQTT client IDs. Containers
also need separate data directories and non-conflicting service ports.

With `instance_id: "listening"`, default topics begin at
`english_listening_listening`, and plan sensors use
`sensor.el_listening_plan_1_state` through `plan_3_state`. The generated dashboard
uses the matching sensor names and topic prefix.

When `instance_id` is absent, legacy names remain: `english_listening`,
`english-listening-service` and `sensor.el_plan_1_state` through `plan_3_state`.
Do not add an instance ID during an upgrade merely because it appears in the new
example: it changes discovery identities. Plan state in SQLite is not renamed by
MQTT discovery, but old retained discovery messages/entities can remain. Back up,
plan the namespace migration and regenerate the HA artifacts deliberately.

MQTT discovery does not create the HA broker integration or grant a user permission
to call `mqtt.publish`. Using `mqtt: {}` disables the HA/MQTT control path; the
HTTP/Library service remains a separate authenticated entry point.

## Upgrade compatibility

Existing explicit connection URLs, IDs, timezone and mounts remain installation
configuration. New defaults do not override values already present in JSON. Keep
the original timezone explicit when upgrading an older deployment that relied on
an implicit timezone. Preserve an omitted legacy MQTT instance ID until choosing
a migration.

When upgrading from the single-output schema, plans and drafts without a player
ID inherit the existing deployment `player_id`. Legacy sessions and queue-recovery
state are bound to that existing output before subsequent plan edits can change
the selection. Preserve the same deployment default for this first upgrade. Once
saved plans have explicit IDs, changing only the deployment default is not a way
to retarget them; review each plan's **Output device** instead. This migration
does not reset learning progress, repetitions, rounds or remaining listening time.

If an older native-process setup relied on relative paths being interpreted from
its working directory, convert those paths to their intended absolute locations
or rewrite them relative to the JSON directory before upgrading. Verify that the
candidate opens the original data directory; a newly created empty database is
not a successful progress migration.

Private installation configuration and household audio are not part of the
project's source release. Hosting them beside the application does not by itself
apply the application's GPLv3 distribution conditions to that unrelated content.
Do not include credentials, session databases or recordings in source bundles or
corresponding-source archives. Application source, build/install inputs and
required dependency source are separate from those private data files; see
[LICENSING.md](../LICENSING.md).

The service does not manage DNS or update active HA dashboards automatically.
Changing `public_url` changes the browser origin. Sign in again at the new address. In HA mode, regenerate the dashboard links.
See [installation](installation.md) and [QNAP operations](deployment-qnap.md).

## Standalone household setup

The default standalone template explicitly selects local authentication. For a second development instance, use its own data directory, project and published port. See the [development profile](v2-standalone-development.md).

| Setting | Meaning |
| --- | --- |
| `auth_mode` | Use `local` for household setup/sign-in, as in the standalone example |
| `ha_url`, `player_id` | May be omitted only in local JSON; omitted output means no device, with no automatic fallback |
| `mqtt` | Set to `{}` for the standalone profile, which does not use HA/MQTT presentation |

Scheduling is controlled per plan through **Edit plan → Weekly schedule**, using the enable or disable action and then saving the plan. There is no server-wide development scheduling lock
or application output allowlist. The dropdown uses MA's available device catalog;
normal device availability and playback checks still apply.

`dev_mode` and `dev_player_ids` belonged to the first restricted validation slice.
They are no longer supported controls. `Config.load` ignores these two keys in
older JSON files for compatibility; remove them when updating a private config.
Their presence does not disable schedules or restrict outputs. New templates
omit both fields.

Keep each instance's configuration, database, sessions and data directory separate.
MA, audio files, playlists and output devices are shared. Each app runs one active
plan, but there is no cross-instance playback arbiter: starting, pausing or changing
volume from either version can affect the same MA output. Users coordinate those
operations and schedules through the two GUIs; conflicts are accepted, not blocked.

The first successful registration creates the household account at the configured control-page address. Create it before sharing access to a new installation. Further registrations are rejected, including after a restart.
Do not share the 1.0 database, user sessions, data directory or MQTT prefix.


## Standalone display language

No server/plan configuration is required. The standalone header offers Automatic,
English and Simplified Chinese; Automatic follows the current browser language, using English
for unsupported languages. A manual preference is stored in browser localStorage
under `english-listening.locale`, scoped to the service origin (including port).
It is not stored in the household database. Other tabs receive changes immediately;
when storage is blocked the current page remains switchable without persistence.
HA-mode display language continues to belong to the HA user.


## Application logging

Optional deployment fields default to `log_level: "INFO"`,
`log_max_bytes: 10485760`, and `log_files: 7`. The file count includes the
current file. Logs persist in `data_dir/logs`, independently of container
stdout; preserve the data volume across upgrades. `DEBUG` includes request
starts and successful HTTP/MA transport details (including polling and mutations)
and should be used for a limited investigation. INFO retains final business
outcomes and observed state transitions. Distinct explicit failures are not
coalesced across request IDs. Neither raw
configuration nor audio content belongs in a log. Details and the authenticated
diagnostic download are documented in [Logs and diagnostic exports](observability.md).
