# Install English Listening 2.1

**English** · [简体中文](installation.zh-CN.md)

Choose the host that will stay on for scheduled listening.

- **Mac** — use the bilingual installer below. It discovers Music Assistant and opens the listening controls after authorization.
- **Linux or Docker-capable NAS** — start at [Prepare the host](#prepare-the-host). Run the commands from the extracted source directory on the Docker host. You need Docker with Compose, a writable audio directory, and access to Music Assistant.
- **Existing Home Assistant integration** — see [HA compatibility](installation-ha.md). The standalone 2.1 installation has its own web interface and household login.

## Mac installer

1. Install and start Docker Desktop with its command-line tools. Download the source with **Code → Download ZIP** and extract it, or clone the repository.
2. Double-click **Install on Mac.command**. The source launcher uses the Mac’s `/usr/bin/python3`. If macOS prompts for Command Line Tools, finish that installation and reopen the launcher.
3. Confirm the discovered Music Assistant server and sign in on its authorization page. If you want a new Music Assistant on this Mac, use **帮我安装 / Install for me** when discovery finds none.
4. The source installer builds English Listening and opens the control page. Create a household username and password. The wizard supplies the one-time setup grant automatically. If its ten minutes expire, reopen the installer.

If discovery misses an existing server, choose **手动输入地址 / Enter address manually** beside **帮我安装 / Install for me**. Enter the Music Assistant web address and select **检查地址 / Check address**. A bare hostname uses port 8095. Include the port shown in your browser for a custom port. If the check fails, correct the entry in place. Verify the displayed server name, then confirm and sign in on the Music Assistant page.

To install a new server when none is discovered, select **帮我安装 / Install for me**. After the download and startup, enter a username and password for the new Music Assistant administrator and select **创建并连接 / Create and connect**. The wizard configures the local music library for the shared audio folder, starts English Listening and opens the household account form. Keep both accounts. The MA account administers the music service and the household account signs in to English Listening.

The Mac wizard puts its MA in a private Docker Compose network with its own data volume. Its administration port is assigned on loopback. The installer publishes an audio stream port on the Mac’s household LAN address, and a per-installation login agent discovers DLNA speakers on the physical network. During initial setup the wizard waits briefly for devices to register. To see a speaker that comes online later, use **Plan settings → Change device → Refresh**. Reopening the same installer directory resumes the installation after an interruption.

**登录 Mac 后自动启动熏听 / Start English Listening when I log in to my Mac** is selected by default. Access is local to this Mac by default. Select **允许家庭 Wi-Fi 访问 / Allow home Wi-Fi access** in the Mac installer to also publish the listening control page on the Mac’s household network address. The Mac must stay on and both devices must be on the same LAN. Scan the displayed QR with the iPhone Camera, open it in Safari and sign in with the listening household account. From the control page, choose **Share → Add to Home Screen → Add** (choose **Open as Web App** if offered). The QR contains only the control-page address. Reopen the installer to show the QR again after an address change or clear the checkbox to turn off access. The original Mac loopback URL remains available. Open the installer again to return to the same installation. Its configuration, SQLite database, audio directory and build log are under `~/Library/Application Support/English Listening/standalone`. The existing-server path works with MA playlists and speakers. With a newly installed Mac-managed MA, open **Library → New playlist → Upload audio files**, select multiple files, then save the playlist. When connecting an existing MA, configure a shared directory and filesystem provider for uploads as described below. The Compose installation below also supports a LAN-accessible control page.

## Prepare the host

```sh
mkdir -p audio
(
  umask 077
  mkdir -p data/standalone
  cp .env.example .env
  cp app-config.example.json data/standalone/config.json
)
id -u
id -g
```

The private data directory and configuration should be readable only by the service owner (`0700` for the directory and `0600` for the file). Use the copies above for a **new** installation. During an upgrade, reuse your private configuration and database. In `.env`, set `PUID` and `PGID` to the UID and GID of the account that owns the private data and can write uploaded audio. Set `TZ` to your IANA time zone, for example `Asia/Singapore`. Set `AUDIO_DIR` to the host directory shared with MA. Give the MA service read and directory-traversal access there, including newly uploaded files. The listening service needs read and write access. If you choose a different `DATA_DIR`, place `config.json` in that directory and use it in the paths below.

## Connect Music Assistant

**With an existing MA server**, use its LAN hostname or IP address and port (usually 8095). The listening container must be able to reach this address. Inside its container, `localhost` points to English Listening itself. Existing playlists stream from MA. For uploads across two hosts, mount the same network share on both hosts and point `AUDIO_DIR` and the MA filesystem provider at that share. Creating directories with matching names on the two machines does not share the files.

**To start MA on a new Linux host**, the optional Compose file uses host networking for speaker discovery and mounts the same audio directory at `/media/english`. On Linux, add `COMPOSE_FILE=compose.yaml:compose.ma.yaml` to your private `.env` so all subsequent commands manage the same two services. With the example paths, run:

```sh
mkdir -p data/music-assistant
docker compose up -d music-assistant
```

Open MA on port **8095** and complete its first-run setup.

In MA, configure the **local filesystem** music provider for the shared audio directory. If MA runs in Docker, mount that directory at `/media/english` in MA too. Locate its provider **instance ID** (typically `filesystem_local--…`) and create an MA access token. Check that your intended speaker appears and can play from MA.

Edit the following fields in the private `config.json`:

| Field | What to enter |
|---|---|
| `ma_url` | MA's address as seen by English Listening, for example `http://music.example:8095`. Replace example hostnames with your own. |
| `ma_token` | The access token for that MA server. |
| `provider_id` | The instance ID of the local filesystem provider above. |
| `public_url` | The exact address family members will open, including scheme and port, for example `http://listening.example:19098`. Login checks this origin. |
| `timezone` | The IANA time zone for weekly schedules and midnight rollover. Match your chosen `TZ`. |

Keep `auth_mode` set to `local`, `mqtt` set to `{}`, and the internal port at `8098`. Compose publishes it on host port `19098`. If you change `EL_PORT` in `.env`, update `public_url` to match. Choose the speaker later in the UI.

## Build, check and start

```sh
docker compose config --quiet
docker compose build listening-service
docker compose run --rm --no-deps listening-service python -m listening --config /data/config.json --check
docker compose up -d listening-service
docker compose ps
curl -fsS http://localhost:19098/health
```

If Docker Hub is unreachable, you can preload the official Python image from its public ECR mirror with `docker pull public.ecr.aws/docker/library/python:3.13-slim` and `docker tag public.ecr.aws/docker/library/python:3.13-slim python:3.13-slim`, then repeat the build. If the host needs a public PyPI mirror, use `docker compose build --build-arg PIP_INDEX_URL=https://your-mirror.example/simple listening-service` with your trusted mirror URL. Use a URL without credentials.

Use your published port in the health check. If you set `EL_BIND_ADDRESS` to a specific LAN address, use that address too. A successful health response includes the application version. If startup fails, run `docker compose logs --tail=80 listening-service`. Check ownership of the bind mounts, file permissions and any unedited placeholder in the JSON. The configuration check validates settings and filesystem access; the playback step below exercises the MA connection.

## Sign in and play the first track

1. Open the exact `public_url` in a browser. At the first-run screen, read the one-time setup code privately on the host with `docker compose exec listening-service cat /data/setup-code.txt`. Enter the code, a household username and a password of 8–128 characters.
2. Open **Library**. Select an existing MA playlist or choose **New playlist**, upload audio files and save. You can also add tracks with **Choose existing audio**.
3. Open a plan, select **Edit plan**, choose the playlist and an online output, then **Save plan**. Click **Listen now** and confirm sound at the speaker. If the device is offline, bring it online and click **Retry playback**.
4. Under **Edit plan → Weekly schedule**, choose days, time and duration, enable listening and save. Verify the next session time on the control page.

## Persistence and upgrades

The private data mount holds `config.json`, the household account, SQLite learning progress and schedules. The audio mount holds the shared files. Before upgrading, save the private configuration and a consistent SQLite backup, keep the audio directory, and reuse the same mounts and Compose project when recreating the service. Only one running English Listening instance may write a given database. See [configuration](configuration.md) and [NAS backup and recovery](deployment-qnap.md).

If you already run the separate `compose.v2-dev.yaml` profile, retain its project name, `EL_V2_DATA_DIR` and port when upgrading it. For an installation originally using host networking with HA, use [the HA Compose file](../compose.ha.yaml) with its existing project and environment. Starting the standalone example on an occupied port requires choosing a free `EL_PORT`.

## Reset the household password

### From the Docker host

Open the directory and Compose project used to start English Listening. Generate a one-time reset code there:

```sh
docker compose exec listening-service python -m listening --reset-password
```

On a NAS with a graphical container manager, you can also open the running listening container’s terminal and use the command below.

### From the container terminal

If you already have the English Listening container terminal open, run:

```sh
python -m listening --reset-password
```

### Use the reset code

Give the printed code privately to the household member. Open the configured English Listening sign-in page, choose **Forgot password? / 忘记密码？**, then enter the code and the new password twice. Sign in with the existing username and the new password.

The code expires after 15 minutes. Running the command again replaces the earlier code. A successful reset signs out existing sessions and preserves listening plans, progress and playlists. The initial setup code is for first installation only.

## Optional Mac preview package (maintainers)

Install PyInstaller in a Mac build environment. Run these commands from the 2.1 checkout on the architecture you intend to distribute. The builder verifies the image version and architecture, includes the image and Python runtime, and applies an ad-hoc signature. Use a fresh output filename for each build.

```sh
docker --context desktop-linux build -t english-listening:mac-preview .
python3 tools/build_mac_dmg.py --image english-listening:mac-preview English-Listening-Mac.dmg
```

Public distribution still needs Developer ID signing, Apple notarization and an acceptance test of that downloaded release.

For testers who have received that preview DMG, see the Chinese [family trial guide (HTML)](mac-family-trial.zh-CN.html) or [PDF](mac-family-trial.zh-CN.pdf).
