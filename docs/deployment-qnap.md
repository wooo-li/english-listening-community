# QNAP deployment and operations

Use the [generic installation](installation.md) first. The application does not
require a fixed NAS volume name, checkout location, Docker executable path or
particular speaker. Keep the actual host paths and credentials in private
installation files.

## Install or upgrade in Container Station

For a new household installation, choose `CuckooCue-NAS.compose.yaml` for manual upgrades or `CuckooCue-NAS-Web-Updates.compose.yaml` to grant the updater Docker engine access for web upgrades. Download the selected YAML from the [stable release](https://github.com/wooo-li/english-listening-community/releases/latest), import it into Container Station and deploy it. This file uses the host network and named volumes. Open the NAS address on port **19098** and follow the [Linux/NAS wizard](installation.md#linuxnas-first-run-wizard). Connect an existing Music Assistant, or import the separate music-service file offered by the wizard.

To upgrade, follow the [instructions for your original installation method](installation.md#persistence-and-upgrades). The graphical wizard uses Docker volumes. In the Compose ZIP, `compose.web-updates.yaml` uses the same named volumes as the NAS web-update YAML. The manual `compose.yaml` uses host directories and maps host port 19098 to container port 8098 by default. Identify the running project and its mounts before replacing its image.

The remaining sections cover manually configured deployments and custom builds.

## Select host paths and runtime

Set `DATA_DIR`, `AUDIO_DIR`, `PUID`, `PGID` and `TZ` in a private `.env` suitable for
the NAS. Absolute host paths are permitted; the service configuration uses the documented container paths. Ensure the selected identity can read private
configuration and write data/imports without changing unrelated library ownership.

Use Docker from the host's normal PATH. If Container Station does not expose it,
set an operator-local shell variable to its actual executable:

```sh
DOCKER_BIN=docker
"$DOCKER_BIN" compose --env-file .env config --quiet
"$DOCKER_BIN" compose --env-file .env ps
```

The release kit pulls a prebuilt image. For a custom build, work in a source checkout and set `EL_IMAGE` in your private `.env` to a distinct local tag such as `cuckoocue-local:qnap`. The default `Dockerfile` is the portable application build. The optional
`compose.qnap.yaml` selects `Dockerfile.nas`, reusing a pinned audio runtime for
installations that need that compatibility path:

```sh
"$DOCKER_BIN" compose --env-file .env -f compose.yaml -f compose.qnap.yaml build listening-service
```

That override is a build choice, not a migration of an existing NAS's Compose file
or directories. The two builds can contain different Python/dependency versions;
both require checks in their actual runtime. Do not point a new example at an
existing database until its compatibility and migration behavior are verified.

Mutagen is retained by the application. The complete application combination is
subject to GPLv3 distribution conditions; project-owned source remains available
under Apache-2.0. A reused MA runtime also contains upstream components that keep
their own licenses. A passing runtime test does not establish that a container is
ready for redistribution. Before publishing or handing out a built image, prepare
its component notices and corresponding source as described in
[LICENSING.md](../LICENSING.md) and
[third-party notices](../THIRD_PARTY_NOTICES.md).

Some NAS installations have an unwritable default Docker/buildx cache location.
If needed, choose an operator-owned cache directory before building:

```sh
mkdir -p .build-cache/docker .build-cache/buildx
chmod 700 .build-cache .build-cache/docker .build-cache/buildx
export DOCKER_CONFIG="$PWD/.build-cache/docker"
export BUILDX_CONFIG="$PWD/.build-cache/buildx"
```

These variables do not change `HOME`. Keep caches out of Git. Where registry access
is required, use the host's normal secure authentication rather than copying a
private Docker credential store into the repository.

## Upgrade a custom source build

1. Identify the active Compose files, private configuration, mounts, running image
   ID and source revision. Capture a read-only baseline of plans, revisions,
   learning cursors, sessions, daily budgets and output identity.
2. Wait for no active listening session. Preserve configuration and a consistent
   SQLite backup using the backup API or a stopped-service backup. Restrict backup
   permissions: the database can contain OAuth/session data.
3. Keep the old image under a distinct rollback tag. Validate the new private
   config against the candidate code and build that exact source revision.
4. Run the full automated backend suite inside the candidate NAS runtime, plus
   local setup/Compose/browser checks. Confirm the installed module/revision matches
   the candidate being accepted.
5. Recreate only the application service with the actual selected Compose files:

   ```sh
   "$DOCKER_BIN" compose --env-file .env up -d --no-deps --force-recreate listening-service
   ```

   Include `-f compose.yaml -f compose.qnap.yaml` if that is the chosen deployment.
   Do not substitute example files for an existing stack without review.
6. Check container health and HTTP response, then sign in to the standalone UI and exercise the MA playlist and chosen output. Compare the baseline to ensure existing configuration,
   namespaces, timezone, progress and budgets were preserved. Inspect relevant
   stream logs; health alone cannot confirm audio.

For the per-plan output upgrade, retain the previous deployment `player_id` for
legacy migration. Verify that every existing plan and paused session still names
its original output before changing any selections. In the standalone UI, check that read-only Output device and its edit dropdown share the top of
Plan settings. Refreshing the list must preserve a draft without starting audio.
Verify distinct plan outputs, a playing Save that stops the old output before
continuing the same occurrence on the new one, and a paused Save that stays silent
until Resume on the new device. Check learning position, remaining time and
per-device volume without resetting production learning progress. Exercise
destination-offline/busy and unconfirmed-transfer failures with disposable fixtures;
verify that errors do not falsely acknowledge a completed switch or start two
outputs. An offline output must remain selected rather than falling back to another
player. Keep ordinary learning/timing edits scoped to the next new session.

Do not reset production learning to create a passing test. Prefer temporary state
and a clearly identified disposable fixture. Keep reports public only after
removing private hosts, paths, IDs, recordings and credentials. Human acoustic
acceptance is a separate result from software queue/accounting verification.

## Rollback and recovery

If the candidate fails acceptance, restore the previous source/image and recreate
only the service. Code rollback should not rewind an entire live database or erase
learning that occurred after the backup. If a database migration requires recovery,
stop writers, preserve the failure state and choose a matching full data snapshot
explicitly rather than mixing old database/WAL/SHM files.

Recheck configuration, player, timezone, learning state and health
after restoration. Restart recovery waits conservatively at the saved checkpoint;
it is not a guarantee of seamless or automatically audible recovery.

Changing a bind-mounted configuration does not itself recreate a container or
reload the application.

## Legacy 1.0 service set

This historical profile used the listening service, MA, HA and MQTT.
For that profile see the [legacy HA guide](installation-ha.md). The earlier bundled reverse proxy was retired. Remove its service definition
from an existing deployment as well as its container so a later Compose start
does not recreate it. Preserve the old configuration in a private backup first;
remove only the verified proxy container and do not recreate the other services.
Use the installation's configured MA, HA and Library URLs directly. Historical
frozen backups can still contain the old optional proxy.
