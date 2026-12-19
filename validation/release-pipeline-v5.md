# 5.x release operator checklist

Nothing in a pull request, tag push or successful build authorizes a release.
The 3.x tag workflow stays separate. Use an isolated Linux workstation with
Python 3.13, the project dependencies, OpenSSL, age, gh, Docker Compose and
Skopeo. Keep release material outside the checkout. Never run a downloaded
program on the offline signing machine.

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

Inspect all 12 files and the manifest under `files/`, both OCI layouts and
the four binaries under `payloads/`. Retain this exact set and the review log.
Verify the installed identity, service restart, account and listening progress,
cold boot after upgrade, physical playback and stopping on the real devices.
Record each result against the manifest hash. Unconfirmed field tests block
promotion. A rebuilt package needs a new review. Never replace published bytes.

## Sign and check

Approve the manifest SHA-256 independently. Follow the [offline signing procedure](native-feed.md)
using the exact manifest and payloads. Transfer only the verified output back as
FEED. With APPROVAL set to the approved digest, CI and NATIVE set to the two
manual workflow IDs, use the following Bash commands.

```bash
args=("$SET" --run "$RUN" --public "$PUBLIC" --trust "$TRUST" --feed "$FEED" --approval "$APPROVAL")
python tools/release_pipeline_v5.py verify "${args[@]}"
args+=(--ci "$CI" --native "$NATIVE")
python tools/release_pipeline_v5.py ready "${args[@]}"
```

The first command is offline. The second also checks main and the three workflow
runs. Neither writes to GitHub. Renew expiring offers before proceeding.

## Separate operator approvals

Only after field sign-off and explicit release authorization, create a private
draft using `python tools/release_pipeline_v5.py draft "${args[@]}" --create-private-draft "v$VERSION"`.
Inspect it and record DRAFT_ID. If an upload fails, inspect the existing draft
before retrying. Do not publish or overwrite an existing release.

Tag creation and GHCR writes are public operations. Verify the exact source
commit, version and absence of conflicting tags first. Create the approved
Git tag on that commit. With explicit authorization, transfer the two
reviewed layouts without rebuilding or reformatting them.

```bash
skopeo copy --all --preserve-digests "oci:$SET/server:release" "docker://ghcr.io/wooo-li/cuckoocue:$VERSION"
skopeo copy --all --preserve-digests "oci:$SET/updater:release" "docker://ghcr.io/wooo-li/cuckoocue:updater-$VERSION"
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

发布准备只允许手动选择 main 的确切提交。正式构建只接收公钥，提交到 Actions 的是加密文件。
由维护者在隔离工作站汇总并核验四个平台、两种架构的镜像和全部附件。
记录清单摘要，完成实机冷启动、升级后数据保留和现场试听，再独立批准离线签名。
先执行 verify 和 ready。草稿、公开标签和镜像分别需要批准，final 通过后才可公开。
公开稳定版时容器客户端就可能发现更新。官网和原生更新源分别核验后再切换。
任何一步出现差异都应停止，保留上次通过验收的版本和原始记录。
