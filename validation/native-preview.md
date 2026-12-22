# Phase 5 native preview acceptance

Mac arm64, local fixtures only. This branch does not publish a native release, provision a production signing key or change the default Compose image. No physical playback was requested.

## Deployment boundaries

- `python -m listening --deployment native --config /path/to/config.json` selects the native layout. Default data and audio are next to the configuration. Run `--check` before serving. The container CLI stays the default. A second process cannot acquire the same server lock. The lock survives an internal scheduler restart.
- A separate Music Assistant 2.10.9 supplied the test catalog. The server authenticated and reconnected. From inside MA, all six announcement files matched their expected content. No physical outputs were online. Player commands, pause, resume and stop use a fake queue and clock in regression tests. No sound was played.
- The MA local filesystem provider recognized a probe in the shared folder and rejected a mismatched folder. Repeated lookup returned the same imported track. Uploads stay disabled until the mapping is verified. An external provider must independently point to the intended audio location after migration.
- The Finder build ran with its bundled Python, an existing MA and a separate login job. Restarting the temporary job preserved the account, version and MA connection. The two wizard languages and preview update panels were checked in Chrome. This was a development Mac with Docker Desktop hosting test MA. A clean Mac without Docker, physical logout/login, sleep/wake, a phone over Wi-Fi and real speaker output still need device acceptance.

## Offline update exercise

Use disposable builds and a private test directory. Keep the test signing key outside the application and repository. Build twice with `tools/build_native_mac.py`, passing the same RSA public PEM to `--public-key` and using `--version 5.0.0.dev1` and `--version 5.0.0` in different output directories. Without a trust anchor the packaged preview does not accept updates. A plain native source launch does not use the Compose worker.

Place the second executable in the test installation's `updates/CuckooCue Server`. The neighboring `manifest.json` contains `version`, `identity` (the exact output of the executable's `--identity` without the newline) and `sha256` (lowercase hexadecimal digest of the executable). Sign the exact JSON bytes with RSA/SHA-256 and store the detached signature in `manifest.sig`. Neither key nor signed fixtures ship with the project.

In the authenticated controls, inspect the version panel and click the update button. The preview helper verifies the job, attempt, lease, signature, platform, compatibility and actual binary. A matching scheduler acknowledgement and verified backup precede the handoff. The previous slot stays authoritative until the candidate reports a healthy scheduler, correct installation and expected version. Losing power before acceptance leaves the previous slot selected. A failed restore leaves the job in `needs_help` for inspection. Keep the original application, data, pre-upgrade backup and build slots.

Observed both paths with temporary login jobs. A signed fault fixture reported the expected identity but exited on startup. The job reached `rolled_back` and the previous version survived a restart. A valid preview reached `done` and reopened on the target version. The account and MA connection worked in both cases. The test numbers are independent of public GitHub tags.

## Reversible Mac handoff

This is a maintainer rehearsal API for isolated copies. It is not invoked by the existing installer. Use an external MA and a separate Mac project directory with one listening container. Keep the old installer closed. Do not point a rehearsal at a running household. Managed MA, speaker-only installations, unknown login jobs, other mounts, outstanding imports, active playback, pending upgrades and imminent schedules are outside this migration path.

1. With the repository and `tools` on Python's module search path, call `native_migration.migrate(old, dest, docker_ma=True)` with absolute Path objects. Set the flag only for an MA running in Docker Desktop on the Mac. Use a new destination outside the old installation. The tool checks the local Docker context, project labels, bind mounts, jobs and storage. It records the original restart policy, parks the project's two recognized login jobs if present and stops the old server. Keep the adjacent handoff journal.
2. The original files stay in place. The preview receives a SQLite backup, translated configuration, account, history, media copy and speaker binding. Old browser sessions, password reset grants and worker acknowledgements are discarded. Verify the copied media and state fingerprints before starting. Copy the packaged executable to `dest/CuckooCue Server` as the normal launcher does. Run it with `--serve` and the destination path under a temporary login job. Do not restart the old installation.
3. Verify the same account, control port, MA and plans. Stop and unload the preview before calling `native_migration.rollback(old, dest)`. A clean rollback retires the preview configuration, restores the old restart policy and reloads matching login jobs. If progress, history, account, media or binding changed, keep both copies and reconcile offline. The tool refuses automatic merging. After an interrupted handoff, compare the journal, actual project, parked jobs and both databases before enabling exactly one scheduler.

Observed the v3.0.9 arm64 image, then the native preview, then the restored v3.0.9 image. Two temporary no-op login jobs were parked and restored with the project. All three logins returned three plans. An isolated Compose rebuild using the current source over the cached v3.0.9 runtime reported 3.0.10, retained the same account and preserved the seven-second fixture offset. This checks source compatibility, not a registry release. A clock-controlled test started Plan 3 exactly once over two ticks, then blocked rollback when the plan advanced.

## Before public rollout

Keep the native channel local. Choose a production signing policy and verify how installed 3.x clients handle a future public latest tag before sharing 5.x updates. Complete clean-device checks, provide a recovery workflow for changed copies, and review Windows and Linux launchers separately. Stable installation and NAS release paths are unchanged.

## Shared native bootstrap

The 5.x preview uses build metadata for the running version. Finder still starts the Mac login job. The wizard exchanges a short-lived Music Assistant session for a dedicated token. A failed connection can be retried without replacing a configured household. An administrator can use the packaged executable with `--inspect <installation directory>` while the web service is unavailable to see the installation fingerprint, active slot, update phase and backup directory. Do not replace the database during inspection. No private token is included.

The public 3.x READMEs, household guides and installation screenshots describe the stable installer. Its screens and labels are unchanged.
