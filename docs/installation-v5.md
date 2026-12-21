# Install CuckooCue 5.x

**English** · [简体中文](installation-v5.zh-CN.md)

Check the version on the [download page](https://wooo-li.github.io/english-listening-community/install/). Use this guide for 5.x packages only. If the page still offers 3.x, follow the [3.x guide](installation.md). Internal testers should use the separate build supplied by the maintainer and a test household.

**Already running 3.x?** Keep opening the original controls. Even if they offer 5.0, do not select Upgrade. There is no in-place upgrade. Version 5 does not import your account, plans, progress or audio. Keep the original service and a complete backup. Never share data directories, volumes, project names or ports. Avoid scheduling the same speaker from two households.

Administrators can [rehearse automatic NAS migration and rollback on an isolated copy](nas-migration.md). Keep the current 3.x service in production.

## First installation

Choose one server for the household. Set up Music Assistant first and check that you can open its web interface to authorize the connection. Native servers need no Docker and do not install Music Assistant. Family members can control playback in a browser.

| System | Installation | Startup and data |
| --- | --- | --- |
| Apple silicon Mac | Open the DMG, copy CuckooCue Server to Applications and open it. | At user login. Keep `~/Library/Application Support/CuckooCue Server`. |
| Windows x64 | Run the server EXE with administrator approval. Open CuckooCue Server from Start. | At boot. Keep `%ProgramData%\CuckooCue Server`. |
| Ubuntu 24.04 amd64 or arm64 | Install the server DEB for your processor. Open CuckooCue Server. | At boot. Keep `/var/lib/cuckoocue-server`. |
| NAS or other Docker host | Follow [Container setup](#container-setup). | Keep the original project and volumes. |

Check version, architecture and SHA-256 against `CuckooCue-release.json` before opening an installer. Windows may show an unknown publisher and macOS may block an unnotarized app. Keep system protections enabled and stop if the source or identity is unexpected. Operating system publisher checks are separate from update signatures.

1. For an existing household, select **Open an existing household**, enter the control page’s home network address and port, then choose **Check and open**. On headless Ubuntu, run `sudo /usr/lib/cuckoocue-server/address` and forward that port over SSH to the same local port. Keep the setup link private.
2. For a new installation, select **Create a new household** and choose or enter the Music Assistant address. Select **Allow home Wi-Fi access** for phone access. Check **Start a separate household with new plans and progress.** Choose **Connect** and authorize in Music Assistant.
3. Create your household account before sharing the control page. Reopen the same shortcut and check your account, playlists and plans. If prompted to create another account, check the service and data path first.

![Mac server setup with an existing household option and a Music Assistant connection for a new household](assets/installation/server-v5-en.png)

For audio output only, choose **Use this computer as a speaker** on Windows or Linux. Select the speaker package for your processor and connect to the same Music Assistant. This adds no scheduler. The Mac server DMG does not include a standalone speaker installer. See the [household guide](USER_GUIDE.en.md) for playback.

## Container setup

Use a fresh project on a trusted home network. Import `CuckooCue-NAS-Web-Updates.compose.yaml` on a NAS. On Linux, extract the server Compose ZIP and follow `START.txt` to run `docker compose -f compose.web-updates.yaml up -d`. Both grant the updater control of the host Docker engine. For manual management use the release attachment `CuckooCue-NAS.compose.yaml` or the ZIP’s `compose.yaml`.

Open port 19098 on the host to complete first-run setup. For web updates keep the project name and volumes ending in `_v5_data` and `_v5_updates`. Standalone manual Compose defaults to `./data/v5`. Never create or remove the hidden ownership marker yourself.

## Updates and recovery

Choose the footer version, then **Check for updates now**. Native servers check signed offers and containers check releases within the same major version. Back up your data and audio and wait for playback to finish before confirming an upgrade. Update standalone speakers separately.

If a container shows **You’re using a prerelease**, you can keep listening and check again after the first stable 5.x release. If you see **Installation files are not ready**, keep the current version and try again later.

On a stable native installation, **Update withdrawn** means the publisher has stopped offering that version. Keep listening on the installed version. Choose **Check for updates now** later to look for a replacement. A withdrawn update does not automatically uninstall an existing version.

If the version panel offers an upgrade, its guide opens this section for the proposed version. Check your installation type and backup before proceeding.

Internal candidates accept locally staged, [signed updates](../validation/native-feed.md) from the same candidate channel. There is no public update feed for them. Do not use a 3.x installer or a stable update bundle to replace a candidate.

Before removing the app or testing an update, stop its service, copy the entire private directory including hidden files and permissions, and keep the matching installer and receipt. Keep backups private. To retire a trial, disable its login item or stop the service, then remove only the trial app or package. Keep its data. To recover, stop the service, preserve the failed directory separately, restore the matching build and its complete backup on the same host under the same identity, then check login, plans and position. Never merge two data directories.
