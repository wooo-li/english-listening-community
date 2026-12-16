# Offline migration rehearsal · 离线迁移演练

## Supported scope

Use an isolated, private test copy. There is no automatic migration from 3.x. Keep the household install and its backups intact. Never point two schedulers at the same household. A fresh install and a migration rehearsal are separate operations. Keep credentials, database files and receipts out of diagnostics, CI artifacts and Git.

| Source | Expected layout | Stop and restore |
| --- | --- | --- |
| Mac desktop | Standard local project with bind-mounted data and audio | The existing Mac adapter parks and restores the known login jobs and container. |
| Windows desktop | Local Docker Desktop Linux engine, Windows wizard marker, loopback port and dedicated named volumes | Administrator parks the source and disables its automatic launch before export. |
| Linux desktop | Local Docker socket, Linux desktop marker, host network, port 19098 and dedicated named volumes | Administrator parks the source and disables its automatic launch before export. |

Do not use NAS, a managed Music Assistant, a shared volume or an arbitrary Compose deployment. Desktop volume rehearsal is for an existing external Music Assistant with the built-in provider. It does not transfer MA itself. Use an isolated test MA during trials. Before any manual start, check the preserved port, access mode and speaker binding. In particular, Linux host networking may expose the control page to the home network.

## Procedure for maintainers

1. Verify a restorable backup and stop playback. On Windows and Linux, disable the old updater, launcher and restart policy. Verify that no other job can recreate or restart the old container. Leave the native service stopped. Use a private staging parent on local storage, with access restricted to the test administrator.
2. From a development harness with the project and tools on the Python import path, pass the full local container ID and the explicit platform to `native_volumes.ParkedVolumes` and call `rehearse(source, destination)` with a **new** directory. The adapter uses only Docker inspect, list and copy operations. It checks container identity and exclusive volumes again after export. It never registers the copy as a system service.
3. The common copier checks SQLite integrity, account, plans, progress, history, file contents and speaker binding. It drops browser sessions, password reset grants and updater liveness. The new installation gets its own identity. Recheck that the source is parked, confirm the login and validate the media directory with the test MA before considering a separate cutover. A copied binding alone does not confirm online playback.
4. To retire an unchanged trial, first stop the preview, then call `rehearse(source, destination, rollback=True)` with the same arguments. Keep the journal beside the destination. A successful rehearsal rollback retires the preview configuration. Confirm the preview cannot start before manually restoring old launch settings. If either side changed, a receipt is missing, a lock is held or a check fails, keep both copies offline for reconciliation. Never replace newer progress with the old snapshot. A failed export does not authorize a new installation over the same path.

## Verification and limits

- [Fixture tests](../tests/test_native_volumes.py) cover both desktop layouts and refusal cases, including a source restart, shared storage and conflicting data. [Mac tests](../tests/test_native_migration.py) exercise the original handoff.
- [Hosted checks](../.github/workflows/native-preview.yml) build the platform packages. Linux uses disposable named volumes with synthetic household data. Windows uses a simulated Docker export and a real preview service installation. Service restart and package reinstallation checks use a loopback MA fixture. The Linux test also terminates the main process and checks for a new process serving the same household.
- [Signed cutover tests](../tools/check_native_cutover.py) build disposable executables with a one-time key. They test both a healthy replacement and a signed program that exits before opening the control port. The key and these executables are never attached to the build.
- The local Mac test used an ephemeral key and a signed test executable. The original account survived the successful switch and the deliberately failed startup returned to the previous build. See [preview update limits](native-feed.md).
- Full machine reboot, interactive desktop sessions, live household migration and physical speaker output require separate acceptance. These checks do not publish a feed, change Latest or replace a 3.x installation.

## 中文操作边界

只在隔离副本演练。现有 3.x 不会自动迁移。保留原始备份，确认可以恢复。仅支持已连接外部 Music Assistant 的标准桌面安装。NAS、托管 MA、共享卷或无法确认的自定义部署维持原状。

1. Windows 和 Linux 需由管理员先停用旧启动器、更新程序及容器自动重启，停下旧服务和新预览服务。确保家庭中不会出现两个调度器。临时目录仅允许测试管理员访问。
2. 使用上面的开发接口识别本机容器并导出到新目录。程序只读取旧容器，核对账号、计划、进度、历史、音频和扬声器绑定，分配新实例身份。旧登录会话和临时授权不沿用。演练不会注册或启动新服务。
3. 手动切换前重新核对原服务仍已停用、端口、访问范围和媒体目录。仅在隔离环境验证登录。保留绑定不代表扬声器已上线。
4. 回退前停止预览服务。保留迁移记录，确认预览配置已停用后，再人工恢复原启动设置。数据变化、记录缺失、锁冲突或中断时保留两份数据，先人工核对新进度。不要用旧快照直接覆盖。

系统服务重启、模拟 MA 授权与数据核对不能证明整机重启、跨用户重开或真实音箱播放已通过。公开升级源仍关闭。

## Check a migration copy · 用旧版副本做迁移预检

An administrator can run the preview server executable with `--inspect-migration copy /absolute/path/to/private-copy`. Provide a private desktop snapshot containing settings.json, data and audio. For parked, dedicated desktop volumes use `--inspect-migration windows FULL_CONTAINER_ID` or `--inspect-migration linux FULL_CONTAINER_ID` on the original desktop. Never grant Docker access to the web wizard. The result contains counts, timezone and binding presence. It does not grant permission to switch. A failure keeps the original installation unchanged.

管理员可以用预览版服务程序执行上述检查。目录副本须包含设置、数据库和音频。仅在原桌面主机上对已停用、独占数据卷的实例使用完整容器 ID。预检会检查备份能否读取、家庭账号、音频、绑定、时区和定时冲突，不启动或停用服务。不能使用托管 MA、NAS 或共享卷。

## Authorize a private transfer · 授权切换隔离副本

Stop the native service first. Use the installed preview executable as an administrator with `--handoff ACTION PLATFORM SOURCE DESTINATION`. Use the same private destination and source throughout. Mac accepts `mac` and the original desktop directory. For `windows` or `linux`, supply the full local ID after manually disabling the old launch tasks, updater and container restart policy and stopping the desktop container. Keep administrative state private. Never remove handoff records to unblock a transfer.

1. Run `prepare` once. It reserves the source and stages a copy. A partial copy cannot start.
2. Run `trial` for offline checks only. It does not run the engine, contact the speaker or replay missed schedules.
3. Only after verifying the old service stays parked, run `activate`. This binds permission to that target directory. Start the new service separately with the correct account and access to that directory. Never restart or recreate the 3.x source while the new one is active.
4. For interrupted preparation or a cold reversal, stop the target and run `rollback`. Repeat after an interruption. On Windows and Linux the old container stays stopped until the administrator restores its launch policy. If either copy has changed, retain both for reconciliation.

请先停用原生服务。管理员使用上述命令，始终指定同一组来源和独立目标目录。Mac 使用原桌面目录。Windows 和 Linux 需先由管理员关闭旧版登录任务、更新程序和容器自启，停用旧容器并提供完整本机容器 ID。依次准备、离线试验、明确授权，最后单独启动目标服务。试验不会启动定时任务或播放音频。切换期间不要手工重启旧服务。回退前停用新服务，回退中断可重试；两份数据不一致时须保留两份核对。Windows 和 Linux 回退后由管理员恢复旧服务。

On the original Windows or Linux desktop, after disabling external launch jobs, an administrator may use `--park-desktop FULL_CONTAINER_ID` to check a private snapshot, save the current policy and stop the verified container. Only use `--resume-desktop FULL_CONTAINER_ID` after rollback. It refuses to resume with an outstanding handoff.

Windows 和 Linux 管理员先停用外部自启任务，然后可执行上述停用命令。预检通过后才会记录并停用指定容器。回退完成后可执行恢复命令。仍有交接记录时拒绝重启旧服务。

## First stable release boundary · 首发限制

The 5.x release build rejects preview transfer commands and refuses to
serve a staged or retired transfer directory. Use the private preview
harness for offline rehearsal only. A local permit cannot prove that an
old desktop service will remain stopped after another login. Before
enabling transfers, verify a cold boot with the old launcher, worker and
restart policy disabled. Confirm the same plans, history, progress, media
and binding, and a single scheduler. Reconcile new writes manually.

5.x 首发的原生程序不开放迁移命令，也不启动带有迁移或退役记录的副本。旧家庭请打开原控制页。预检只在独立预览环境进行。授权后仍需验证旧服务不会被登录任务、更新程序或容器策略重新拉起。整机重启后应核对只有一个调度者，并逐项比对计划、进度、历史、音频及音箱绑定。新端写入后不能用旧快照覆盖。
