# Moving from CuckooCue 3.x to 5.x

**Keep using 3.x if you need your existing account, plans and listening progress.** A fresh 5.x installation does not import your data automatically. You can close the version panel when it says “CuckooCue v5.0.0 is available”. Your schedules will keep running.

[简体中文](migration.zh-CN.md) · [3.x installation and upgrades](installation.md#persistence-and-upgrades)

## Find your installation

- **Windows, Mac or Linux desktop** — The v5.0.0 server installer creates a separate household. Keep the 3.x service and its Docker data. To control playback from a new computer, open the existing control page.
- **NAS or Docker Compose** — Importing a 5.x YAML or extracting the ZIP does not migrate a household. The [NAS migration wizard](nas-migration.md) is for administrators rehearsing on isolated copies only. If port 19098 is in use, do not deploy another default instance on that host.
- **Starting over by choice** — Keep a backup and stop the old schedules first. Follow the [5.x installation guide](installation-v5.md) to create a separate household. Playlists may still appear through a shared Music Assistant even when accounts, plans and history have not transferred.

## Which action should I choose?

- **Upgrade to v3.…** updates your current 3.x installation. Wait for playback to finish and back up your data first.
- **View migration guide** on v3.0.13 opens the guide bundled with that release. Follow its link to the release notes and look for **3.x data migration**. It leaves your installation, playback and data unchanged.
- If an older version offers “Upgrade to v5.…”, skip that button. Use the [v3.0.13 installation kit](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13) for your [original installation method](installation.md#persistence-and-upgrades). If you already clicked the button, check the footer version and your plans. You can keep using 3.x if your data is intact.

## Preparing the move

1. Check the [release notes](https://github.com/wooo-li/english-listening-community/releases) for **3.x data migration** instructions specific to your installation. If only fresh installation steps are available, keep the original service running until a supported procedure is available.
2. Record the version, installation directory and audio location. Note the track, position and repeat count of a plan for comparison. For Docker, record the project name, household volumes and updater state volume too.
3. Pick a time with no playback, uploads or imminent sessions. Follow the instructions for your platform to stop the old service and updater. Back up household data, configuration, uploaded audio and the relevant Music Assistant settings and library. Verify that you can restore the backup. Copying a running database file alone can miss recent changes.
4. Follow the published migration procedure on a separate copy. Never point 5.x directly at the 3.x directory or volumes. Keep only one scheduler in control of a speaker.
5. Before enabling schedules, verify your original sign-in, playlists, audio, plans, times, track position and listening history. If setup unexpectedly asks you to create an account or shows an empty plan list, stop and check the data location.

For rollback, stop the new service and updater first. If you have listened or uploaded anything since the move, keep both copies and reconcile changes before restoring older data. To [ask for help](https://github.com/wooo-li/english-listening-community/issues/new), include your platform, installation method and version. Keep passwords, tokens and household databases private.
