# Paired Server and Updater releases · 5.1

The 5.1 stable export enables the paired launcher. Source, preview, RC and
maintenance builds retain their own channels. The 5.0 native schema 2 and
Compose kit readers remain separate. An existing 5.0 launcher needs an
[explicit handoff](../docs/installation-v5.md#updates-and-recovery). An old
native parent starts the new payload in legacy mode. A newer Server alone
does not prove the launcher was replaced.

## Release assets from 5.1.3

The 5.1.2 parent stays installed. Its child first reads the original
`paired/latest.json` and `paired/files/<sha256>.bin`. For the bridge, sign one
canonical pair with min_launcher 1 and publish that exact packet at both
`latest.json` and `release.json`. Keep the signed 5.1.2 installation record.
From 5.1.3 the active updater reads `paired/release.json` and constructs
`releases/download/v<version>/CuckooCue-Update-<target>.bin` locally.
Both container architectures use the same nas attachment and a digest-pinned
Server image. Neither a failed download nor a signature error permits a
fallback to an unsigned source. For publication and withdrawal follow the
[operator checklist](release-pipeline-v5.md#sign-and-check).

### Bootstrap and replaceable launcher

- **Bootstrap** is the installed supervisor, including the original 5.1.2
  parent. Its protocol stays at 1. It verifies the signed pair, the executable
  and the health of both roles and owns the sole durable boot decision.
  Keep all four executable entries and the portable worker below or equal to
  95 MiB each. The old parent checks all five regardless of the local CPU.
- **Launcher** runs inside the selected native child before the control
  service starts. Its component checks travel with the new program. There is
  no second daemon, privileged helper, replacement of the protected executable,
  extra public key, or separate boot journal.
- **Updater** downloads CuckooCue-release.json only after the user asks to
  update. It checks the exact bytes against the signed inventory digest and
  verifies the version, target, build and program. The child reports its
  embedded pins with --runtime-info. Both descriptions must agree.
- **Native 5.2** ships FFmpeg and FFprobe inside the authenticated Server.
  The separate component list stays empty. Both the probe and the service
  verify and decode with private tools before a successful handover. See the
  [four-target rehearsal](audio-engine-5.2.md#native-distribution).
- **Optional legacy component protocol**. The only
  permitted native dependency is the target-specific audio executable, below
  2 GiB. No archive extraction or remotely supplied command is involved.
- **Separate component storage** uses paired-components/PROGRAM_SHA256/ffmpeg (ffmpeg.exe on
  Windows) alongside paired-builds. This also works with the old parent’s
  single-file cleanup. Publish the verified temporary file atomically, run
  a bounded -version check before cutover and check the digest and process
  again before serving. Aggregate progress covers uncached program and audio
  bytes. Never require the network on boot. The next staging attempt preserves
  the active, previous and incoming slots while retiring older managed files.
- A failed preflight leaves the current service in charge. Failure during
  trial prevents the health acknowledgement and the parent restarts the
  previous signed program with its own component. Do not restore a database
  snapshot over newer household writes. A lost bootstrap, change of trust
  key or loss of an already accepted slot can still require repair.
- **Docker** keeps FFmpeg in the digest-pinned Server image. The portable
  worker stays small. Do not install desktop executables on the host or
  recreate the fixed updater container for a routine update.

**容器跨版本检查**。旧版根据公开的 Compose 文件名选择最新可用版本。5.1.3
沿用旧文件名。更高版本在 ZIP 文件名的版本号前加 v。这样即使中间跳过若干次
更新，旧版也能先找到 5.1.3，再由新版更新程序下载下一版。保留过渡版公开附件，
并确保它仍在旧客户端读取的最近 100 条发布记录内。主程序和更新 Worker 仍遵守 95 MiB 上限。
独立音频组件单独校验并随所属版本切换，单文件上限小于 2 GiB。

### Local component acceptance

The baseline is v5.1.2 source b6d6a2b. The candidate is the local v5.1.3
tree. Versions 5.1.4, 5.1.5 and 5.2.0 here are synthetic fixtures only.
No publication, production key, NAS, external Music Assistant or real
playback was involved.

| Environment | Transition | Large component and recovery |
| --- | --- | --- |
| Mac arm64 | 5.1.2 to 5.1.3 passed | 100,909,760 bytes activated. Faulty successor rolled back |
| Windows 11 ARM64 VM, x64 process | Passed | 100,663,300 bytes activated. Faulty successor rolled back |
| Linux native amd64 in an isolated container | Passed | 100,663,300 bytes activated. Faulty successor rolled back |
| Linux native arm64 in an isolated container | Passed | 100,663,300 bytes activated. Faulty successor rolled back |
| Local Docker amd64 and arm64 | Both passed | Verified Server recreation, worker startup and recovery to prior image after simulated worker failure |

The native runs used temporary keys and PyInstaller executables. Only the
upstream connections in disposable builds were routed to loopback HTTP
fixtures. Each upgrade used the control API. The 5.1.2 updater enrolled
and fetched 5.1.3 at its original address. The new child read the signed
inventory and downloaded the program and a working test executable using
Release paths. The next simulated version passed preflight, then its test
component exited with code 17 during startup. Both roles returned to 5.1.4.
With the feed unavailable, restart verified the unchanged parent, the
previous component digest, login, instance identity, plan configuration,
seven-second position, history, SQLite and three pre-upgrade backups.
The executable simulates the audio runtime probe. It performs no decoding.

The Docker runs used the original supervisor and isolated local images,
test job records, real Compose recreation, worker handshakes and application
health checks. Registry references mapped to cached image IDs. No household
volumes were attached. Both retained login, plan, progress, history and
a media fixture after recreation. The automated bridge test requires Git
history for the 5.1.2 source. The release checklist covers remaining real
installer, service-account, network and registry acceptance.

The clean local suite ran 980 tests. 979 passed and the NTFS/Win32-only
packaged timezone test was skipped on macOS. For the Mac bridge and the
synthetic successor, both disk images were mounted read-only and the app
signatures verified in place. The large component matched its pinned
digest. Build-time component probes run on a disposable verified copy so
that probe side effects cannot invalidate the application signature.

Earlier group shutdown tests occasionally logged task cancellations or an
ignored asyncio finalizer exception after service.stopped, including on
5.1.2. This did not affect durable selection or household checks.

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

## Native VM acceptance for 5.1.0

These were local builds based on `f13d965` with a private HTTPS feed, test
signing keys and a simulated Music Assistant. All version numbers below
identify fixtures. No audio was played.

### Windows 11 on Arm running the x64 installer

The original installer registered the service, but setup was still unavailable
after 80 seconds. Under a standard account, Windows reported directory write
access while denying file creation. With the diagnostic retry limit set to
six, Python 3.13.9 tried six temporary names before raising `FileExistsError`.
Separately, the x64 executable reported ARM64 and failed to select the signed
`win32-AMD64` payload.

The corrected build used a single exclusive create and checked the launcher
file separately. Both executable identity and update selection used the x64
runtime architecture. See the [Windows regression tests](../tests/test_native_windows.py).
The unsigned installer ran over the stopped service with empty household
storage and the original ACLs. The guest retained its PowerShell policy.
Python invoked the build tools, C# compiler and Inno Setup directly.

| Guest time | Event | Running Server / Updater |
| --- | --- | --- |
| 11:59:19 | Setup became available | — |
| 11:59:32 | Baseline after household setup | 5.1.0 / 5.1.0 |
| 11:59:45 | Update requested through the control API completed | 5.1.1 / 5.1.1 |
| 11:59:52–12:00:00 | Signed 5.1.2 child exited with code 17 during startup, automatic rollback completed | 5.1.1 / 5.1.1 |
| 12:00:10 | Service restarted with the feed offline | 5.1.1 / 5.1.1 |

Each checkpoint after setup verified a fresh login, the same household,
control page availability, full Plan 3 configuration and progress, seven
seconds of history and SQLite integrity. The position remained at seven
seconds with 1,793 seconds left. Both backups matched the live account,
configuration, progress and history. The launcher journal recorded
`rolled_back` with no pending candidate. The active manifest signature,
executable digest and running process path confirmed 5.1.1.

The SHA-256 of the private installer was
`408715ca99f1bbd61c51281c4f2f59419b7bd9a3ae972d776bd3bafdf75389f5`.

### Linux baseline and remaining desktop checks

Before the Windows fixes, Ubuntu 24.04.5 amd64 and arm64 guests passed the
same upgrade and fault sequence with fresh DEB installs. Login, plan state,
history and both runtime versions survived offline service restart and VM
cold boot. These runs did not exercise a 5.0 launcher handoff.

- [ ] On a clean x64 Windows guest, install the final candidate, verify service
  registration, reopen from Start and check the same household after cold boot.
- [ ] With the final Windows and Linux candidates, check the English and
  Simplified Chinese version panel, progress, rollback message and reconnect.

## 中文概要

本地已接入跨平台协议、启动器、发布检查与进度面板。5.0 的现有启动器需要一次性更新。
新协议从 5.1.0 起使用独立的签名清单，原生版将两个角色打包在同一程序中，
容器版同时锁定 Server 镜像摘要和 Updater 程序包摘要。发布前须单独核对新清单，
原安装包清单的批准不能用于授权新的 Updater。

启动器单独保存版本状态。只有用户确认、备份完成、调度暂停且程序校验通过后才试启动。
确认前中断选回旧版，确认后丢失响应则保留新版并重发结果。两版都无法启动时停止重试。
回退不自动覆盖家庭数据库。数据格式不兼容或无法安全回退时需单独迁移。

### 5.1.0 原生安装包虚拟机验收

Windows 11 ARM64 虚拟机运行 x64 安装包时，原包在启动权限检查中反复重试，
且误选 ARM64 更新目标。修正版保留目录和程序写保护，按 x64 运行环境匹配更新包。
在已注册服务、家庭数据为空的副本中覆盖安装后，首次设置正常。通过控制页接口
将 Server 和 Updater 从 5.1.0 一起升到 5.1.1。签名有效的 5.1.2 测试程序
启动失败后，约 8 秒自动回退到 5.1.1。停用测试更新源并重启服务后，原账号仍能登录。
核对两份备份和当前数据库，账号、计划配置、进度及历史一致。Plan 3 播放位置为
7 秒，剩余 1,793 秒，历史 7 秒。

修复前的 Ubuntu amd64 和 arm64 基线也通过了升级、回退和整机冷启动。
以上均为本地测试版本。最终候选包仍需集中核对 Windows x64 全新安装、
开始菜单重开和整机冷启动，以及 Windows 和 Linux 的中英文控制页交互。

### Local 5.0.1 launcher handoff rehearsal

The previous release came from the archived v5.0.1 distribution, build
`51628352282-1`. The local 5.1.0 builds used the same public update key.
These checks do not certify a sealed release or the public update channel.

| Environment | Exercise | Result |
| --- | --- | --- |
| Mac arm64 | The original installer redirected to the running 5.0.1 instance. Repeat with the corrected installer entry point, isolated launchd jobs and real old/new executables. Inject a startup verification failure in a second household. | Server, Updater and launcher reached 5.1.0. The fault restored 5.0.1. Both households retained login, identity, plan, progress and history. Each had a pre-upgrade snapshot. |
| Ubuntu 24.04.5 amd64 and arm64 | Install the old DEB on empty disks, connect a simulated MA, create an account and seed Plan 3. Reject a different trust anchor, then install the matching DEB, restart offline and cold boot the guests. | Both components reported 5.1.0. The account, instance, plan configuration, seven-second position, 1,793 seconds remaining, seven seconds of history and database integrity checks passed. |
| Docker Desktop amd64 and arm64 | Queue a test job for the old worker. Use local image mappings in place of registry requests. Reuse isolated named volumes, recreate the service and verify the 5.1 worker heartbeat. | Login, plan, progress, history and audio mount sentinel survived. No physical NAS or public registry rollout. |

- [ ] Repeat the Mac handoff from the sealed DMG, including the bilingual busy
  notice and reopening the same household. Confirm both runtime versions.
- [ ] Run the Windows 5.0.1 installer handoff and repeat on the final candidate.
- [ ] Recheck final Linux packages and Docker image pins with 5.0.1 cached.

### 从 5.0.1 接管旧启动器的本地演练

旧版使用归档的正式包，新版使用相同更新公钥的本地测试包。Mac 修复前会直接打开
5.0.1 控制页。修复后通过独立登录任务验证了升级和故障回退。Ubuntu 两种架构均通过
覆盖安装、离线重启和虚拟机冷启动。两种架构的本地容器使用独立命名卷和本地镜像映射，
重建后保留原账号、计划、进度、历史和音频挂载，更新程序心跳为 5.1.0。
正式候选包、Windows 旧版接管和公开更新源仍需分别验证。
