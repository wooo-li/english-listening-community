# 5.x release operator checklist

Nothing in a pull request, tag push or successful build authorizes a release.
The 3.x tag workflow stays separate. Use an isolated Linux workstation with
Python 3.13, the project dependencies, OpenSSL, age, gh, Docker Compose and
Skopeo. Keep release material outside the checkout. Never run a downloaded
program on the offline signing machine.

## Choose a build location

GitHub-hosted builds remain the default. Follow **Build once** below for
every ordinary release. A queue delay or failure never authorizes a local
build. The local option requires an explicit repository admin decision for one
release. It does not change contributor CI, the update channel or the signing key.

### Administrator option for one release

1. Run full CI on the exact clean main commit. Dispatch **Native preview** on
   main with **Authorize local packaging for this run only** checked. Use the
   protected v5-build environment. The initiator and any rerun actor need
   repository admin permission. Keep the successful preview run ID as NATIVE
   and its attempt as ATTEMPT. Set RUN to local-NATIVE-ATTEMPT, for example
   local-123456789-1. Never mix attempts or substitute a hosted package.
2. Use clean, trusted native build hosts matching the four targets below.
   Use Python 3.13, the dependencies and packaging tools from release-v5.yml,
   OpenSSL and age. Use isolated disposable Linux builders with Docker and
   Skopeo. Native 5.2 builds also require a C toolchain and make. On Windows
   use MSYS2 UCRT64 (set `CC_MSYS2` for a portable install). A portable
   Inno Setup compiler can be selected by absolute path in `CC_ISCC`.
   The speaker builder supports the same .NET Framework compiler as the
   service if Visual Studio and its reference assemblies are unavailable.
   `CC_FFMPEG_SOURCE` and `CC_RECEIVER_CACHE` accept local copies of the
   pinned source file and speaker assets directory. Hash checks still apply.
   The Mac also runs the signed cutover and failed-start rehearsals.
   Windows and Linux service tests still run on hosted preview runners. Keep
   all private keys with the signing operator. Provide builders only the
   approved commit, run ID, public PEM, fingerprint and age public recipient.
3. Only a repository administrator can start an official local batch.
   The launcher checks the authenticated GitHub CLI operator before running
   any compiler. It also verifies the completed authorization workflow,
   initiator, rerun actor, attempt and current main SHA. A permission error
   or an unreachable GitHub API stops packaging. Keep admin credentials out
   of build images, archives and logs. The CI roundtrip uses test keys only.
   Run this command on each platform, with a fresh directory outside the
   repository. The example uses shell variables. In PowerShell pass the same
   arguments on one line. Transfer only the encrypted files to the review
   machine using a private local path. Avoid running any build on a live NAS.

```sh
python tools/release_pipeline_v5.py package-local "$OUT" --run "$RUN" \
  --commit "$COMMIT" --public "$PUBLIC" --trust "$TRUST" --recipient "$RECIPIENT"
```

4. Collect only darwin-arm64.tar.age, win32-AMD64.tar.age, linux-x86_64.tar.age
   and linux-aarch64.tar.age in PACKAGES. As the authenticated administrator,
   compare each digest with the sending host. On the review machine run

```sh
python tools/release_pipeline_v5.py assemble "$SET" --run "$RUN" \
  --local-packages "$PACKAGES" --public "$PUBLIC" --trust "$TRUST" --identity "$IDENTITY"
```

5. Continue with the same inventory review, field checks, signing, ready,
   draft and promotion steps below using that RUN, CI and NATIVE. The local
   assembly validates the four receipts, images, installation kits and eight
   download pages before signing. The signed inventory records the local run.
   Recheck admin rights at promotion. A change to main or a rerun requires
   a fresh batch. To return to hosted builds, start a normal release without
   the local option. Never transfer the local private keys to Actions.

This path avoids downloading the sealed distribution from GitHub. CI test
dependencies, transfers between build hosts and final uploads still use
bandwidth. A signed inventory identifies the reviewed bytes. The operator is
responsible for the integrity of local build machines.

### 管理员单次本地构建

开源项目默认使用 GitHub Actions 构建。排队或失败时保持原流程，只有仓库管理员
明确选择才启用本地构建。每次只对指定 main 提交和当次运行有效。

1. 在同一 main 提交运行完整 CI。手动运行 Native preview 时勾选
   **Authorize local packaging for this run only**，通过 v5-build 环境审核。
   发起和重跑都需要管理员权限。记录 CI 和原生预演的运行编号，后者为 NATIVE。
   RUN 使用 local-原生预演编号-尝试次数，例如 local-123456789-1。
2. 按上面的第一条命令，分别在 Apple 芯片 Mac、Windows x64、Linux amd64 和
   Linux arm64 的干净副本上构建。Mac 在本机验证升级和失败回退，Windows 和
   Linux 的服务测试继续由 GitHub 执行。Linux 使用隔离的测试机或虚拟机。
   构建机只需要公钥和公开的加密接收地址，私钥留在签名机。
3. 在本地网络收齐四份加密包，逐份比对构建机打印的摘要。管理员用第二条命令汇总，
   校验版本、来源、安装包、镜像和中英文下载页。随后沿用原来的清单复核、验收、
   签名、草稿和镜像发布流程。新尝试需要全部重建，不能与云端包混用。
4. 本地构建省去从 GitHub 回传整批产物的流量。依赖下载、机器间传输和最终上传
   仍然需要网络。下次不勾选该选项就恢复默认流程。

### Verification of the local option

- The local rehearsal used disposable keys and a synthetic local batch ID.
  On Apple silicon the Mac builder exercised signed upgrades, failed trial
  recovery, Plan 3, backup and history. The encrypted package was decrypted
  separately. The installed executable on the read-only DMG matched the
  update file byte for byte and passed strict bundle signature verification.
- The four-platform handoff tests use fixture programs with real encrypted
  archives, manifest checks, Compose generation, signing and image transfer
  verification. They exercise both the hosted and local branches.
- The Test local release packaging workflow runs the same local CLI with
  disposable keys on Windows x64 and Linux amd64/arm64. It publishes nothing.
- Before first production use, verify the protected dispatch with an admin
  and a non-admin, the local Windows and Linux builds on disposable hosts,
  and the final GHCR authorization using the selected main revision. A local
  rehearsal never authorizes or replaces the official distribution.

本地测试已覆盖 Mac 打包、升级、回退和加密包核验。四平台交接测试使用模拟程序。
首次正式使用前，还需在 GitHub 实测管理员与非管理员权限，并验证 Windows 和两种
Linux 架构的本地构建及镜像发布授权。

## Build once

1. After approval to move the release source to main, check out its exact clean
   commit. Review the tracked source and staged version settings, release notes,
   dependency changes, licenses and image defaults. The source archive still
   contains the maintenance defaults. Ship only the staged installers.
2. Configure the protected GitHub environment `v5-build` for main with a required
   reviewer. Set its public variables `V5_BUILD_PUBLIC_BASE64` (single-line Base64 of
   the canonical LF public PEM), `V5_BUILD_KEY_SHA256` (independently verified file
   hash) and `V5_BUILD_AGE_RECIPIENT` (a separate age public recipient). Keep both
   private keys out of Actions. Leave the Pages variable unset until cutover.
3. Manually run CI and Native preview on that exact main commit. Record both IDs.
   After they pass, dispatch Prepare sealed 5.x distribution with the full main SHA
   and exact version without v. Record its run ID and attempt. Restart all jobs if
   any fail. Never combine attempts. Collect the encrypted outputs within three days.

On the workstation, set RUN to the build ID and attempt joined by a hyphen,
PUBLIC and TRUST to the independently verified PEM and fingerprint, IDENTITY
to the age identity, and SET to a new private directory. Run from the checkout.

```sh
python tools/release_pipeline_v5.py assemble "$SET" --run "$RUN" --public "$PUBLIC" --trust "$TRUST" --identity "$IDENTITY"
```

When preparing the next version, set `PUBLISHED_STABLE` in `tools/build_pages.py`
to the current public stable tag without the leading v. Check it against the
previous release notes. Test Pages with that release and the private candidate.

Inspect every attachment listed in the manifest and the manifest itself under
`files/`. For 5.2.0, expect 17 attachments including five update binaries,
plus the manifest. Inspect both OCI layouts and
the four binaries under `payloads/`. Retain this exact set and the review log.
Verify the installed identity, service restart, account and listening progress,
cold boot after upgrade, physical playback and stopping on the real devices.
Record each result against the manifest hash. Unconfirmed field tests block
promotion. A rebuilt package needs a new review. Never replace published bytes.

### Mobile control page follow-up for #105

- [ ] On an iPhone with Safari, add the household controls from Share and launch the icon with Open as Web App enabled, if available.
- [ ] On an Android phone with Chrome, create the shortcut or install the web app and launch it.
- [ ] Check the little house icon, the original household address and the signed-in or sign-in screen. A standalone launch should hide both entry points. In an ordinary browser, dismiss the tip and reopen the guide from the footer.

Automated browser tests exercise the guide and timer. The system share sheet, launcher icon and actual launch require a phone.

### Windows HDMI speaker follow-up for #129

- [ ] Install the candidate speaker EXE on wood-pc. Select the LG TV as the default audio output and record the current idle timeout. Keep the power plan unchanged. Check that the receiver has no display or system request while idle.
- [ ] Run a scheduled test longer than the display timeout. Confirm continuous audible playback across the timeout, no console flashes and matching history. Inspect `powercfg /requests` for the receiver's display and system requests during playback.
- [ ] Pause, resume, stop, disconnect and exit during playback. Check that requests clear on each interruption, return on resume and clear on automatic end. Check speakers or headphones separately, with no receiver display request. Confirm normal idle behavior returns.

Scope for #129 covers Windows display idle while the TV remains on. TV power-off detection is out of scope.

### Audio Engine 5.2 follow-up

Standalone 5.2 servers select the [virtual audio engine](../design/audio-engine-phase3.md)
automatically. Batch the following checks on the same sealed candidate.

- Install offline without PATH codecs, then upgrade a 5.1.3 household.
  Verify `--check-audio`, the expected runtime and default engine in
  `/health`, and both tools after restart. Exercise a damaged bundle at
  staging and during trial. Check service recovery, data and history.
  Repeat with a remote track for standard playback. On Windows use the
  service account and confirm that no console flashes.
- On amd64 and arm64, test both a fresh NAS project and an existing 5.1.3
  household with unchanged settings. Verify `audio_engine` is true in
  `/health` after upgrade, restart and recreation. In a disposable container,
  simulate missing or broken FFmpeg and FFprobe. Verify the setup wizard and
  service both refuse startup. Check rejection before cutover with the new
  worker and recovery to 5.1.3 when the old launcher detects a failed trial.
  Verify the original login, progress, history and audio mount after recovery.

- Verify the corresponding source export and the FFmpeg license.
  Keep `tools/audio-runtime.json` empty for embedded builds. Verify the
  complete signed program stays within 95 MiB on all four native targets.
- Check long VBR seeks, bounded memory and exact source offset after reload.
- Verify English and Chinese prompts through the real player. Confirm that a
  20-second body records 20 seconds, that the closing cue finishes, and that
  the next timed session resumes at body second 17 even across tracks.
- Exercise pause, a burst of seeks, skip, disconnect, midnight and restart.
  Check that only confirmed audio is counted and that a failed switch or
  fallback cannot duplicate playback. Record build, platform and observations.
  Physical playback requires separate authorization.

## Release asset transition checks

- [ ] Verify the sealed Mac, Windows and both Linux targets using an installed 5.1.2 parent. Check login, progress, history, offline boot, failed trial and retry.
- [ ] Repeat on both local container architectures with the original supervisor and an isolated household. Check worker identity, image digest and the previous pair.
- [ ] Test a NAS that missed the bridge. Keep the 5.1.3 kit visible in the public list. Later kits include a v before the version so a 5.1.2 server still selects 5.1.3. Never attach a second ZIP using the old spelling.
- [ ] Keep each bootstrap entry within 95 MiB for 5.1.2 parents. Keep the bridge self-contained. Check the [component rehearsal](paired-updates.md#local-component-acceptance) against the sealed builds.
- [ ] Only for a legacy release with a separate single-tool download, review its source, license and platform signature. Pin its size and SHA-256 by native target in tools/audio-runtime.json, supply CuckooCue-Audio-TARGET.bin in the external CC_COMPONENT_INPUTS directory on the matching runner and verify the extracted installer and Release attachment against the pin. Do not commit the binaries. For 5.1.3 this map must be empty.
- [ ] Confirm no component is requested for the container worker, the Server image includes its runtime, and a broken component cannot acknowledge a trial.

## Sign and check

Approve the manifest SHA-256 independently. Follow the [offline signing procedure](native-feed.md)
using the exact manifest and payloads. Transfer only the verified output back as
FEED. For 5.1 and later, also prepare the [paired snapshot](paired-updates.md)
inside FEED before running verification. Use the same public key. SERIAL starts
at 1 for 5.1.0, then increments from the prior paired notice. ISSUED is a
single UTC Unix timestamp reused during review and signing. For later offers
append `--previous "$CURRENT"` to the sign command. Verify the new digest
independently before setting PAIR_APPROVAL.

```bash
pair=("$SET" --public "$PUBLIC" --serial "$SERIAL" --issued "$ISSUED")
python -m tools.paired_release review "${pair[@]}"
python -m tools.paired_release sign "${pair[@]}" --approval "$PAIR_APPROVAL" --key "$PRIVATE" --feed "$FEED"
python -m tools.paired_release verify "$SET" --public "$PUBLIC" --feed "$FEED"
```

Keep all signed paired/versions records for first-time enrollment. Starting
with 5.1.3, verify anonymous download, size and SHA-256 for all five
CuckooCue-Update-*.bin Release attachments before activating paired/release.json.
For the 5.1.3 bridge only, also stage the identical binaries at paired/files,
then switch paired/latest.json and all four legacy stable offers together
with paired/release.json. The two paired pointers must be byte-identical.
For subsequent versions sign just the paired snapshot and overlay its versions
and release.json. Preserve the 5.1.3 compatibility paths, including files,
without deleting or updating them. Never mirror with deletion enabled.
For withdrawal of the bridge prepare the legacy STOPPED folder first, review
`python -m tools.paired_release review-withdrawal CURRENT --public PUBLIC.pem`
and approve its own digest. Then run
`python -m tools.paired_release withdraw CURRENT --public PUBLIC.pem --key PRIVATE.pem --approval WITHDRAWAL_SHA256 --feed STOPPED`.
Preserve historical version records even when withdrawing the current offer.

With APPROVAL set to the approved inventory digest, CI and NATIVE set to the two
manual workflow IDs, use the following Bash commands.

```bash
args=("$SET" --run "$RUN" --public "$PUBLIC" --trust "$TRUST" --feed "$FEED" --approval "$APPROVAL")
python tools/release_pipeline_v5.py verify "${args[@]}"
args+=(--ci "$CI" --native "$NATIVE")
python tools/release_pipeline_v5.py ready "${args[@]}"
```

The first command is offline. The second also checks main and the three workflow
runs. Neither writes to GitHub. Stable schema 2 notices are signed once per
platform for each new version. Check the serial against the last approved snapshot.
Keep the signed snapshot for the next release or a withdrawal. No periodic
renewal is required. Preview and candidate manifests still expire.

## Separate operator approvals

Only after field sign-off and explicit release authorization, create a private
draft using `python tools/release_pipeline_v5.py draft "${args[@]}" --create-private-draft "v$VERSION"`.
Inspect it and record DRAFT_ID. If an upload fails, inspect the existing draft
before retrying. Do not publish or overwrite an existing release.

Tag creation and GHCR writes are public operations. Verify the exact source
commit, version and absence of conflicting tags first. Create the approved
Git tag on that commit. Use the same clean checkout throughout. If main changes,
restart from the build step. Never mix receipts from different runs.

## Promote the reviewed images through Actions

Only the protected manual job in [promote-images-v5.yml](../.github/workflows/promote-images-v5.yml)
gets `packages: write` via its short-lived GitHub token. Keep reviewer protection
and the main-only branch policy on `v5-build`. The build workflow stays read-only.
No personal GHCR token or registry login is needed.

On the offline workstation, after sign-off, export only the verified OCI layouts,
the canonical inventory and its separate, context-bound signature. Use the
existing update signing key. Keep the private key and native feed local.

```bash
python -m tools.promote_images_v5 export --folder "$SET" --run "$RUN" --public "$PUBLIC" \
  --trust "$TRUST" --feed "$FEED" --approval "$APPROVAL" --key "$PRIVATE" --output "$TRANSFER"
```

Use a fresh path outside the checkout ending in `v5-images.tar`. Transfer this
archive and its printed SHA-256 to the online workstation. Confirm DRAFT_ID is
the private draft for this commit. Upload the temporary file without replacing
any existing attachment. Verify the returned asset digest and note its ID.

```bash
gh release upload "v$VERSION" "$TRANSFER"
gh api "repos/wooo-li/english-listening-community/releases/$DRAFT_ID/assets" \
  --jq '.[] | select(.name == "v5-images.tar") | [.id, .digest]'
gh workflow run promote-images-v5.yml --ref main -f commit="$(git rev-parse HEAD)" \
  -f approval="$APPROVAL" -f asset_id="$ASSET_ID" -f archive_sha="$TRANSFER_SHA" \
  -f ci="$CI" -f native="$NATIVE"
```

Check the inputs before approving the environment. The job verifies the
signature, release commit and tag, successful workflows and both layouts.
It never builds or signs. Both tags must be absent or already match. Matching
tags are skipped on retry. Anonymous pulls must verify both architectures.
Stop on any mismatch or access error. After success remove only the temporary
attachment from the draft and repeat the independent final check.

```bash
gh release delete-asset "v$VERSION" v5-images.tar --yes
python tools/release_pipeline_v5.py final "${args[@]}" --draft-id "$DRAFT_ID"
```

The final check reads the draft, tag and both images anonymously for the registry
pulls. Require a fresh pass directly before publication. On failure keep the
draft private, leave Pages and the feed unchanged, and review any already
visible tags. No step publishes a Release, changes Latest or activates a feed.

Even without Latest, publishing the stable Release can notify container clients.
After separate approval, configure the Pages trust fingerprint, publish,
check Latest, verify the bilingual download pages and anonymous downloads,
then activate the verified update snapshot following the feed runbook. Preserve
the prior state at each boundary. Stop on mismatch. Withdraw a bad offer with a
higher signed serial. Never force installed households to downgrade.

## 发布操作摘要

默认使用 GitHub Actions。只有仓库管理员可为当前 main 提交单次选择本地正式构建。
打包前会核验当前操作者、工作流发起者和重新运行者均有 admin 权限，以及授权批次、
重试次数和提交是否匹配。校验失败时停止构建。普通贡献者仍可用测试密钥进行本地开发和验证。


准备新版本时，将 `tools/build_pages.py` 的 `PUBLISHED_STABLE` 设为当前已发布的稳定版本号（去掉开头的 v）。核对上一版发布说明，并分别用当前稳定版和未公开的候选版验证下载页。

发布准备只允许手动选择 main 的确切提交。正式构建只接收公钥，提交到 Actions 的是加密文件。
由维护者在隔离工作站汇总并核验四个平台、两种架构的镜像和全部附件。
记录清单摘要，完成实机冷启动、升级后数据保留和现场试听，再独立批准离线签名。
正式更新通知从 v5.0.0 之后的首个正式版起按版本签发，每个平台只需签一次。请按
[签发与撤回流程](native-feed.md#正式更新源的签发与撤回)核对序号，保留完整快照供下一版或撤回时使用。
无需定期续签，预览版和候选版仍有有效期。
5.1.3 起核对五份 CuckooCue-Update-*.bin 附件的匿名下载、大小和摘要，再启用 paired/release.json。
保留 paired/versions 下的历版记录。仅 5.1.3 还需在 paired/files 放相同的过渡包，并同步切换
paired/latest.json、四份旧版通知和 paired/release.json。撤回过渡版须同步撤回两个入口。
后续版本只签发新的配套清单，增量写入版本记录和 release.json，保留旧入口和过渡文件。禁止清空分支后覆盖。
先执行 verify 和 ready。草稿、公开标签和镜像分别需要批准，final 通过后才可公开。
公开稳定版时容器客户端就可能发现更新。官网和原生更新源分别核验后再切换。
任何一步出现差异都应停止，保留上次通过验收的版本和原始记录。

### 通过 GitHub Actions 上传镜像

1. 确认 main、构建批次和清单一致。实机验收和清单获批后，在本地签发更新源，并用上面的 `export` 命令签署清单、导出两套已验收的镜像。私钥和原生更新程序文件留在本地。
2. 核对私有 Release 草稿和标签，将临时文件 `v5-images.tar` 添加到草稿，核对附件 ID 和摘要。手动启动 `promote-images-v5.yml`，逐项核对输入后批准受保护的任务。
3. 只有该任务使用 GitHub 临时令牌写入 GHCR，无需个人账号增加权限。签名错误、构建来源不符、镜像损坏或同名标签指向不同内容都会停止发布。重试会跳过已正确上传的镜像。
4. 两套镜像匿名拉取验证通过后，删除草稿中这一份临时附件，保留清单中列出的全部附件和清单本身。5.2.0 有 17 份附件，其中 5 份为升级程序，另有 1 份清单。在本地运行 `final` 复核，确认通过后再公开。上传镜像不会自动公开 Release 或启用更新源。
