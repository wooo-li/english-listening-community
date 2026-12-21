# NAS migration rehearsal results

[简体中文](nas-migration-acceptance.zh-CN.md) · [Migration wizard](nas-migration.md)

On 2026-12-21 we ran six trials on isolated copies of a 3.0.13 household. We used a separate Music Assistant (MA) 2.10.9 instance with test credentials on an internal network. Local builds from `65319d5` used the 3.0.13 runtime dependencies. The standalone trials used a 5.0.0rc1 build and the managed trials used a build numbered 5.0.0. Neither build was published.

| Trial | Observed result |
| --- | --- |
| Switch and request rollback before any edits | The configured control page and local audio provider were available on 5.x. Rollback restored the original MA mount and 3.x service. |
| Terminate the wizard after switching the MA mount | Reopening the same profile recovered the journal at `switching` and restored 3.x automatically. |
| Inject a failed check after 5.x started | The wizard stopped 5.x and restored MA and 3.x without another click. |
| Different owners for the directory and database | We confirmed migration in Chinese and rollback in English. The original directory and files retained their owners and modes, 0700 and 0600 respectively. |
| Transfer control between real updaters | The 5.x supervisor created the app. Restarting only that supervisor recreated the app with the same image. The heartbeat advanced after each start and after manual rollback. |
| Stop only the 5.x update worker during verification | The control page and supervisor stayed up. The wizard detected the stale heartbeat after about 41 seconds and completed automatic recovery about 90 seconds after the fault. The original 3.x updater container, state volume, pinned version and deployment configuration matched the baseline. |

Both supervisors controlled their own test projects through Docker. Each required a separate writable Docker volume at `/state`. An initial bind directory with incompatible ownership prevented lock creation. During verification the wizard reads `upgrade:worker` from the expected database and waits for a write after the check began. A cached timestamp cannot establish takeover.

## Data checks and limits

We compared the original test household, cold backup and retired 5.x copy against the frozen snapshot. Account records and password verifiers, active and archived plans, positions, repeats, drafts, daily state and history matched. We checked every audio file by relative path, byte count and SHA-256. The original MA deployment file was restored byte for byte. Temporary sessions and heartbeat values are excluded.

We did not sign in with household passwords, play audio, reboot the NAS or download a published 5.x image. Timings describe this rehearsal only. Recovery requires a running controller and a reachable NAS. If new writes or conflicting mounts prevent safe rollback, keep both copies for reconciliation.
