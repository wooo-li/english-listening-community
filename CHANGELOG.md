# Changelog

## 5.0.1

- Stable native update notices no longer expire after seven days. See [v5.0.1 upgrade instructions](docs/release-notes/5.0.1.md).
- 原生正式版更新通知不再七天过期。详见 [v5.0.1 升级说明](docs/release-notes/5.0.1.md)。

## 5.0.0

- New households can run a native server with an existing Music Assistant. Keep 3.x installations separate. See the [5.0 release notes](docs/release-notes/5.0.0.md).
- 新家庭可以使用原生服务器连接已有的 Music Assistant。请保留原有的 3.x 安装。详见 [5.0 发布说明](docs/release-notes/5.0.0.md)。

## 3.0.13 — 2026-12-21

- Show a migration guide for major releases and keep one-click upgrades within 3.x.
- 跨大版本时引导用户查看迁移指南，保留 3.x 内的网页一键升级。[Release notes · 发布说明](docs/release-notes/3.0.13.md)

## 3.0.12 — 2026-12-19

- Export recent playback clocks and audio formats to help investigate intermittent faster playback and pitch changes. No audio is recorded.
- 导出诊断可查看最近的播放计时和音频格式，用于排查偶发变速和音调升高。不会录音。[Release notes · 发布说明](docs/release-notes/3.0.12.md)

## 3.0.11 — 2026-12-19

- CuckooCue now filters stale speaker reports that could freeze track progress or undercount listening time. Volume and position sliders stay steady while the speaker catches up.
- 修复设备旧读数导致的进度停滞、熏听时长少计，以及松开音量或进度滑块后短暂回跳的问题。[Release notes · 发布说明](docs/release-notes/3.0.11.md)

## 3.0.10 — 2026-12-14

- The server restarts if scheduling stops unexpectedly. Progress, listening totals and playback recovery data are saved together. Diagnostic exports now show delays and recovery outcomes.
- 调度任务异常退出后，服务会自动重启。播放进度、熏听时长和恢复信息一起保存。导出诊断可查看定时延迟和恢复结果。[Release notes · 发布说明](docs/release-notes/3.0.10.md)

## 3.0.9 — 2026-12-13

- Use an Ubuntu or Debian desktop as a household speaker. Download the Intel/AMD or ARM installer and pair once to reconnect at sign-in.
- 新增 Linux 扬声器安装包，支持 Intel／AMD 和 ARM 电脑。配对后，下次登录桌面时会自动连接。[Release notes · 发布说明](docs/release-notes/3.0.9.md)

## 3.0.8 — 2026-12-10

- Pair a Windows computer as a household speaker with the new x64 installer. Check GitHub for updates on demand from the version panel.
- 新增 Windows 扬声器安装包，可让另一台电脑播放家庭计划。控制页的版本面板支持立即检查更新。[Release notes · 发布说明](docs/release-notes/3.0.8.md)

## 3.0.7 — 2026-12-10

- Desktop installers register the update worker. NAS and Linux Compose users can choose a deployment with web upgrades or keep manual upgrades.
- 桌面安装向导随安装注册更新服务。NAS 和 Linux Compose 可选网页升级或手动升级。[Release notes · 发布说明](docs/release-notes/3.0.7.md)

## 3.0.6 — 2026-12-09

- Standard Compose installations can enable one-click updates from the version panel, with backups, playback checks and startup failure recovery.
- 标准 Compose 安装可启用页内一键升级，支持备份、播放检查及启动失败回退。[Release notes · 发布说明](docs/release-notes/3.0.6.md)

## 3.0.5 — 2026-12-09

- The Windows installer and browser setup page show download progress and elapsed time. The Windows guide explains how to uninstall and how to keep household data.
- Windows 安装向导和浏览器设置页显示下载进度与已用时间，安装指南补充卸载及保留家庭资料的步骤。[Release notes · 发布说明](docs/release-notes/3.0.5.md)

## 3.0.4 — 2026-12-08

- The Windows desktop installer preview opens the bilingual setup wizard and adds CuckooCue to the Start menu.
- Windows 桌面预览安装包会等待 Docker 就绪、查找家庭音乐服务，并从开始菜单重新打开同一套布谷铃。[Release notes · 发布说明](docs/release-notes/3.0.4.md)

## 3.0.3 — 2026-12-07

- Add a bilingual first-run wizard for Ubuntu/Debian desktops and Docker-capable NAS devices.
- 新增中英文首次安装向导，可连接已有 Music Assistant 或安装新服务。[Release notes · 发布说明](docs/release-notes/3.0.3.md)

## 3.0.2 — 2026-12-07

- Install or upgrade with the Mac wizard or Compose kit. Both pull the versioned GHCR image for amd64 or arm64. The kits pin the verified multi-platform digest.
- Mac 向导和 Compose 安装包从 GHCR 拉取对应架构及版本的镜像，升级沿用原家庭账号、计划和进度。[Release notes · 发布说明](docs/release-notes/3.0.2.md)

## 3.0.1 — 2026-12-07

- The browser receiver now uses the CuckooCue logo and follows the theme selected on the control page. The English and Simplified Chinese household guides show the updated receiver and diagram the playback paths.
- 浏览器接收端现使用布谷铃标志，并跟随控制页主题。中英文家庭使用手册均已更新接收端截图，并附上播放流程图。

[Release notes and installation · 发布说明与安装](docs/release-notes/3.0.1.md)

## 3.0.0 — 2026-12-07

English Listening is now CuckooCue. Plans, Library, Past plans and Listening history share the selected theme across phone and desktop layouts.

- My plans shows the next scheduled session. Past plans shows completion or cancellation dates.
- Saving a plan takes you to the setting that needs attention and explains the issue in the interface language.

- The English header shows **CuckooCue**. The Simplified Chinese header keeps the bilingual wordmark.
- In **Edit plan**, browse all 32 cover illustrations together, grouped by style. Select a cover or switch back to playlist artwork.
- **Playback controls** shows the current track or album artwork, with a theme-colored music note for tracks without artwork.

## 2.2.1 — 2026-12-06

The final English Listening 2.2 stable source release before the CuckooCue redesign.

- Hover over a day in Listening history, focus it with the keyboard, or tap it to see scheduled and manual listening time. Daily details open by default.
- The four main navigation entries have distinct icons. The control page footer shows the running version.
- The English and Chinese READMEs link to the latest stable installation and show the desktop, phone and listening-history screens.

## 2.2.0 — 2026-12-03

- On a new installation, create the household account directly on the control page. The Mac installer shows the household Wi-Fi QR code after account creation.
- Create and archive household plans, view their progress, and reuse settings from a past plan.
- Use a paired host speaker and choose English or Mandarin announcements per plan. Missing cue files are skipped while listening continues.
- Playback controls distinguish play and pause; schedule changes are available in the plan editor.

Changes are grouped by release. Runtime evidence is maintained separately in
[validation](validation/README.md); a listed feature is not a claim that every
speaker or deployment platform has been tested.

## 2.1.0.dev9 — 2026-11-24

- History shows daily scheduled and manual playback across all plans in 12-day windows, starting when this version first runs.

## 2.1.0.dev8 — 2026-11-23

- Household members can reset their password on the sign-in page with a single-use, 15-minute code issued by the container administrator.

## 2.1.0.dev7 — 2026-11-23

- Fix false pauses after seeking on network speakers that resume playback before Music Assistant finishes acknowledging the seek.

## 2.1.0.dev6 — 2026-11-23

- The weekly schedule estimates total content duration, current progress, remaining listening time and the completion date. Plan edits preview these values before saving.

## 2.1.0.dev5 — 2026-11-23

- The standalone plan editor defaults to playlists created by English Listening. Select **Show all playlists** to browse other sources. The current selection stays available when the filter changes.

## 2.1.0.dev4 — 2026-11-20

- Show the underlying output protocols for MA network players. Collapse other offline devices by default while keeping the saved and in-progress selections visible.

## 2.1.0.dev3 — 2026-11-20

- Change the output device inline in Plan settings. Saving changes only the output and preserves unrelated edits.

## 2.1.0.dev2 — 2026-11-19

- Check the selected output before manual playback. Show offline recovery actions in the playback card and wait for an explicit retry after reconnection.

## 2.1.0.dev1 — 2026-11-18

- Add standalone MA playlist management with read-only details and explicit editing,
  name changes, ordering, removing entries and guarded deletion. Keep audio files.
- Add multi-file audio staging and an existing-MA-audio multi-select picker inside
  the playlist editor. New playlists use MA's built-in provider; no Trash,
  parallel playlist catalog or editable-copy workflow.
- Verify MA background tasks and read-back order, reconcile indexed track aliases,
  reject stale edits and retain mutation receipts for safe retry.
- Preserve original local M3U/M3U8 identities, with source capability restrictions.
- Keep English/Chinese, responsive layouts and the explicit plan draft/save flow.
- Develop and validate locally on `develop/2.1`; no NAS deployment in this change.

## 2.0.0.dev13 — 2026-11-13

- Add a same-origin Web receiver to standalone controls: verified local output
  selection, gesture-enabled audio and immediate binding through the existing
  Save plan flow, without entering Music Assistant or sharing its credentials.
- Fence receiver identity, connection leases, launches, streams and rendering
  permits; preserve listening progress and time on loss, and require explicit
  Resume after reconnecting an interrupted session.
- Preserve held first samples and decoded final tails with the pinned locally
  served SDK. Use lossless FLAC/PCM and single-device quality playback; no
  synchronized multiroom or unattended mobile/background claim is made.
- Count observed rendered time rather than queued audio; permit only a fully
  drained terminal metadata deficit within both 250 ms and 1% without adding
  listening credit. Include English/Chinese and mobile foreground scope messages.
- Include receiver SDK license texts and a pinned reproducible build recipe in
  source/wheel distribution checks. See the separate acceptance record for actual
  runtime, browser, NAS and physical-audio coverage.

## 2.0.0.dev12 — 2026-11-12

- Trim default INFO logs to action outcomes and meaningful business transitions;
  routine protocol/request detail remains available at DEBUG. Keep full trace IDs
  while removing repeated logger/static-session metadata from ordinary events.
- Preserve distinct user-action failures instead of coalescing them under a
  shared background-error throttle key.
- Distinguish application/request state from observed owned-queue playback, and
  local pause/ownership release from a confirmed device stop.

## 2.0.0.dev11 — 2026-11-12

- When the service runs as root, private logs inherit the data-directory owner's
  UID/GID. Existing, rotated and reopened files retain 0700/0600 privacy while
  remaining readable by the NAS account that owns the mounted data directory.

## 2.0.0.dev10 — 2026-11-12

- Add persistent structured business logs with request/session/MA correlation,
  safe error context, schedule decisions, observed learning occurrences and
  bounded duplicate-error throttling. Successful polling is DEBUG.
- Retain seven files including current, each up to 10 MiB, under the private
  data volume; supplied Docker log settings also retain seven 10m files.
- Add an authenticated, rate-limited diagnostic ZIP download and English/Chinese
  control-page entry. It excludes raw configuration, accounts, databases and audio.

## 2.0.0.dev9 — 2026-11-12

- Remove the duplicate schedule status and next-run block beside Edit plan.
  The header keeps only its edit action; weekly status and playback Next session
  remain in their respective panels.

## 2.0.0.dev8 — 2026-11-12

- Show the weekly schedule helper explanations only while editing; overview
  keeps the enabled/disabled status without the extra paragraph.

## 2.0.0.dev7 — 2026-11-12

- Preview daily switch colors from the edited schedule: checked days use their
  normal enabled color while enable is pending. Undo/Cancel restore saved colors;
  scheduling still changes only after Save.

## 2.0.0.dev6 — 2026-11-12

- Match pending-enable banner background, border and icon colors to the enabled
  teal state. Disabled and pending-disable remain amber. The clock, pending title
  and Save requirement still distinguish uncommitted changes.

## 2.0.0.dev5 — 2026-11-12

- Implement the reviewed weekly schedule status banner in the actual plan card:
  amber disabled/pending states and teal enabled state, with explicit edit actions.
  Draft changes apply only after Save; default overview remains read-only.
- Keep per-day settings editable while scheduling is off, preserve manual playback,
  bilingual copy, keyboard focus, responsive layout and current backend semantics.
- Standardize the Simplified Chinese terminology for scheduled listening across labels, actions and hints.
- Document the actual standalone architecture, hosting, database and HTML rendering.

## 2.0.0.dev4 — 2026-11-12

- Remove the environment-enforced scheduling lock and dedicated Web-output
  allowlist. All registered MA outputs are available through the normal device
  selector, and each plan's saved GUI switch controls scheduled playback.
- Remove the lock notice and disabled editor switch. Keep current plan flags,
  accounts and learning progress unchanged; no plan is automatically enabled.
- Accept retired dev_mode/dev_player_ids JSON keys for upgrade compatibility;
  they no longer affect runtime behavior. Instances retain independent data but
  share MA, and the user manages cross-instance output conflicts.

## 2.0.0.dev3 — 2026-11-12

- Allow household passwords of at least 8 characters, including exactly 8.
  Align local authentication, browser validation and English/Chinese copy.
  Preserve existing accounts and the 128-character upper limit.

## 2.0.0.dev2 — 2026-11-12

- Add a compact standalone language picker: Automatic, English and Simplified Chinese.
  Apply language changes immediately, remember this browser's preference and
  synchronize same-origin plan/Library tabs without losing drafts or uploads.
- Complete Chinese descriptors for local authentication, development restrictions
  and generated output labels. Preserve real resource names and original unknown
  diagnostics. HA mode retains its current user's language.
- Package and verify the shared locale module alongside the existing UI assets.

## 2.0.0.dev1 — 2026-11-12

- Add standalone household setup/sign-in, independent plan controls and Library.
  Reuse the approved plan card through a same-origin HTTP transport; HA/MQTT are
  optional compatibility integrations rather than standalone requirements.
- Add an isolated development deployment sharing existing MA: schedules are
  locked off at runtime, output operations are restricted to exact dedicated
  ungrouped Sendspin Web IDs, and backend credentials remain server-side.
- Bundle control JavaScript in wheel/source/image artifacts, preserve HA-mode
  authentication, and add a test-only Web receiver harness.
- This slice is not an end-user installer or network-speaker acceptance release.

## 1.0 maintenance — 2026-11-12

- Remove the bundled Nginx reverse proxy, its Compose/environment configuration
  and the `tools/setup.py proxy` command. Direct MA, HA and Library URLs remain.
- The supported complete stack now has four services. Scheduling, playback,
  learning progress, authentication and MQTT behavior are unchanged.
- Keep `v1.0-baseline` as the original recovery point; `release/1.0` advances for
  maintenance. Historical validation records retain their original results.

## 1.0 baseline — 2026-11-11

- Freeze the existing HA/MA/MQTT product line under `release/1.0` and
  `v1.0-baseline`; retain package version `0.3.0` and the actual NAS image metadata.
- Preserve current sources, design records and scoped browser/native receiver
  evidence without promoting prototypes to production features.
- Keep new 2.0 work in a separate checkout, starting with feasibility validation.
- Permit only the exact, reviewed documentation PNGs in the public-source checker;
  other binaries and modified mockups still require review.

## 0.3.0 — prepared source release

### Added

- Portable configuration and deployment templates with explicit installation URLs
  and MA player/provider identities.
- Optional MQTT instance identity for independent installations sharing a broker.
- Setup tooling for configuration checks, HA dashboard/resources and optional proxy
  configuration, without overwriting an existing HA installation.
- Generated audio fixtures and an explicitly manual real-player acceptance path.
- Credential-free backend/browser checks, contribution guidance and dependency
  license notices.
- Full GPLv3 text and component/combined-application licensing instructions in
  source archives, wheels and application image builds. Mutagen remains a runtime
  dependency; project-owned source remains Apache-2.0 and the combination is
  distributed under GPLv3 conditions.
- Source-release notes and a publication checklist separating completed private
  preparation from the later public visibility switch.

### Changed

- Public documentation and examples describe a configurable installation rather
  than a maintainer's personal environment.
- Host paths are selected by the deployment; relative JSON paths resolve against
  the configuration file's directory. New configurations default to UTC.
- The generic application-only Docker build is the primary deployment path.
  QNAP runtime reuse and a full stack remain optional deployment choices.
- Daily scheduling handles daylight-saving gaps and repeated times consistently:
  a nonexistent start is skipped, and an ambiguous start uses its first occurrence.

### Fixed

- Regressive same-occurrence player position reports cannot bill the same audio
  twice or make a completed track appear to have stopped early. Explicit seek
  commands continue to reset the position and accounting anchors.

### Preserved

- Three shared plans, one output, independently configurable weekdays and existing
  repeat/round, session, Skip/Undo, seek and volume semantics.
- Legacy MQTT/HA identity when no instance ID is configured.
- EOF Resume safety and protection against duplicate tail accounting.

Application acceptance is recorded in validation/0.3.0.md. Publication and artifact
preparation are tracked in docs/RELEASING.md; prepared release notes do not mean a
GitHub release or repository has already been made public. No official prebuilt
image is published by this source export.
