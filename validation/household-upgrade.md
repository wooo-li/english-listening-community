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
