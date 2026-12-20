# Household upgrade evidence

## Phase 12.1 — maintenance data baseline

Run `python -m unittest discover -s tests -p test_household_baseline.py -v` in a checkout with the history of v3.0.12. The CI Python jobs fetch full history. The fixture skips when the commit is unavailable in a shallow checkout or a source archive.

The test exports the listening package and simulated player from the pinned release commit, starts a separate Python interpreter and checks the package location and version. It registers a disposable local account and saves a scheduled Plan 3 with a Thursday override, manual cover, a paused seven-second cursor, unsaved edits and a cancelled plan. The player and clock are simulated. A fractional historical row supplements the session recorded by the engine.

The current engine opens only a private copy twice at the same simulated time. The test compares the entire stored plan set and raw history, checks the original password and a wrong password and verifies the source file hashes. A 5.x container must still refuse the original directory. The maintenance package and current engine share a SQLite format for this case.

This is a data compatibility test. It does not grant permission to reuse an old volume, start a scheduler, import old login sessions or replace the old installation. Music Assistant, physical playback, startup jobs, actual NAS volumes and failure recovery require separate checks. No production household or credentials belong in the fixture.

## 中文摘要

测试使用 v3.0.12 代码和模拟音箱创建临时家庭，再用开发版在独立副本上核对登录、暂停位置、每周安排、封面、草稿、历史计划和每日记录。旧目录仍受到保护。通过数据兼容性检查不代表已支持跨版本升级。

## Phase 12.2 — private snapshot and rollback checks

The desktop handoff and future container importer share `listening/household_snapshot.py`. The caller must isolate both directories, stop writers, hold the lifecycle lock and discard partial staging on failure. A separate adapter must validate and translate deployment configuration. The copy helper never starts the service.

- Recheck SQLite integrity, the household, active recovery, scheduled starts and upgrade jobs. Use SQLite backup so committed WAL entries are included.
- Copy the media tree and public speaker binding. Do not carry over local or former external login sessions, password reset grants, updater heartbeat or acknowledgment.
- Compare the durable state, exact history rows, media hashes and binding at source and destination. Repeat verification before switching or rolling back. If either side has changed, keep both snapshots and stop.

The tests use disposable fixtures. The caller still owns service retirement, startup policy, identity, permissions and health checks. No stable migration entry point has been enabled.

迁移副本保留家庭账号、计划、历史、音频和扬声器绑定。旧登录会话、密码重置码和更新程序的临时状态不会带到新端。迁移期间数据有变、播放仍在进行或临近定时，必须暂停切换。新端已有进度变化时保留两份数据，禁止直接回退覆盖。

## Phase 12.3–12.5 — detached cutover exercises

These are developer checks only. They do not enable a 3.x to 5.x update in a household.

| Path | What is exercised | Limits |
| --- | --- | --- |
| Standard container | On both Linux runners, `tools/check_container_handoff.py` uses the pinned 3.0.12 image and the staged 5.x image. Log in to 3.x, stage a copy, revoke it before first startup, log in to the original, then stage a new copy and check two 5.x launches. | No external network, published ports, scheduled playback, updater process or real NAS. The runner explicitly checks container IDs, stopped state and restart policy. |
| Mac | Copy a 3.0.12 household through the desktop adapter, verify a trial, authorize the copy and retire it. | Login jobs and the container manager are simulated. |
| Windows and Linux | Exercise the same data with simulated exports from the two supported desktop layouts. Check the original control port, login, media, binding, plans and history, then retire the copy and log in to the original. | No system installation or machine restart. |

Run the data tests with `python -m unittest discover -s tests -p 'test_*household*.py'` and `python -m unittest discover -s tests -p test_container_handoff.py`. The image exercise runs only in the disposable Linux jobs after the version-selection checks. All require the pinned release history.

For the container adapter, the deployment owner must separately stop and fence the old application **and its updater**, prevent automatic restarts and hold the deployment lock. The target directory is private. An unfinished copy has no 5.x admission marker. Recheck source identity, configuration and data before enabling the target. Refuse retirement of a live target. If either side has changed, keep both and require reconciliation. SQLite can create a shared-memory index and an empty WAL when a database is read.

The tests inject a changed source, interrupted copy, low disk space, imminent schedule, mismatched deployment, corrupt media and new progress. These checks do not cover managed Music Assistant migration or authorize cross-major updates. The old web updater can replace the server image only. A distribution path must handle both service managers and choose independent storage before any public rollout.

### 中文说明

容器验收用两个版本的真实镜像，先在新版首次启动前模拟失败并回到旧版，再用另一份副本连续启动两次新版。桌面验收使用真实的 3.0.12 家庭数据格式，模拟 Mac 登录任务以及 Windows、Linux 的容器数据导出。测试不连接真实家庭网络，不播放，不重启实机。

测试覆盖复制中断、空间不足、临近定时、旧服务状态变化、媒体损坏和新端进度变化。正式迁移还需要同时停用旧服务和旧更新程序，防止自动重启，并为新端准备独立存储。这里只验证数据和切换条件，尚未向用户开放跨大版本升级。

### External Music Assistant with shared audio

For an enabled `filesystem_local--…` music source, the offline operator must supply
`SharedAudio` from the external provider configuration and the independently
inspected MA mount. Verify the complete instance ID, the provider path
`/media/english` and the corresponding directory on the Docker host. Hold the
deployment lock throughout. Pass the original mount to `prepare`, the new mount
to `switch`, and the original mount again on rollback. Resolve the mount at each
step. A directory containing an identical copy of the files is insufficient.
The adapter does not contact MA or change mounts. The default `builtin` path
requires no mount information.

Both Linux runners exercise early rollback with the built-in provider. They then
use a fixture provider ID and a separate read-only Docker mount, start 5.x twice
under `cuckoocue/prod`, and return to 3.x. Live MA connectivity and playback
remain outside the exercise.

外部 MA 使用共享文件夹音源时，操作人员须独立核对启用的音乐音源实例 ID、容器内目录和宿主机实际挂载。
准备和回退时核对旧目录，启用新版前核对新目录。即使两份音频内容相同，挂载错误也会阻止切换。
两种 Linux 架构均使用测试音源标识和独立只读挂载验证新版启动与回退。工具不会连接或修改 MA。
