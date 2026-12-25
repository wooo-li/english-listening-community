# Paired Server and Updater releases · 5.1

The 5.1 stable export enables the paired launcher. Source, preview, RC and
maintenance builds retain their own channels. The 5.0 native schema 2 and
Compose kit readers remain separate. An existing 5.0 launcher needs an
[explicit handoff](../docs/installation-v5.md#updates-and-recovery). An old
native parent starts the new payload in legacy mode. A newer Server alone
does not prove the launcher was replaced.

## Signed inventory

[Offline preparation](../tools/paired_release.py) takes the validated stable
distribution inventory, its four native payloads and the portable updater file.
Review the SHA-256 of the **new canonical manifest** before signing, since the
old inventory alone does not cover the portable updater. The signer verifies
the previous notice with the pinned key and advances its serial exactly once.
Use a separate series for paired releases, starting at serial 1. A notice
remains valid offline. A withdrawal increments the serial and preserves the
version, digests and policy. Never publish this packet in a legacy feed.

[Protocol](../cuckoocue/update_protocol.py) uses the existing signed envelope.
The exact signed JSON is canonical, bounded to 4096 bytes, and contains no
commands, file names, executable paths or download locations.

| Field | Rule |
| --- | --- |
| schema, channel | `cuckoocue.pair/1`, stable |
| version, serial, issued, withdrawn | One stable 5.x version from 5.1.0 onwards, increasing notice serial, Unix seconds, explicit withdrawal |
| inventory | SHA-256 of the reviewed distribution inventory |
| data_format, min_launcher, rollback | Same readable data format, supported launcher protocol and explicit rollback permission required for a web update |
| native | Size and SHA-256 for each combined executable, covering both roles on Mac arm64, Windows x64 and Linux amd64/arm64 |
| docker | Multi-architecture Server index digest and size/SHA-256 of the portable Updater. Keep the fixed launcher image separate. |

The launcher selects the target locally. Docker adapters must obtain the
actual pinned image reference from the engine and check platform and running
image identity. Never pass an unverified tag as evidence. Every platform must
verify the actual program again before running it. An incompatible migration
requires a separate installer. No update changes the pinned trust anchor.

## Durable cutover and recovery

Use [Journal](../cuckoocue/update_state.py) in a private persistent launcher
directory outside the household database. Only the installer initializes it.
Use one installation lock for all process operations. A missing, damaged,
foreign or unsupported journal stops the launch for repair. Do not guess the
active release from the newest files.

1. Observe verified notices, even withdrawals. Only an explicit user request
   starts staging. Pin the selected pair. Let the current service keep playing.
2. Recheck the notice, wait for the existing scheduler admission check and
   complete a verified backup. Save the job ID, attempt, backup reference and
   candidate with `prepare` before requesting the durable cutover fence.
3. Require the matching committed job. Stop the old pair, verify staged files
   and call `trial` before running the new pair. Keep user writes and scheduled
   playback blocked. Probe both roles, their digests, version, household and
   scheduler fence. Use `failed` on a timeout or missing process.
4. Only a healthy pair can become active. Record the decision and selected
   pair in one SQLite transaction before calling `finish`. Deliver that message
   via the existing [cutover protocol](../listening/cutover.py) and persist the
   matching acknowledgement. Retry a lost reply without another switch.
5. On restart call `recover`, then `verify_active` before launch. An interrupted
   preparation may have lost the fence reply. Reconcile the original job and
   keep the old pair, never start an unconfirmed candidate. Verify rollback
   health before releasing the fence. If both fail, retain diagnostics and the
   backup and stop for repair. Never restore an old database over new writes.

| Last durable state | Cold start choice |
| --- | --- |
| idle, done, rolled_back | Verified active pair |
| prepared, trial, rollback | Original pair, recovery health check required |
| accepted | New pair, replay success until acknowledged |
| restored | Original pair, replay rollback until acknowledged |
| needs_help | No automatic launch |

## Platform integration

- [Native services](../tools/native_paired.py) retain the OS service and the
  installed bootstrap. The selected one-file program runs the service and
  launches its own staging helper. The stable parent checks health, instance,
  version and updater readiness before accepting. A versioned local build
  starts without a network connection. Signed offers seen before the first
  user request are remembered separately until enrollment.
- [NAS](../tools/nas_paired.py) keeps the existing updater container and
  Docker socket permission. A signed, deterministic Python archive runs as
  its child. The host checks the running image ID and version, waits for a
  matching child handshake and verifies the household job before releasing
  the scheduler. The worker requests a trial by exiting with 75. A lost
  commit response exits with 76 and forces recovery. The launcher and the
  Docker CLI image itself remain fixed. No extra container is required.
- [Status](../listening/upgrade.py) keeps byte counters separate from the
  cutover record. Docker layer counts ignore extraction and repeated events.
  No aggregate percentage is inferred from incomplete layer totals.
- Existing Music Assistant installations, speaker packages, standalone
  Compose scripts, OS service definitions and trust keys have separate
  lifecycles. A new launcher protocol needs an installer.

## Local verification

Run `python -m unittest discover -s tests -p 'test_paired*.py'` for disposable
signed notices, real SQLite state, portable worker handshakes, lost messages,
withdrawals, failed startup, interruption and double failure. Run the release
pipeline tests with `CUCKOOCUE_TEST_HANDOFF=1` and the offline tools installed.
The Playwright version-panel tests cover English and Simplified Chinese,
known and unknown totals, loss of connectivity and rollback.

During development, local Mac one-file builds with disposable keys and file
transport exercised 5.1.0 → 5.1.1 → 5.1.2, offline restart and a second run
with the final child deliberately failing. The checks used a test household,
Plan 3, a position of seven seconds, a history sentinel and a backup. No
audio was played. These numbers identify private fixtures only.

Local Docker Desktop ran the staged Server and portable worker on Linux
arm64 and emulated amd64 in disconnected containers. The arm64 Compose
exercise mapped signed fixture references to local test images in a separate
project. It exercised acceptance, recovery before activation, missing payload,
a healthy candidate with a rejected updater handshake, recreation and login.
It did not test the public registry, an actual NAS, a physical power cut or
a Windows service installation. Repeat those applicable checks on approved
artifacts before release.

## 中文概要

本地已接入跨平台协议、启动器、发布检查与进度面板。5.0 的现有启动器需要一次性更新。
新协议从 5.1.0 起使用独立的签名清单，原生版将两个角色打包在同一程序中，
容器版同时锁定 Server 镜像摘要和 Updater 程序包摘要。发布前须单独核对新清单，
原安装包清单的批准不能用于授权新的 Updater。

启动器单独保存版本状态。只有用户确认、备份完成、调度暂停且程序校验通过后才试启动。
确认前中断选回旧版，确认后丢失响应则保留新版并重发结果。两版都无法启动时停止重试。
回退不自动覆盖家庭数据库。数据格式不兼容或无法安全回退时需单独迁移。
