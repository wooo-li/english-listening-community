# Install CuckooCue 5.x

**English** · [简体中文](installation-v5.zh-CN.md)

Check the version on the [download page](https://wooo-li.github.io/english-listening-community/install/). Use this guide for 5.x packages only. If the page still offers 3.x, follow the [3.x guide](installation.md). Internal testers should use the separate build supplied by the maintainer and a test household.

**Already running 3.x?** Keep opening the original controls. Even if they offer 5.0, do not select Upgrade. There is no in-place upgrade. Version 5 does not import your account, plans, progress or audio. Keep the original service and a complete backup. Never share data directories, volumes, project names or ports. Avoid scheduling the same speaker from two households.

Read [Moving from 3.x to 5.x](migration.md) first. The NAS migration wizard is for administrator rehearsals on isolated copies only.

## First installation

Choose one server for the household. [Set up Music Assistant](https://www.music-assistant.io/installation/) or use your existing server and check that you can open its web interface to authorize the connection. Native servers need no Docker and do not install Music Assistant. Family members can control playback in a browser. After signing in on a phone, [add CuckooCue to the Home Screen](USER_GUIDE.en.md#add-to-your-phones-home-screen).

| System | Installation | Startup and data |
| --- | --- | --- |
| Apple silicon Mac | Open the DMG, copy CuckooCue Server to Applications and open it. | At user login. Keep `~/Library/Application Support/CuckooCue Server`. |
| Windows x64 | Run the server EXE with administrator approval. Open CuckooCue Server from Start. | At boot. Keep `%ProgramData%\CuckooCue Server`. |
| Ubuntu 24.04 amd64 or arm64 | Install the server DEB for your processor. Open CuckooCue Server. | At boot. Keep `/var/lib/cuckoocue-server`. |
| NAS or other Docker host | Follow [Container setup](#container-setup). | Keep the original project and volumes. |

Check version, architecture and SHA-256 against `CuckooCue-release.json` before opening an installer. Windows may show an unknown publisher and macOS may block an unnotarized app. Keep system protections enabled and stop if the source or identity is unexpected. Operating system publisher checks are separate from update signatures.

1. For an existing household, select **Open an existing household**, enter the control page’s home network address and port, then choose **Check and open**. On headless Ubuntu, run `sudo /usr/lib/cuckoocue-server/address` and forward that port over SSH to the same local port. Keep the setup link private.
2. For a new installation, select **Create a new household** and choose or enter the Music Assistant address. Select **Allow home Wi-Fi access** for phone access or for Music Assistant on another device. If you run Music Assistant in Docker Desktop on this computer, check the corresponding box. Check **Start a separate household with new plans and progress.** Choose **Connect** and authorize in Music Assistant.
3. Create your household account. With home Wi-Fi access enabled, share the server’s LAN address and the actual control port. Keep the setup link private. The address `127.0.0.1` works only on the server. Reopen the same shortcut and check your account, playlists and plans. If prompted to create another account, check the service and data path first.

![Mac server setup with an existing household option and a Music Assistant connection for a new household](assets/installation/server-v5-en.png)

**Continuous playback in 5.2.** The Mac, Windows and Linux installers, web updates and official Docker images include FFmpeg and FFprobe. The server checks them silently at startup. Existing NAS and Docker installations pick up the feature when the Server image is updated. Keep the existing project and data volumes. No YAML changes or extra downloads are needed. These tools are required. If the startup check fails during a web update, the previous version stays active or restarts. For a failed fresh installation, check the container log and download the official image again. Keep your data volumes. Speaker-only computers need no extra tools.

## Use a computer as a speaker

If you already have a household server, install only the speaker package on the computer you want to hear. The Mac server DMG does not include a standalone speaker installer.

1. On Windows x64, open the speaker EXE. On Ubuntu desktop, install the `english-listening-receiver` DEB for Intel or AMD (amd64) or ARM (arm64), then open **CuckooCue Speaker**.
2. Select **Install receiver only**, then **Continue**. Choose your home Music Assistant and select **Connect**, or enter its address and select **Connect to this address**. Pairing across computers requires an HTTPS address with a certificate trusted by the speaker computer. Authorize in Music Assistant.
3. In the plan, select **Refresh** beside **Output device** and choose this computer. The receiver reconnects when the same user signs in. Keep the computer awake and signed in during scheduled playback. See the [household guide](USER_GUIDE.en.md).

**For a TV connected to Windows**, install the updated speaker package on the playback PC and select the TV as the default output in Windows sound settings. The receiver requests that the display stay awake during HDMI or DisplayPort playback. You can keep your normal power plan. Updating the household server alone does not update the separate speaker package.

## Container setup

Use a fresh project on a trusted home network. Import `CuckooCue-NAS-Web-Updates.compose.yaml` on a NAS. On Linux, extract the server Compose ZIP and follow `START.txt` to run `docker compose -f compose.web-updates.yaml up -d`. Both grant the updater control of the host Docker engine. For manual management use the release attachment `CuckooCue-NAS.compose.yaml` or the ZIP’s `compose.yaml`.

For first-run setup, open `http://SERVER-LAN-IP:19098` in a browser. Check for an existing installation if the port is occupied. For web updates keep the project name and volumes ending in `_v5_data` and `_v5_updates`. The NAS wizard also uses `cuckoocue-v5-wizard-audio` and `cuckoocue-v5-wizard-pairing`. Never create or remove the hidden ownership marker yourself.

New container configurations check the service every two minutes once it is ready. Docker Engine 25 and later check more frequently during startup. On a managed NAS, the updated worker saves the new interval for the next normal Server container recreation. Existing installations on older engines may keep their previous interval. For manually managed Compose projects, update the deployment file to adopt the new interval. Listening schedules and update requests run independently of this check.

### Manual setup with the Compose ZIP

Use the ZIP’s `compose.yaml` for custom paths or ports. Configure it before startup and leave the web update variant stopped.

1. In a fresh extraction directory, copy `.env.example` to `.env`. Create `./data/v5` and `./audio` and copy `app-config.example.json` to `./data/v5/config.json`. Adjust the paths if you change `DATA_DIR` or `AUDIO_DIR`.
2. Set `PUID` and `PGID` in `.env`. Give the service user read and write access to both directories and keep the data directory and configuration private to that user. Point the local filesystem provider in Music Assistant at the same audio folder.
3. In `config.json`, set `ma_url`, the private `ma_token`, the provider instance ID (`provider_id`), `timezone` and `public_url`. Use the server’s LAN address and `EL_PORT` (default 19098) for the public URL. Keep the internal port 8098 and the container paths `/data` and `/media/english`.
4. Run `docker compose -f compose.yaml up -d` in the extraction directory. Open `public_url` and create the household account.

## Updates and recovery

**Updating from 5.1.2.** If paired web updates are enabled, wait for playback to finish, back up household data and audio, then update to 5.1.3 in the version panel. The existing download location still serves this transition. Subsequent updates keep signed notices on the GitHub update branch and fetch programs from GitHub Releases. Leave the .bin files to the updater. NAS Server images still come from GHCR. Native Server 5.2 checks both audio tools before switching. If the new service fails its startup check, the previous version restarts.

**Started with 5.0.x?** Follow [Upgrading from 5.0 to 5.1](upgrade-from-5.0.md) for the one-time steps on your platform.

**Paired updates from 5.1.** A new native installation or the NAS web update kit includes a fixed launcher. It checks the signed Server and Updater together, backs up the database and settings before switching and tries the previous pair if startup fails. Both must pass checks. An interruption before acceptance selects the old pair on restart. If both fail, keep the backup and seek repair. Audio needs its own backup. The launcher, Music Assistant, standalone speakers and custom Compose workers are separate.

**Existing 5.0 launcher.** Updating only the server leaves the original launcher in place. For native systems, run the new installer once on the same machine with the original data.

On Mac, wait for listening to finish, open the new DMG and double-click **CuckooCue Server**. The installer backs up the database and settings, briefly restarts the service and checks both the Server and Updater versions. If it says “Listening is active or about to start”, choose **Retry** after listening finishes. If startup fails, the installer tries to restore the previous launcher. Back up audio separately.

On a standard NAS web installation, first finish the ordinary web update to the same version as the new YAML. Verify the image digest matches, then redeploy the web YAML under the same project with both existing volumes. Do not change image pins or delete volumes. If the versions or mounts differ, stop and check before replacing the launcher. A manual YAML installation stays manual.

Choose the footer version, then **Check for updates now**. Native servers check signed offers and containers check releases within the same major version. Back up your data and audio and wait for playback to finish before confirming an upgrade. Update standalone speakers separately.

**Native servers on Mac, Windows and Linux** use one signed update notice per platform and version starting with v5.0.1. These notices have no expiry date. After a long time offline, reconnect and check for updates. The server still verifies the signature and the downloaded program.

**If you installed the v5.0.0 native server**, it still expects seven-day notices. When its notice expires or the feed switches formats, the controls may show **Update verification failed**. Playback and plans keep working. Keep your installation, back up your data and get the installer for your system from the [download page](https://wooo-li.github.io/english-listening-community/install/) and run it on the same machine. NAS and other Docker installations are unaffected.

If a container shows **You’re using a prerelease**, you can keep listening and check again after the first stable 5.x release. If you see **Installation files are not ready**, keep the current version and try again later.

On a stable native installation, **Update withdrawn** means the publisher has stopped offering that version. Keep listening on the installed version. Choose **Check for updates now** later to look for a replacement. A withdrawn update does not automatically uninstall an existing version.

If the version panel offers an upgrade, its guide opens this section for the proposed version. Check your installation type and backup before proceeding.

Internal candidates accept locally staged, [signed updates](../validation/native-feed.md) from the same candidate channel. There is no public update feed for them. Do not use a 3.x installer or a stable update bundle to replace a candidate.

### Update connectivity

No proxy setup is needed if the server can reach the update sites. Each download step gets up to three attempts for timeouts, dropped connections and temporary outages. For proxy authentication or certificate errors, check credentials, the clock and trusted certificates. Keep verification enabled. Stop if the signature or file check fails.

- **Release list, ZIP, signed notice or update files.** Check GitHub and download access from the device running the service. A phone browser may use a different connection.
- **Docker image.** Check access to GHCR from the Docker engine. The engine and the updater inside a container have separate proxy settings.
- **Optional proxy.** Native services use `CC_UPDATE_PROXY` or `HTTPS_PROXY` in their service environment, or a static system proxy visible to their account. HTTP proxies tunneling HTTPS with CONNECT and `NO_PROXY` exclusions are supported. Browser-only settings, PAC and SOCKS are outside this path.
- **NAS and Compose.** New deployment files pass the update proxy and exclusions from the Compose environment. If needed, set `CC_UPDATE_PROXY=http://proxy.example:7890` in your existing project environment, replacing the example with a proxy reachable from the container. Keep passwords out of shared YAML. Keep the original project, mounts and volumes. Back up before redeploying and avoid active listening. Proxy selection applies only to updates, leaving local playback unchanged.

Each component needs the new code before it can use these features. If an older updater cannot connect, restore connectivity or [download the installer](https://wooo-li.github.io/english-listening-community/install/) and follow the original installation method. Keep the existing data and household.

## Stop or uninstall

To take a break from scheduled playback, use **Pause plan** in the plan details. Before uninstalling, wait for playback and uploads to finish, stop the service and privately back up the complete data directory, audio and Music Assistant configuration. Keep hidden files, permissions and the matching installer.

| Installation | How to stop or remove it |
| --- | --- |
| Mac | As the signed-in user, run `launchctl bootout gui/$(id -u)/org.cuckoocue.server` in Terminal. Move `~/Library/LaunchAgents/org.cuckoocue.server.plist` to your backup directory, then remove CuckooCue Server from Applications. Removing the app alone can leave the login service active. |
| Windows | Stop `CuckooCueServer` in Services. After backing up, uninstall **CuckooCue Server** under Settings → Apps → Installed apps. |
| Ubuntu | Stop `cuckoocue-server.service`, back up the data and remove `cuckoocue-server` in the software manager. |
| NAS or Compose | Stop the updater first, then the listening service. With web updates, the listening service runs in the project ending in `-v5-runtime`. Keep all volumes, mounted directories and project names. Leave any option to delete volumes unchecked. |
| Speaker only | On Windows, disable and end the `English Listening Receiver …` task pointing to this user’s receiver in Task Scheduler. To uninstall, back up pairing data, then remove that task and the two subfolders `%LOCALAPPDATA%\english-listening\receiver` and `%LOCALAPPDATA%\CuckooCue\SpeakerSetup`. On Ubuntu, run `systemctl --user disable --now english-listening-receiver.service` as the signed-in user before removing `english-listening-receiver`. |

For recovery, stop the service and save the current directory separately. Restore the matching program and full backup under the original account on the same machine. Windows and Ubuntu installers stop if data exists without the original service program. Keep that data intact. Check sign-in, plans, position and history before resuming schedules.
