# Install CuckooCue

**English** · [简体中文](installation.zh-CN.md)

> This guide covers 3.x packages. Keep your existing 3.x installation and read the [migration guide](migration.md) before trying 5.x. For a 5.x installer, see the [5.x installation guide](installation-v5.md).

Choose a host that will stay on for scheduled listening and download its installer from the [3.x release](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13). If your family already uses CuckooCue, follow the [upgrade steps](#persistence-and-upgrades).

- **Windows** — download the [desktop preview](#windows-desktop-preview) and open it.
- **Mac** — use the bilingual installer below. It discovers Music Assistant and opens the listening controls after authorization.
- **Ubuntu/Debian desktop or NAS with a container manager** — use the [first-run wizard](#linuxnas-first-run-wizard) for a new installation.
- **Headless Linux server** — for a new household, choose [one-command setup with web updates](#deploy-once-with-web-updates-on-linux). For a custom port or data directory, use [manual setup](#prepare-the-host).

**Already have CuckooCue at home?** To play those plans through another computer’s speakers, jump to [Use another computer as a speaker](#use-another-computer-as-a-speaker) for Windows or Linux, or [use a Mac as a speaker](#mac-installer).

## Windows desktop preview

1. Download and open the [3.x Windows EXE](https://github.com/wooo-li/english-listening-community/releases/download/v3.0.13/CuckooCue-Setup-3.0.13-Windows-preview.exe) and select **Install and open**. The installer adds **CuckooCue** to Start for your Windows account.
2. If you see **Get Docker Desktop**, select it and open the downloaded Docker installer. Follow its prompts. Keep CuckooCue open so it can continue when Docker starts. If Windows asks you to restart, reopen **CuckooCue** from Start after signing in.
3. Finish in the browser. Music Assistant is the service that connects your playlists and speakers. If you already use it, select **Connect** beside its name and sign in. If it does not appear, **Enter address manually** accepts its usual web address. To set up a new service on this PC, choose **Install for me**, enter a new administrator username and password, and select **Create and connect**.
4. Choose your household username and password, confirm the password and select **Create account**. **My plans** opens. Next time, select **CuckooCue** in Start to return to the same account and plans.

**First download.** Keep the installer open. It shows which component is being prepared, downloaded or started, the elapsed time and the amount downloaded against the estimated download size for this PC, with a percentage. Layers Docker reports as cached are excluded. When the total is unavailable, the installer shows the available byte count and elapsed time. If you choose **Install for me**, the browser also shows Music Assistant’s progress. Until Docker reports bytes, the installer shows the estimated size and waits for a reading. Small transfers show up in kB and progress below one percent reads **<1%**. Cached components can go straight to startup.

If your default browser does not open the setup page, choose **Open in Microsoft Edge** in the wizard. After setup, you can also choose **CuckooCue (Microsoft Edge)** from Start. CuckooCue remembers this choice for subsequent launches.

If Docker says **Virtual Machine Platform** is disabled, reopen the Docker installer and choose **All-users installation**. Windows will ask an administrator to approve enabling the feature.

If Docker asks for WSL 2, follow its instructions to install or update WSL, restart Windows if prompted, then open **CuckooCue** from Start. If someone else manages this PC, ask them to complete this step. [Microsoft WSL installation guide](https://learn.microsoft.com/windows/wsl/install)

If the first download stalls or reports a proxy connection error, open Docker Desktop **Settings → Resources → Proxies**. If your network requires a proxy, make sure it is running and select the system proxy or enter your network's proxy address. If you stopped using a proxy, clear the obsolete setting in Windows or Docker. Apply your changes, then select **Retry** in CuckooCue. [Docker proxy settings](https://docs.docker.com/desktop/settings-and-maintenance/settings/#proxies)

![The browser wizard offers to connect to a discovered home music service.](assets/installation/windows-first-run-en.png)

The preview EXE is unsigned, so Windows may display an unknown-publisher prompt. The preview opens the controls on this PC. Keep the PC awake and Docker Desktop running for scheduled listening. Your Windows version and PC must support [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/).

### Uninstall on Windows

If your installer included the update worker, open `shell:startup` in File Explorer, delete the **CuckooCue Update** shortcut, then end **CuckooCueUpdate.exe** in Task Manager.

**Keep your library for later.** Close the installer. In Docker Desktop, open **Containers**, find **cuckoocue-windows** and stop the whole group (■). In File Explorer, enter `shell:Programs` in the address bar. Delete the **CuckooCue** shortcut and **CuckooCue (Microsoft Edge)** if present. Keep the Docker volumes and the folder `%LOCALAPPDATA%\CuckooCue`. Your accounts, plans, listening progress and uploaded audio stay on this PC. To resume, start the same group (▶) in Docker Desktop and run the Windows installer again to restore the shortcuts.

**Permanently remove this installation and its data.** Back up anything you want to keep first. This also deletes the database of a Music Assistant created with **Install for me**. A Music Assistant connected by address is separate.

1. With the installer closed, open Docker Desktop → **Containers**. Stop and delete the **cuckoocue-windows** group.
2. Open **Volumes**. Delete the following volumes belonging to that group, if present: `cuckoocue-windows_data` (household account, plans and progress), `cuckoocue-windows_audio` (uploaded audio), `cuckoocue-windows_music` (locally installed Music Assistant) and `cuckoocue-windows_pairing` (local service identity).
3. Remove the Start shortcuts as described above. Enter `%LOCALAPPDATA%` in File Explorer and delete the **CuckooCue** folder. Docker Desktop and WSL can stay installed.

## Linux/NAS first-run wizard

Start Docker with Compose on a host that can stay on. This wizard sets up a new installation on port **19098**. Complete first-time setup on your trusted home network. For existing installations, follow the upgrade instructions. Download the matching file from the [3.x release](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13).

![The first-run wizard on Ubuntu offers Install for me or Enter address manually when it finds no music service.](assets/installation/linux-nas-first-run-en.png)

1. **Open the CuckooCue setup wizard on your host.**

   - **Ubuntu/Debian desktop:** Download the DEB whose name starts with `CuckooCue-Linux-`, open it in the system installer, then open **CuckooCue Setup** from Applications. Your system may ask for administrator approval.
   - **NAS:** Download the [3.x NAS setup file](https://github.com/wooo-li/english-listening-community/releases/download/v3.0.13/CuckooCue-NAS-Web-Updates.compose.yaml). Create an application in your container manager, enter a project name, import the file and deploy. Open `http://your-nas:19098`. The NAS must support Compose, host networking and named volumes.
     - **For administrator-managed updates**, the release attachments also include `CuckooCue-NAS.compose.yaml`. CuckooCue checks for releases. An administrator upgrades it in the container manager. This file requires no Docker management access.
     - **Updates from the controls** · `CuckooCue-NAS-Web-Updates.compose.yaml`. **Deploying this file grants the separate updater control of the local Docker engine.** It starts the wizard. When a release is available, a signed-in household user can select the footer version, then **Upgrade to v…**. Checking for releases and restarting the NAS do not request an upgrade. If the release only includes the manual file, use that option.

     Web updates require the container manager to allow the updater to connect to the local Unix socket at `/var/run/docker.sock`. This normally gives it the ability to control other containers and potentially gain administrator-level access to the host. Obtain the file from an official CuckooCue release. Only the updater mounts this socket. The listening service and Music Assistant have no such mount. Deployment also configures startup, without an SSH session or a second administrator login.

2. **Choose how to connect Music Assistant.**

   - **Already have Music Assistant?** Select **Connect** beside its name, then sign in on the Music Assistant page. The browser returns to CuckooCue automatically. If discovery misses it, choose **Enter address manually** and use your usual music service address. Existing playlists are ready to use. Uploading local files with an existing server requires a shared audio directory.
   - **Need a new Music Assistant?** Select **Install for me**. With the Ubuntu/Debian desktop DEB, the wizard starts the service automatically. When using a NAS YAML or the Linux web-update YAML, select **Download music service file** and import it as a second project. Return to the wizard and select **Continue after deployment**. Enter a new music service administrator username and password, then select **Create and connect**. The wizard configures the shared audio library. This path requires the default MA port 8095 to be free.

3. **Create your CuckooCue household account.** On **Set up CuckooCue**, enter the household username, password and password confirmation. Select **Create account** to open the controls. Family members sign in with this household account. Keep the other account for administering Music Assistant.

## Mac installer

**To run the listening server on this Mac**, choose **Set up or open a listening server** in the wizard and follow these steps.

1. Install and start Docker Desktop with its command-line tools. If you still need the files, download the Mac wizard ZIP from the [3.x release](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13) and extract it.
2. Double-click **Install on Mac.command**. The source launcher uses the Mac’s `/usr/bin/python3`. If macOS prompts for Command Line Tools, finish that installation and reopen the launcher.
3. Confirm the discovered Music Assistant server and sign in on its authorization page. If you want a new Music Assistant on this Mac, use **Install for me** when discovery finds none.
4. The wizard downloads and starts the matching CuckooCue image and opens the control page. Enter a household username and password, confirm the password and select **Create account**.

If discovery misses an existing server, choose **Enter address manually** beside **Install for me**. Enter the Music Assistant web address and select **Check address**. A bare hostname uses port 8095. Include the port shown in your browser for a custom port. If the check fails, correct the entry in place. Verify the displayed server name, then confirm and sign in on the Music Assistant page.

To install a new server when none is discovered, select **Install for me**. After the download and startup, enter a username and password for the new Music Assistant administrator and select **Create and connect**. The wizard configures the local music library for the shared audio folder, starts CuckooCue and opens the household account form. Keep both accounts. The MA account administers the music service and the household account signs in to CuckooCue.

The Mac wizard puts its MA in a private Docker Compose network with its own data volume. Its administration port is assigned on loopback. The installer publishes an audio stream port on the Mac’s household LAN address, and a per-installation login agent discovers DLNA speakers on the physical network. During initial setup the wizard waits briefly for devices to register. To see a speaker that comes online later, use **Plan settings → Change device → Refresh**. Reopening the same installer directory resumes the installation after an interruption.

**Start English Listening when I log in to my Mac** is selected by default. Access is local to this Mac by default. Select **Allow home Wi-Fi access** in the Mac installer to also publish the listening control page on the Mac’s household network address. The Mac must stay on and both devices must be on the same LAN. First create the household account on the control page opened on the Mac, then return to the wizard. The QR code appears automatically once the wizard confirms the account exists. An installation with an existing account can show it immediately. Scan it with the iPhone Camera, open it in Safari and sign in with the listening household account. From the control page, choose **Share → Add to Home Screen → Add** (choose **Open as Web App** if offered). The QR contains only the control-page address. Reopen the installer to show the QR again after an address change or clear the checkbox to turn off access. The original Mac loopback URL remains available. Open the installer again to return to the same installation. Its configuration, SQLite database, audio directory and build log are under `~/Library/Application Support/English Listening/standalone`. The existing-server path works with MA playlists and speakers. With a newly installed Mac-managed MA, open **Library → New playlist → Upload audio files**, select multiple files, then save the playlist. When connecting an existing MA, configure a shared directory and filesystem provider for uploads as described below. The Compose installation below also supports a LAN-accessible control page.

**Already running CuckooCue on a NAS or another computer?** To use an Apple-silicon Mac as its speaker, open **Install on Mac.command** and choose **Use this Mac as a speaker**. Choose your home Music Assistant or enter its HTTPS address. Sign in with your Music Assistant administrator account. If discovery shows an HTTP address on another machine, enter the HTTPS address whose certificate your Mac trusts. Under **Advanced**, change the Sendspin port only if your administrator has remapped it (default 8927).

When **Speaker ready** appears, open the existing household control page. Under **Plan settings → Change device**, select the Mac by its computer name and save. The native receiver starts at user login and stays connected after you close the browser. This setup requires no Docker on the speaker Mac. Keep it awake during scheduled listening.

<a id="install-only-the-receiver-on-windows-or-linux"></a>

## Use another computer as a speaker

If your family already runs CuckooCue and Music Assistant, you can play a plan through another computer, such as a PC in a child's room. The **desktop receiver** runs in the background on that computer and sends the audio to its speakers. Your existing server still runs the schedule. You can close the browser after setup.

1. **Windows x64:** On the speaker PC, download and open the [3.x speaker EXE](https://github.com/wooo-li/english-listening-community/releases/download/v3.0.13/CuckooCue-Speaker-Setup-3.0.13-Windows-x64.exe). It includes the player and Python and runs without Docker. To set up a household server, use the Windows desktop installer at the start of this guide.
   **Debian/Ubuntu desktop:** Find the `english-listening-receiver_` packages in the [3.x release](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13). Choose **amd64** for Intel or AMD, or **arm64** for ARM. Double-click the DEB, select Install and enter your desktop administrator password if prompted. Open **CuckooCue Speaker** from Applications.

   The receiver requires glibc 2.38 or newer and a systemd user session.
2. Select **Install receiver only** and **Continue**. Enter your home Music Assistant HTTPS address and choose **Connect to this address**. Its certificate must be trusted by this computer. A loopback address can use HTTP when MA runs on this very computer. Use **Advanced** only for a custom Sendspin port.
3. Sign in to Music Assistant as an administrator. The installer checks the default audio output, pairs the native player and starts it under the desktop user account. At **Speaker ready**, close the installer. On your existing household control page, use **Plan settings → Change device** to select the computer by name.

On Ubuntu 24.04.5, the same speaker returned automatically after sign-in on both amd64 and arm64. [Ubuntu desktop test results](../validation/linux-speaker-installer.md)

Windows uses a per-user login task. Linux uses a systemd user service. Keep the desktop user signed in and the computer awake when you want to listen. Reopen the installer to change the household binding. Replacing MA requires confirmation of the new identity and a fresh authorization.

## Manual installation with Docker Compose

If the wizard has already opened your CuckooCue controls, go to [Sign in and play the first track](#sign-in-and-play-the-first-track).

### Deploy once with web updates on Linux

For a new installation, if the extracted Compose ZIP contains `compose.web-updates.yaml`, run this command in that directory:

```sh
docker compose -f compose.web-updates.yaml up -d
```

On your home network, open `http://your-host:19098`, replacing `your-host` with the Linux server’s address. Connect an existing Music Assistant or download the music service file from the [first-run wizard](#linuxnas-first-run-wizard). On headless Linux, copy that file to the server, run `docker compose -f Music-Assistant.compose.yaml up -d` from its directory, then return to the wizard. Create the household account to open the controls. The updater starts with Docker. When a release is available, sign in, select the footer version and choose **Upgrade to v…**. There is no separate startup task to register.

This is the same file as the NAS web-update option. **Deploying it grants the updater access to the local Docker engine**, including control over other containers and typically administrator-level access to the host. It uses host networking and named Docker volumes. If your existing installation uses `./data/standalone` or a custom port, keep its project and directories and follow [Persistence and upgrades](#persistence-and-upgrades). For a new installation with custom directories, ports or manual upgrades, use `compose.yaml` as described below.

### Prepare the host

Start Docker with Compose on the host. Download and extract the **CuckooCue-Compose** ZIP from the release. Open a terminal in the extracted directory containing `compose.yaml` before running these commands.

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

<a id="connect-music-assistant"></a>

### Connect to Music Assistant or install it on Linux

**If you already use Music Assistant**, use its LAN hostname or IP address and port (usually 8095). The listening container must be able to reach this address. Inside its container, `localhost` points to CuckooCue itself. Existing playlists stream from MA. For uploads across two hosts, mount the same network share on both hosts and point `AUDIO_DIR` and the MA filesystem provider at that share. Creating directories with matching names on the two machines does not share the files.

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
| `ma_url` | MA's address as seen by CuckooCue, for example `http://music.example:8095`. Replace example hostnames with your own. |
| `ma_token` | The access token for that MA server. |
| `provider_id` | The instance ID of the local filesystem provider above. |
| `public_url` | The exact address family members will open, including scheme and port, for example `http://listening.example:19098`. Login checks this origin. |
| `timezone` | The IANA time zone for weekly schedules and midnight rollover. Match your chosen `TZ`. |

Keep `auth_mode` set to `local`, `mqtt` set to `{}`, and the internal port at `8098`. Compose publishes it on host port `19098`. If you change `EL_PORT` in `.env`, update `public_url` to match. Choose the speaker later in the UI.

### Download, check and start

```sh
docker compose config --quiet
docker compose pull listening-service
docker compose run --rm --no-deps listening-service python -m listening --config /data/config.json --check
docker compose up -d listening-service
docker compose ps
curl -fsS http://localhost:19098/health
```

The public GHCR image supports amd64 and arm64. If the download fails, check that the host can reach ghcr.io, then retry the pull. Downloads do not require a GitHub account.

Use your published port in the health check. If you set `EL_BIND_ADDRESS` to a specific LAN address, use that address too. A successful health response includes the application version. If startup fails, run `docker compose logs --tail=80 listening-service`. Check ownership of the bind mounts, file permissions and any unedited placeholder in the JSON. The configuration check validates settings and filesystem access; the playback step below exercises the MA connection.

Once setup is complete, `/health` checks that the scheduler is running and has completed a recent cycle. A brief HTTP 503 during startup can mean the first cycle is still in progress. Retry after a few seconds. If the scheduler exits unexpectedly or a cycle times out, the service restarts and reloads the last saved progress. If the error persists, check the service logs before trying to play again.

For progress jumps or stalls after resuming or changing tracks, choose **Export diagnostics** and [compare player readings and control page response times](observability.md#investigate-a-playback-clock-jump).

For late starts or unexpected progress after a restart, choose **Export diagnostics** in the control page footer. See [how to trace scheduler delays and database recovery](observability.md#investigate-a-late-start-or-a-lost-checkpoint).

## Sign in and play the first track

1. Open the exact `public_url` in a browser. Enter a household username and password (8–128 characters), confirm the password and select **Create account**. Anyone who can reach the new installation can create its one household account first, so complete this step before sharing the address.
2. Open **Library**. Select an existing MA playlist or choose **New playlist**, upload audio files and save. You can also add tracks with **Choose existing audio**.
3. In **My plans**, select **Create plan**, or open **Details → Edit plan** for an existing plan. Choose the playlist and an online output, then **Save plan**. Click **Listen now** and confirm sound at the speaker. If the device is offline, bring it online and click **Retry playback**.
4. Under **Edit plan → Weekly schedule**, switch on the days you want, set the start times and durations, and save. Verify the next session time on the control page.

For repeat counts, receiver setup and daily controls, see the [household user guide](USER_GUIDE.en.md).

## Persistence and upgrades

**If you use 3.x, do not upgrade to 5.x in place.** Keep your original service, volumes and backup. Read the [migration guide](migration.md) and the [5.x installation guide](installation-v5.md).

The following steps apply only within 3.x. Version 3.0.13 shows **View migration guide** for a newer major release.

On control pages that support update checks, select the version in the footer to compare it with the latest stable release and read the upgrade advice. Select **Check for updates now** to refresh the result immediately. [Version information](USER_GUIDE.en.md#check-the-version-and-upgrade-advice)

The Mac ZIP, Windows EXE and Ubuntu/Debian DEB that include the update worker register it during setup. It starts at sign-in on Mac and Windows, and at boot on Ubuntu/Debian. When Docker and the controls are ready, sign in and select the footer version to check for updates. Download and installation begin when you select **Upgrade to v…**. On Windows, Docker Desktop must also be running after sign-in. The published v3.0.6 kits do not register the worker automatically or include the web-update YAML. Use the upgrade steps for your original installation method. The offline preview DMG and manual deployments also follow their original upgrade path.

Wait for playback to finish and back up household data and uploaded audio. Follow the instructions for the original installation method. Afterwards, check the version in the control page footer and open an existing plan to confirm its progress.

- **Windows desktop wizard:** Close any open installer. Sign in with the original Windows user account, open the new EXE and select **Install and open**. The wizard reuses the saved ports and Docker volumes. Continue to use **CuckooCue** in Start afterwards.
- **Ubuntu/Debian desktop wizard:** Install the new DEB with the system installer, then open **CuckooCue Setup** from Applications. The launcher starts the existing project with the new image.
- **Linux Compose ZIP or NAS with web updates** (`compose.web-updates.yaml` or `CuckooCue-NAS-Web-Updates.compose.yaml`): Select the footer version and **Upgrade to v…**. The imported project runs the updater, which manages the listening service in a companion project ending in `-runtime`. To redeploy, reuse the original project name, updater state volume and household data volumes. The state volume records the accepted image. Keep the volumes and manage the imported project instead of redeploying the runtime separately. Music Assistant runs independently.
- **NAS with manual updates:** Edit the original CuckooCue project in the container manager, update its definition with the new `CuckooCue-NAS.compose.yaml` and redeploy. Keep its project name, volumes and separate Music Assistant project. If the manager only offers to create a project, confirm that it can reuse the original data volumes before proceeding.

**Enable web updates for an existing manual Compose installation**

First install a version that includes this feature using your original installation method. On the Docker host, register the command below as a persistent startup task under the original Docker user. Substitute absolute paths to the installation kit and the existing Compose project. This requires a Unix-like host, Python 3.9 or later, Docker Compose, the original `.env` file and the official CuckooCue image.

    python3 /path/to/kit/tools/compose_update_worker.py /path/to/original-compose-project

Once enabled, a signed-in household user can update CuckooCue from the footer. The worker reuses the original data mounts. It keeps the previous settings in `.cuckoocue-updater/before.env` in the project and a database and configuration backup under `pre-upgrade-*` in the private data directory. Use the original installation method for custom images and incompatible data migrations.

**Existing Mac wizard installation:** Download and extract the new Mac wizard, launch it, select the server role and choose **Open or upgrade to** the displayed version. The existing instance supplies your household account, plans, progress and audio directory.

**Existing standard Linux/NAS Compose installation (including v3.0.1):** Extract the new Compose kit to a separate directory. Once playback finishes, run the following from the original installation directory with the same Compose project and environment:

```sh
sh /path/to/new-kit/tools/upgrade-compose.sh
```

The helper pulls and checks the image, saves the old environment file, backs up the configuration and SQLite database in the data directory, and recreates only the listening service. Review custom image overrides separately. Retry later if playback is active or a session starts within five minutes.

The private data mount holds `config.json`, the household account, SQLite learning progress and schedules. The audio mount holds the shared files. Before upgrading, save the private configuration and a consistent SQLite backup, keep the audio directory, and reuse the same mounts and Compose project when recreating the service. Only one running CuckooCue instance may write a given database. See [configuration](configuration.md) and [NAS backup and recovery](deployment-qnap.md).

If you already run the separate `compose.v2-dev.yaml` profile, retain its project name, `EL_V2_DATA_DIR` and port when upgrading it. Starting the standalone example on an occupied port requires choosing a free `EL_PORT`.

## Reset the household password

### From the Docker host

For a manual `compose.yaml` installation, open its original directory and generate a one-time reset code in the same Compose project:

```sh
docker compose exec listening-service python -m listening --reset-password
```

For Linux or NAS web-update installations, find the `listening-service` container in the project ending in `-runtime` with `docker ps`, then run `docker exec -it CONTAINER_NAME python -m listening --reset-password` with that container’s name. In a graphical container manager, you can open its terminal and use the command below.

### From the container terminal

If you already have the CuckooCue container terminal open, run:

```sh
python -m listening --reset-password
```

### Use the reset code

Give the printed code privately to the household member. Open the configured CuckooCue sign-in page, choose **Forgot password?**, then enter the code and the new password twice. Sign in with the existing username and the new password.

The code expires after 15 minutes. Running the command again replaces the earlier code. A successful reset signs out existing sessions and preserves listening plans, progress and playlists.

## Native Mac Server preview (local testing only)

This preview is for maintainers. For stable 5.x packages, follow the [5.x installation guide](installation-v5.md). If your household already has a server, open its controls to avoid duplicate schedules. Use the standard Mac installer if you need to install Music Assistant.

Open **CuckooCue Server** in a dedicated test account. Select or enter an existing Music Assistant address, confirm the new household and choose **Connect** and approve the request in Music Assistant. For a loopback address served by Docker Desktop on this Mac, select the corresponding checkbox so MA can fetch announcements. Access defaults to this Mac. If you select **Allow home Wi-Fi access**, create the household account on the Mac before signing in on a phone.

Choose **Open an existing household** to check a home IP address and port without starting another scheduler. **Use this computer as a speaker** takes you to the speaker downloads. Choose **Create a new household** only for a fresh installation. Select **Start a separate household with new plans and progress.** before choosing **Connect**. This creates its own scheduler. It does not import a 3.x account, music files or speaker bindings. The wizard checks the standard local port. For other ports, enter the address yourself.

![Mac preview with three setup options and a checkbox for a new, separate household](assets/installation/native-mac-en.png)

For native system service previews see the [Linux setup](../validation/native-linux.md) and [Windows setup](../validation/native-windows.md). The opt-in **Online preview** uses a separate signed test feed. It does not change the stable download or default local panel shown below.

**Already using 3.x?** Keep your current installation and data. The native preview creates a separate household. For an isolated copy, follow the [offline migration and recovery notes](../validation/native-handoff.md). Never run two schedulers for the same household.

**Test updates**　Select the version in the footer and look for **Local preview**. **Upgrade to v…** requires a matching signed local build. If playback blocks the update, retry later. The helper backs up the data and checks the new scheduler. It tries to restore the previous build if startup fails. This channel neither checks nor publishes GitHub releases.

![English version panel with a local preview and upgrade button](assets/installation/preview-update-en.png)

The app includes Python. A remote MA requires no Docker on the Mac. Account data, settings and progress live under `~/Library/Application Support/CuckooCue Preview`. The server starts at login. You can close the controls when using a network speaker. Keep the Mac awake. Existing MA audio remains available. Uploads require a verified shared folder. The preview leaves existing installations in place.

Maintainers can install the project dependencies and PyInstaller 6 in a dedicated Python 3.13 environment and run `python tools/build_native_mac.py dist/native`. The locally signed app is for local testing only and has not been notarized for distribution.

## Optional Mac preview package (maintainers)

Install PyInstaller in a Mac build environment. Run these commands from the current checkout on the architecture you intend to distribute. The builder verifies the image version and architecture, includes the image and Python runtime, and applies an ad-hoc signature. Use a fresh output filename for each build.

```sh
docker --context desktop-linux build -t english-listening:mac-preview .
python3 tools/build_mac_dmg.py --image english-listening:mac-preview English-Listening-Mac.dmg
```

Public distribution of this DMG still needs Developer ID signing, Apple notarization and an acceptance test of that downloaded release.

The stable release provides the Mac wizard ZIP described above. For testers who received the separate preview DMG, see the [family trial guide (HTML)](mac-family-trial.en.html) or [PDF](mac-family-trial.en.pdf).

<a id="play-through-the-server-hosts-speakers-22-preview"></a>

## Play through the server host’s speakers

On an Apple-silicon Mac, select **Use this Mac’s speaker for listening** in the installer. The wizard downloads the verified native player and pairs it with Music Assistant. It runs at login and uses the Mac’s audio output. In **Plan settings → Change device**, select **Host speaker (computer name)** and save. Phones see the same host. You can close all control pages. Leave the host awake with the user logged in. Reopen the installer and clear the option to stop using the native player.

For an existing Music Assistant, enable its Sendspin provider. A local Docker Desktop MA needs its native TCP port 8927 published on loopback as well as its web port. A new MA installed by the Mac wizard includes both bindings. Existing MA containers keep their existing port mappings until their owner updates them.

The Mac player connects out to MA and exposes only a private local control socket. For pairing on the same Mac, use the loopback address. For remote pairing, enter the HTTPS address of MA with a trusted certificate matching its hostname. The MA web API carries the pairing credentials. The separate Sendspin connection carries encrypted audio.

The Mac receiver remembers one home MA by its Sendspin public key. It reconnects to that identity automatically. To select a different MA address, reopen the installer on the Mac and expand **Change the receiver’s MA address**. A replacement, including a reinstall at the same address with a new key, requires local confirmation followed by authorization with the new MA. Choose **Keep current binding** to keep the old pairing. Changing the receiver does not move your listening plans.

**Linux and Windows preview.** On the listening server’s physical host, install the appropriate [Sendspin CLI 1.0.1 release](https://github.com/Sendspin/sendspin-cpp-cli/releases/tag/v1.0.1), choose the attached playback device and require pairing. On Linux, choose a sound device accessible to the player’s service account. On Windows x64, use the upstream login task in the interactive user’s session. Point the player at the same Music Assistant using its Sendspin endpoint. With the player running, use the host’s Python 3 from the extracted listening source:

```sh
python3 tools/bind_host_speaker.py --data ./data/standalone --ma-url https://ma.example.org
```

Use the actual host-side listening data directory and trusted MA web address. On Windows use `py -3` in place of `python3`. The helper reads the local player's control socket and verifies MA's playable queue. Refresh the output selector and save your choice. The Linux and Windows hardware paths still need on-device acceptance.

For network speakers, Music Assistant must be able to fetch the six bundled announcement clips from the listening service. If its address differs from the browser address, set `announcement_base_url` in `config.json` to the listening service origin reachable from MA. The Mac wizard’s managed MA uses the private Compose network. A remote MA needs a reachable service address, for example the Mac’s household Wi-Fi address when family access is enabled.

### Release channels

Keep your original 3.x installer. A 5.x preview uses a separate signed feed and cannot replace a household via the stable update button.
