# Legacy Home Assistant compatibility installation

This optional Linux profile connects English Listening to Home Assistant, Music Assistant and an MQTT broker. For the current standalone release, follow [Installation](installation.md). Use the optional full-stack file only for a new installation.
This legacy profile uses Linux host networking. Development can use native
Python without controlling a real speaker.

Mutagen is an intentional application dependency. Project-owned source is
Apache-2.0; the complete application combined with Mutagen is distributed under
GPLv3 conditions. Dependencies, service images and your audio keep their own
licenses. See [LICENSING.md](../LICENSING.md) before redistributing an installation
or built image; these local-build instructions are not a redistribution exception.

## Prepare the services

Before starting the application:

1. Make Music Assistant reachable from the service host and create a server token.
2. Connect at least one MA player. Record its actual player ID as the deployment
   default; its display name is not a stable identity. Additional MA outputs can
   be selected per plan after setup. A browser player must remain open and
   connected during tests.
3. Add an MA local-files provider for the directory mounted at `/media/english`.
   Record the provider instance ID. MA must be able to read files written by this
   application under that same container path.
4. Have Home Assistant reachable from the service and from users' browsers.
5. Configure an authenticated MQTT broker and the HA MQTT integration. The service
   and HA must use that broker; an application's broker configuration does not
   automatically configure HA's integration.

Obtain IDs from your own MA installation using its player/provider settings or
authenticated API. The setup tool does not discover devices, mint tokens or create
service accounts. The MA API adapter is version-specific; check the integration
baseline and revalidate it when changing MA versions.

## Configure an application-only deployment

Clone the repository to any working directory. From its root:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install --no-deps -e .
mkdir -p audio data/listening generated
cp .env.example .env
cp app-config.ha.example.json data/listening/config.json
```

`python3` must be Python 3.13 or newer. Edit the copies before running checks:

- `.env` selects host-side mounts, container UID/GID, image name and timezone.
- `data/listening/config.json` contains service URLs, credentials, MA IDs, the
  listening timezone and container-side paths. See [configuration](configuration.md).
- Select a unique `mqtt.instance_id` for a new installation sharing a broker.
  An existing deployment should retain its current identity unless migrating it.
- Match `TZ` and the JSON `timezone` intentionally; the JSON timezone governs
  schedules and midnight session expiry.

Set `PUID`/`PGID` to the identity allowed to access the selected mounts. On a Linux
host these can be the output of `id -u` / `id -g` for the intended service owner.
The configuration owner must let that identity read its `0600` file; the service
must write the data and import directories. Do not recursively change ownership
of an existing audio collection merely to match an example.

```sh
chmod 700 data/listening
chmod 600 .env data/listening/config.json
python tools/setup.py check --config data/listening/config.json --host-audio-dir ./audio
python tools/setup.py ha --config data/listening/config.json --output generated/ha
docker compose --env-file .env -f compose.ha.yaml config --quiet
docker compose --env-file .env -f compose.ha.yaml up -d --build listening-service
docker compose --env-file .env -f compose.ha.yaml ps
```

The host audio check is optional and must use your chosen `AUDIO_DIR` if it differs
from `./audio`. Setup validates the JSON but skips existence checks for paths
inside a future container. Runtime startup validates the actual mounted audio
directory. `check` makes no network request and does not prove that a token,
provider or player is usable.

The configuration's `public_url` is the browser-facing Library origin. Open that
URL for the Library, and `<public_url>/health` for the unauthenticated HTTP health
check. A health response does not verify HA, MA, MQTT or audible output.

## Install the HA interface

The `ha` command creates these local artifacts:

- `generated/ha/www/english-listening-plan-card.js`
- `generated/ha/listening-resources.yaml`
- `generated/ha/listening-dashboard.yaml`

Copy the card into HA's `www` directory. Register the generated resource as a
JavaScript **module** under HA dashboard resources. If resource editing is hidden,
enable the relevant advanced/dashboard editing options in HA. The generated URL
has a content hash to distinguish card revisions.

The same module contains the plan card and localized Library entry card. On an
existing dashboard, update its Library view to the generated entry as well as the
resource URL; an old native URL button does not pass the current HA user's language
to the Library. Preserve unrelated dashboard configuration when applying that
change. No additional language configuration is required: the controls follow the
HA user's interface language, with English as the unsupported-language fallback.

Create a new manual dashboard in HA, then paste the generated dashboard content
into its raw configuration editor. The files contain JSON, which is valid YAML.
Use the generated sensor IDs and MQTT prefix together; the raw source template
contains placeholders and is not the final deployment dashboard.

Do not replace an existing HA `configuration.yaml`, storage directory or unrelated
dashboard with this repository's templates. The setup tool does not perform that
installation. A dashboard URL/path can be selected in HA. Library's return link
opens the configured HA base URL; open the intended plan dashboard there to review
and save a playlist assignment.

Verify that the three plan sensors appear through MQTT discovery, open the new
dashboard, review each plan's **Plan settings → Output device**, select a playlist
and save it. Use **Edit plan → Refresh** if an output was connected after opening
the page. The service reads MA's player catalog; it does not pair speakers itself.
Keep schedules disabled during setup.
Only explicitly start a real-player test when someone can monitor it.

## Optional new full stack

`compose.full-stack.yaml` adds MA, HA and Mosquitto. Prepare the host directories
selected by `MA_DATA_DIR`, `HA_CONFIG_DIR`, `MQTT_CONFIG_DIR` and `MQTT_DATA_DIR`
before starting it. Copy `deploy/mosquitto.conf` into the broker configuration
directory and create its `passwd` file with Mosquitto's password utility. Configure
the same username/password in the service JSON and the HA MQTT integration.

For example, with a Docker-accessible broker configuration directory:

```sh
mkdir -p audio data/listening data/music-assistant data/home-assistant data/mqtt/config data/mqtt/data
cp deploy/mosquitto.conf data/mqtt/config/mosquitto.conf
docker run --rm -it --user "$(id -u):$(id -g)" -v "$PWD/data/mqtt/config:/work" --entrypoint mosquitto_passwd eclipse-mosquitto:2 -c /work/passwd listening
docker compose --env-file .env -f compose.ha.yaml -f compose.full-stack.yaml up -d music-assistant home-assistant listening-mqtt
```

This command prompts for a password; do not put it in shell history or a committed
command. It uses the current host user's UID/GID; set `PUID`/`PGID` to match, or
replace the utility's user argument with the intended service identity. Adapt all
paths if using different `.env` directories, and ensure broker permissions allow
reading the password file. Initialize MA/HA normally, obtain their IDs
and token, finish the application JSON, then start `listening-service` with the
same two Compose files. Do not start a second broker or MA/HA on occupied ports.

The supported 1.0 stack consists of the listening service, MA, HA and MQTT.
Use each configured service URL directly; the project no longer supplies a
reverse-proxy service or hostname routing setup. Existing external infrastructure
is managed separately. QNAP runtime reuse is documented in
[QNAP deployment](deployment-qnap.md).
