# Upgrading from 5.0 to 5.1

[简体中文](upgrade-from-5.0.zh-CN.md) · [Windows](#windows) · [Mac](#mac) · [Linux](#linux) · [NAS](#nas) · [Docker Compose](#docker-compose)

**If you started with 5.0.x, you may still have one step left even if the page shows 5.1.** A web update can replace the server while leaving the original launcher in place. The installer needs to update that launcher once on the computer or NAS running CuckooCue. Future web updates can then update the server and updater together.

Skip these steps for a fresh 5.1 native or web-update installation. Family members using only a browser or a speaker app have nothing to install. For 3.x, see the [migration guide](migration.md).

## Check first

Select the version at the bottom left of the control page. If **Installed version** and **Updater** show the same 5.1 version, you are done. Give the updater a moment to start. If that row is missing, first check that the updater is online.

![Completed setup showing v5.1.0 for both the server and updater](assets/installation/launcher-ready-en.png)

**Before you start**, wait for playback to finish and leave time before the next scheduled session. Note the control page address, account and playback position. Back up the [household data directory](installation-v5.md#first-installation), audio and Music Assistant settings. Keep the existing installation and data in place. The reminder screenshots below show the new interface. The original v5.1.0 release does not show “One step left”.

## Windows

First [check the versions and back up your data](#check-first). Wait for playback to finish.

1. On the original PC, open the [Windows download page](https://wooo-li.github.io/english-listening-community/install/) and choose **Download server EXE**. Skip the speaker installer.
2. Double-click the EXE, verify its source, approve the administrator prompt and keep the original installation location. You can skip the web update.
3. Open **CuckooCue Server** from Start and sign in with the same account. Follow the final checks below.

![Windows reminder with a link to installation steps on the original PC](assets/installation/launcher-windows-en.png)

## Mac

First [check the versions and back up your data](#check-first). Wait for playback to finish.

1. Sign in to the original Apple silicon Mac with the account used to install CuckooCue. Choose **Download server DMG** on the [Mac download page](https://wooo-li.github.io/english-listening-community/install/mac.html).
2. Open the DMG, copy **CuckooCue Server** to Applications, replace the old app and open it. Keep system protections enabled. If macOS blocks the app, stop and verify its source.
3. The assistant backs up settings and the database before restarting the service. If listening is active or about to start, wait for the session to finish and choose **Retry**. Reopen the original control page.

## Linux

First [check the versions and back up your data](#check-first). Wait for playback to finish.

For Docker installations, go to [Docker Compose](#docker-compose).

1. On the original Ubuntu 24.04 host, open the [Linux download page](https://wooo-li.github.io/english-listening-community/install/linux.html). Choose **Download server DEB** for Intel or AMD (amd64) or ARM (arm64).
2. Open the DEB in the software installer, choose to upgrade and approve the administrator prompt. Keep `/var/lib/cuckoocue-server`. On a headless host, run `sudo apt install ./cuckoocue-server_5.1.0_amd64.deb` from the download directory, substituting the actual filename for your version and processor.
3. Open **CuckooCue Server** or your original control page and check that the service started automatically.

## NAS

First [check the versions and back up your data](#check-first). Wait for playback to finish.

Use this procedure for a standard installation originally deployed with the **web-update YAML**. Keep manual and custom installations on their original update path. If unsure, ask the person who set up the NAS to check.

1. Select the footer version and **Check for updates now**. If still on 5.0, finish the web update first. Note the full installed version.
2. Find that exact version on the [releases page](https://github.com/wooo-li/english-listening-community/releases) and download `CuckooCue-NAS-Web-Updates.compose.yaml` from its assets. If the server now shows 5.1.0, use the [v5.1.0 web-update YAML](https://github.com/wooo-li/english-listening-community/releases/download/v5.1.0/CuckooCue-NAS-Web-Updates.compose.yaml).
3. In the container manager, open the existing project. The running server image must match the version and `@sha256` digest in `CC_INITIAL_IMAGE` in the YAML. The updater image and local image ID are different values. Stop if you cannot verify a match.
4. **Update the existing project** with the new YAML. Keep the same project name, both existing volumes ending in `_v5_data` and `_v5_updates`, and the existing audio and pairing mounts. Leave volume deletion unchecked. The web-update kit allows the updater to manage Docker on the host.
5. Redeploy, wait for startup and reopen the original control page.

![NAS reminder to keep the project name and volumes when redeploying](assets/installation/launcher-container-en.png)

## Docker Compose

If you used `compose.web-updates.yaml`, [check the versions and back up your data](#check-first), then complete the first three [NAS](#nas) steps. Download the matching **Compose ZIP** and extract it into a separate folder. Use its `compose.web-updates.yaml` with the original project name and both existing volumes. In the folder containing the extracted file, replace `YOUR_PROJECT` with the original project name before running this command.

```sh
docker compose -p YOUR_PROJECT -f compose.web-updates.yaml up -d
```

If you used `compose.yaml`, a manual YAML or a custom update script, continue with your existing deployment method. Do not start a second web-update installation.

## Final checks

- Sign in with your original account. Check playlists, plans, track position and listening history. If asked to create a new household, stop and check the account, data path or volume mounts.
- Select the footer version. **Updater** should match **Installed version**. If “One step left” remains, check that you updated the computer running the service and reload the control page.
- A v5.0.0 native installation may show **Update verification failed** because it expects an older notice format. Keep your data and follow the Windows, Mac or Linux instructions above. You can proceed without a successful web update.
- If installation fails, keep the original data and backups. See [recovery instructions](installation-v5.md#stop-or-uninstall). Save a separate copy first if the new service has written data.
