# NAS household migration wizard · Internal preview

[简体中文](nas-migration.zh-CN.md) · [5.x installation](installation-v5.md) · [Rehearsal results](nas-migration-acceptance.md)

Rehearse on an isolated copy only. **Keep 3.x in production.** Switching versions briefly interrupts CuckooCue and anyone sharing its Music Assistant (MA). Pick a quiet time with no playback, uploads, updates or upcoming sessions.

![Review account, plan, history and audio counts before confirming the move](assets/installation/nas-migration-en.png)

## Move a household

1. Select **Start migration**. The wizard checks the services, library and household while CuckooCue stays online.
2. Review the account, plans, history days and file count. Select **Confirm migration**. The wizard stops 3.x, creates a cold backup and a private copy, verifies progress, history and every audio file, switches the MA audio folder, starts 5.x and checks both services. Keep your computer online and the wizard running. Wait before listening or editing.
3. When **CuckooCue 5.x is ready** appears, select **Open CuckooCue** if a control URL is configured. Sign in with your existing account and check your plans and history. An isolated rehearsal without a published address offers **Check again** instead.

## Recover from an interruption

- Closing the browser does not cancel migration. If the wizard exits or loses connectivity, reconnect and reopen it with the same profile. It reads the NAS journal and attempts to undo an incomplete switch. Recovery cannot run while the controller or NAS is offline.
- **3.x was restored automatically** means the original control page and library passed their checks. To undo a completed move before using 5.x, select **Roll back to 3.x** and **Confirm rollback**.
- New progress, history or audio changes, or an uncertain service or mount state, can stop recovery. Keep both copies. Never start both versions or create a new household. Restore connectivity and select **Check again**. Ask the administrator to reconcile any remaining differences.

## Prepare a rehearsal as an administrator

- For a sample household on a Mac or Linux development machine with project dependencies, run `python3 -m tools.nas_migration.preview`. The example simulates service changes without contacting a NAS.
- For a NAS rehearsal run `python3 tools/nas_migration/launcher.py /path/to/private-profile.json`. Use the [example profile](../tools/nas_migration/example.json) to specify the known SSH host, Docker path, both local image IDs and versions, service names, independent MA Compose file and private paths. Use only trusted profiles and images. Use key-based SSH with Docker access. Keep the local URL private. Lab resources must share a test prefix and use an internal network. Never point a rehearsal at live services.
- This preview supports standard local accounts, standalone app containers and external MA. Use an enabled filesystem_local provider, one writable MA Compose file, direct binds at /data and /media/english and root containers for private copies. The wizard saves the original file and changes only that service’s audio source. For supervisor-managed installations list both updater containers (`old_updater` and `new_updater`), all projects and server names, and provision a stopped, independent 5.x supervisor mapped to the migrated folders. Give each updater its own Docker volume at `/state`. Before stopping 3.x, after switching and after rollback, the wizard waits for the active updater to write a new heartbeat to the correct household database. If the 5.x control page opens but the heartbeat stops, the wizard attempts to restore 3.x.
- For a long-form bind such as `source: ${AUDIO_DIR}`, the wizard substitutes the new path only in the MA mount. It leaves `.env` unchanged and refuses a switch if any other part of the resolved Compose project would change.
- Reserve fresh control and root paths under a private parent with room for two copies. The control folder stores the journal and original deployment file. The root contains backup-3x and prod. Only new directories receive private permissions. The wizard tests source access first. If mixed ownership prevents reading the database or configuration, only the temporary offline worker receives additional read access. The source is read-only and the data worker has no Docker socket. Temporary sessions, reset codes and updater heartbeats do not move to 5.x.
- Retain a separate off-device backup, MA data, original images and deployment configuration. The wizard does not back up all MA data or download unreleased images. Use fresh destination and journal folders for another rehearsal.
