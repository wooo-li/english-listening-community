# CuckooCue 5.x installation for internal testing

**English** · [简体中文](installation-v5.zh-CN.md)

Keep existing households on [3.x](installation.md). The public download buttons still serve that line. There is no public 5.x release or supported in-place migration. Use a separate test machine or user, a test Music Assistant and an empty directory. Never point a second scheduler at the family speakers.

## Set up a new household

Obtain the internal build and its receipt from the maintainer. Match the version, architecture and SHA-256 before opening the package. The update key verifies updates only. Windows may show an unknown publisher and macOS may block an unnotarized app. Stop if the source or identity is unexpected. Keep system protections enabled.

| Host | Open | Startup and private RC data |
| --- | --- | --- |
| Apple silicon Mac | Open the DMG and launch CuckooCue Server. | At user login. Keep the same user and its `~/Library/Application Support/CuckooCue Server RC` folder. |
| Windows x64 | Run the EXE with administrator approval, then open CuckooCue Server RC from Start. | The service starts at boot. Data lives in `%ProgramData%\CuckooCue Server RC`. |
| Ubuntu 24.04 amd64 or arm64 | Install the matching DEB, then open CuckooCue Server RC. | The service starts at boot. Data lives in `/var/lib/cuckoocue-server-rc`. |

1. Approve access to the local setup link if prompted. Keep the link private. On a headless Ubuntu host, run `sudo /usr/lib/cuckoocue-server-rc/address` and forward that port over SSH to the same local port.
2. Select your test Music Assistant or enter its address, choose **Connect**, authorize in Music Assistant and create a household account. Native packages need an existing Music Assistant. They do not install Docker or a speaker.
3. Reopen the same shortcut and check your account and playlists. A new setup prompt after setup is a reason to check the service and data path before continuing.

## Updates and recovery

On a stable native installation, **Update withdrawn** means the publisher has stopped offering that version. Keep listening on the installed version. Choose **Check for updates now** later to look for a replacement. A withdrawn update does not automatically uninstall an existing version.

If the version panel offers an upgrade, its guide opens this section for the proposed version. Check your installation type and backup before proceeding.

Internal candidates accept locally staged, [signed updates](../validation/native-feed.md) from the same candidate channel. There is no public update feed for them. Do not use a 3.x installer or a stable update bundle to replace a candidate.

Before removing the app or testing an update, stop its service, copy the entire private directory including hidden files and permissions, and keep the matching installer and receipt. Keep backups private. To retire a trial, disable its login item or stop the service, then remove only the trial app or package. Keep its data. To recover, stop the service, preserve the failed directory separately, restore the matching build and its complete backup on the same host under the same identity, then check login, plans and position. Never merge two data directories.

## Containers

Compose and NAS are separate packaging rehearsals. The native RC does not supply a deployable NAS file. Use only an isolated test engine, a new project, unused ports and fresh storage. Keep the 5.x volume names or the manual `./data/v5` directory including its hidden ownership marker. Never reuse a 3.x volume, force a marker or run a 5.x script in an old project. Manual upgrades require a running, identifiable server and a matching major version. If rejected, keep the original project intact and check the running version and target image.
