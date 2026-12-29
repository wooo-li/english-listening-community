# Native preview updates

Test builds have no built-in production key. Without an embedded public key, updates are disabled. A build containing a trusted RSA public key uses the existing local preview channel by default. For a controlled lab only, enable the separate preview feed by creating an empty `online.enabled` file in the installation root. Removing it restores local mode. No URL, command, filename, or key is accepted from the web page.

The maintainer prepares a matching signed 5.x executable on each target platform using the same public key as the bootstrap. Use `tools/pack_native_preview.py` with the executable, private signing key path, empty destination and version. Keep the private key offline and out of all bundles. The test feed layout is `preview/<sys.platform>-<platform.machine()>/` under the project site. Publish the content-addressed payload before replacing metadata in an authorized future release. Preview and release candidate manifests expire after seven days. See [Stable feed operations](#stable-feed-operations) for production releases. Installed slots continue to validate offline after the offer expires. OS developer signatures are separate.

The panel downloads only metadata before authorization. A click pins a version and digest. Revalidation, timed transfer and progress reporting precede the short cutover window. Only a matching, healthy scheduler may commit. Inspect before repair if neither slot starts. The current preview uses the service's non-admin identity for staging as well as serving. A separate writer and signing-key rotation review remain required before enabling public distribution.

原生预览包默认不附带正式公钥。没有可信公钥时关闭升级。实验环境可在安装目录放置空的 `online.enabled` 文件以启用在线预览，删除后恢复本地模式。只在用户明确点击后下载预览程序。签名、摘要、系统、架构、兼容性和版本需要匹配。预览版和候选版清单仍有七天有效期。正式版请看[正式更新源的签发与撤回](#正式更新源的签发与撤回)。

## Slow native updates and interrupted staging

The installed service keeps running while the candidate reports its identity.
The probe has a 60-second limit. If it times out, look for
`upgrade.identity_timeout` with the target version and timeout in the service log.
The failed attempt never reaches backup or restart. Retry from the running
version. After the probe, the updater checks the manifest again. A preview or candidate manifest may have expired during the probe.

Before cutover, the updater flushes the program, manifest and signature and
publishes their directory. A failure in that step emits
`upgrade.build_sync_failed` from the staging helper. Check disk space,
permissions and filesystem errors before retrying. Keep the old build intact.

## 原生升级缓慢或准备阶段中断

检查新版程序身份时，原服务继续运行。若 60 秒内未得到结果，服务日志会记录
`upgrade.identity_timeout`、目标版本和超时时限。此次升级在备份和重启前停止，
可从当前版本重试。身份检查返回后会再次检查清单，预览版和候选版还会检查是否过期。

切换前，更新程序会先将主程序、清单和签名写入磁盘，再将临时目录改为正式版本目录。
如果这一步失败，准备进程会记录 `upgrade.build_sync_failed`。请保留旧版本，
检查磁盘空间、写入权限和文件系统错误后重试。

## Reinstall and offline restart

Windows and Linux check the installed launcher before replacing it. A downgrade, missing or different trust anchor, unfinished cutover or unknown protocol requires repair. Older previews without this check must be migrated separately. Key changes require a trusted installer and explicit recovery. The feed cannot authorize its own replacement key. An expired preview or candidate offer cannot be staged again. A previously selected signed payload can still boot offline after expiry.

The installed service checks that its account cannot create files beside the launcher. Program Files and /usr/lib contain the protected bootstrap. Candidate slots are service-owned, verified on each launch and run without elevation. This does not protect state against compromise of the service account or a local administrator.

## Phase 8 distribution rehearsal

The source checkout stays on the maintenance version. The isolated export
uses [one 5.x plan](../tools/release-v5.json), distinct native service names,
a separate state directory and a different Compose archive name.
Windows builds use PowerShell 7 (`pwsh.exe`) for the same module environment as native CI.
Run `python tools/check_release_v5.py` in an isolated build environment on
the target platform. It uses a disposable RSA key and deletes the candidate
artifacts at the end. Linux CI builds both local images and checks the
application version. The Compose exercise uses fixture digests only.

For a controlled release, review a clean commit, use an empty output tree and
keep private keys off the build machines. The production steps below require
separate approval. The PR workflow has read-only access and publishes nothing.

1. From the same clean commit on each platform, run
   `python tools/release_v5.py stage OUT PUBLIC.pem`. The export includes the
   public key only. Compare the revision and key fingerprint in
   `OUT/candidate.json` across builders. Build with
   `python OUT/tools/release_v5.py desktop EMPTY_OUTPUT`. Verify the installer
   hash, application version, signing identity, architecture and platform
   signatures before promotion. Rebuild the speaker installers from the same
   export using the existing receiver builders. Verify the bilingual download
   catalog against the actual release assets.
2. Build and inspect the application and updater indexes for amd64 and arm64
   from that export. Verify source revision and runtime version on each.
   Only use the actual immutable registry digests with
   `python OUT/tools/release_v5.py compose EMPTY_KITS APP_DIGEST UPDATER_DIGEST`.
   Verify the YAML and archive image locks. Reject any old-style 5.x ZIP.
3. Use the [offline signing procedure](#stable-feed-operations) below for the four native payloads from the same approved release inventory. Only test and candidate builds use the preview packer.
4. The 5.0 launcher reads the separate updates-v5 branch under stable/PLATFORM/. Publish the content-addressed files first and replace all four signed offers together only after approval. Never reuse a version with different bytes. A Pages rebuild must not replace this channel.
5. On incident, withdraw the faulty offer. Already selected signed builds
   boot offline. Distribute a higher signed fix or use the verified recovery
   backup. With an unavailable or compromised key, disable promotion and
   require an independently verified replacement installer and explicit
   recovery. Never replace the trust anchor through the feed.

## 5.x 候选包演练

Windows 构建使用与原生 CI 一致的 PowerShell 7（`pwsh.exe`）。在隔离的目标系统执行 `python tools/check_release_v5.py`。程序使用一次性密钥，验证安装包、版本及签名后清理临时目录。Linux 还会构建本地镜像。演练所用摘要不能用于正式发布。普通 PR 不会上传正式安装包、写入更新源或修改稳定版。

正式签发时，各平台必须核对同一提交、版本和公钥指纹。先独立核验程序来源，再在可信的隔离签名环境签发。先验证按摘要命名的文件，再同时更新清单和签名。新格式的正式通知按版本签发，无需定期续签。遇到密钥异常时停止发放，使用独立验证的安装包恢复。更新源不能替换受信任公钥。

## Internal release candidates · 内部候选版

On a clean checkout use `python tools/release_v5.py stage OUT PUBLIC.pem --rc 1`,
then run the exported desktop builder in OUT. Keep the resulting receipt with
the installer. Verify the commit, installer and payload hashes, OS, architecture
and public key fingerprint. Keep the private key outside the checkout and OUT.
Sign an RC payload with `--channel candidate` and the exact RC version.
The version panel uses the local preview controls. Only local, matching signed
candidate updates are accepted. Neither stable nor preview feeds are contacted.
Do not publish these files or use the RC to replace a stable household.

内部候选版使用独立服务和数据目录。只用空配置、测试家庭和临时签名密钥。
在版本面板查看本地预览更新。只能应用同一测试公钥签发的更高候选版本。
测试结束后退出候选服务并保留验收记录。不要将候选安装目录用于正式版。

## Phase 11.2 · Offline distribution rehearsal

The [build plan](../tools/release-v5.json) supplies the 5.x version for development previews, numbered candidates and exported builds. The raw checkout retains the maintenance defaults. Never tag or distribute an image built directly from that checkout. Use the staged tree. See the [rehearsal notes](../docs/release-notes/5.0.0.md).

1. Run the full Native preview workflow on one commit. Each runner uses its own disposable test key. A receipt includes the commit, Git tree, run and attempt, native platform, installer size, installer and payload SHA-256, and update key fingerprint. Windows and Linux also build their speaker packages. Only measurements are passed to the aggregate check. The ordinary development preview artifacts remain separate.
2. The Linux runners exercise the application, check the updater CLI, compare exported OCI layers with the tested images and inventory the application sources and notices. The aggregate job constructs local amd64 and arm64 indices from the four descriptors. It checks both NAS templates and the Compose ZIP against the resulting digests and builds both sets of four pages offline. These indices have never been pushed. A registry release still needs independent checks against the actual uploaded images.
3. Download rehearsal.json from the same run for review. It is short-lived evidence, unsuitable for distribution. On a partial failure, rerun **all** jobs. Mixing workflow attempts fails intentionally.
4. Before a future stable switch, follow the [release checklist](release-pipeline-v5.md), review the bilingual notes and guides, approve one production update key, verify the signed feed and test the actual packages. Publish only after approval. The Pages gate requires the V5_UPDATE_KEY_SHA256 repository variable, an exact stable tag and commit tree, and CuckooCue-release.json with matching GitHub file sizes and digests. The fingerprint alone does not authenticate a release. Keep the last successful deployment if any checks fail. No setting is needed to run this rehearsal.

## 5.x 离线发布演练

四个平台必须来自同一次运行、同一提交和同一文件树。演练密钥按平台临时生成，只汇总校验信息。部分任务失败时请重跑整组，避免混用不同批次。应用和更新程序各自生成双架构镜像索引，校验两份 NAS 部署文件、Compose 安装包及中英文共八个下载页。演练索引没有上传到镜像仓库。

验收记录保留三天。演练清单不能用于正式发布。正式切换前仍需确认生产更新公钥、签名更新源、真实镜像及安装包，并按[发布检查表](release-pipeline-v5.md)核对双语安装指南与发布说明。缺件、摘要不符或标签与提交不匹配时，官网构建停止，保留上次成功部署的页面。

## Stable feed operations

These four platform-specific offers serve the original 5.0 launcher. Stop
advancing them after the 5.1.3 bridge. For paired clients use the
[release asset procedure](release-pipeline-v5.md#sign-and-check). Preserve
the frozen bridge and its enrollment history on later promotions.

The signing tool prepares local snapshots only. The app contacts the fixed HTTPS host
raw.githubusercontent.com and path
`/wooo-li/english-listening-community/updates-v5/stable/PLATFORM/offer.json`.
Only a confirmed update requests the matching SHA-256-named .bin in that directory.
One response contains the exact signed manifest and its detached signature.
The client checks the installer's embedded key, platform, protocol, channel,
version, issue time, serial, size and digest. The web UI cannot choose a source or key.

Sign each platform once for a new stable version. Schema 2 requires an `issued`
timestamp and omits `expires`. Online checks reject notices dated more than
five minutes in the future. There is no renewal job or minimum lifetime check.
A published version cannot be replaced or reissued. The only permitted change
to that version is a signed withdrawal.

**Transition from v5.0.0.** Use the last verified snapshot as CURRENT, including
all four signed notices. The offline signer accepts the original seven-day
v5.0.0 notices as history even after expiry and advances the serial. Never reset
the serial or edit signed fields. A legacy notice cannot pass verification as
a live schema 2 offer. The released v5.0.0 client cannot read schema 2. See
[Updates and recovery](../docs/installation-v5.md#updates-and-recovery).

**Offline operator checklist**

- Use an independently reviewed copy of the tools on an isolated machine.
  Keep the encrypted RSA private key outside the checkout, CI, output, release
  attachments and application. Back it up privately. Have the approved public
  key and fingerprint available separately. A replacement key requires a
  trusted reinstall. This procedure does not sign or notarize OS installers.
- Compare the approved SHA-256 of CuckooCue-release.json through an independent
  channel. Verify the commit, tree, release attachments and all four platform
  receipts before approving. Stage exactly the four measured native executables
  under their SHA-256 names with a .bin suffix. Do not run them on the signer.
  Rehearsal receipts are rejected. Each program must fit the 95 MiB delivery cap.
- Run from the approved tools checkout. Paths in capitals stand for local input
  files or directories. NEXT must be a new directory. For the first 5.0.0
  snapshot only, use --initial in place of --previous CURRENT.

~~~sh
python tools/sign_native_feed.py offer --previous CURRENT --key PRIVATE.pem --manifest CuckooCue-release.json --approval APPROVED_SHA256 --payloads PROGRAMS --output NEXT
python tools/sign_native_feed.py verify NEXT --public PUBLIC.pem
~~~

Keep the last approved, complete snapshot as CURRENT. No action is needed
between releases unless you need to stop an active update. For a withdrawal,
use a new STOPPED directory and verify it before publishing.

~~~sh
python tools/sign_native_feed.py withdraw --previous CURRENT --key PRIVATE.pem --output STOPPED
python tools/sign_native_feed.py verify STOPPED --public PUBLIC.pem
~~~

Verify the version, serial, status, issue time and public key fingerprint before
and after a separately authorized promotion. For 5.1 and later also follow the [paired signing checklist](release-pipeline-v5.md#sign-and-check).
Commit only the prepared stable/ and paired/ trees to the dedicated branch. Make the new payloads available before switching
all four notices together. Confirm unauthenticated reads for each architecture.
Do not put the signing key, input folders or CI fixtures on that branch.
If any step fails, keep the last verified snapshot. Never reissue from stale
history. The scripts do not upload, activate a branch or create a release.

Withdrawal publishes a higher signed serial with no downloadable program in
the new snapshot. Keep that snapshot as CURRENT. Issue a higher
version for a fix. The installed service remembers the newest valid notice
under its local lock across restarts. Before downloading and again before
switching, it verifies the online notice. A changed or withdrawn offer stops
the switch. Installed slots still verify their signatures and bytes offline.
Withdrawal cannot recall installed code or guarantee instant visibility through
a cache. A client that has never seen a newer notice or withdrawal can accept
an older signed offer indefinitely if a cache keeps serving it. Compare the
published serial with CURRENT when investigating stale results. A compromised
local account can tamper with its local history. If a signing key is lost or compromised, stop promotion, notify
operators independently and use a separately verified replacement installer.

## 正式更新源的签发与撤回

以下四份独立通知供 5.0 启动器使用，最后一版为 5.1.3。后续版本只更新
[配套签名清单](release-pipeline-v5.md#sign-and-check)，保留原有过渡包和历版签名记录。

正式签发在隔离的签名机上完成。私钥保存在仓库和 CI 之外。先通过独立途径核实发布清单的 SHA-256、对应提交、四个平台的构建记录和公钥指纹，按上面的命令准备更新目录。签名工具只读取已核准的程序文件，不执行它们。首次 5.0.0 使用 --initial，之后必须提供上一次核准的完整目录。普通 PR 使用临时密钥演练，不会发布更新。

从 v5.0.0 之后的首个正式版起，每个版本为每个平台签发一次通知。新格式使用 `schema: 2`，保留签发时间 `issued` 和序号 `serial`，不包含 `expires`。客户端联网检查时会拒绝签发时间超前五分钟以上的通知。无需定期续签，也不再检查剩余有效期。

**接续 v5.0.0** 时，将上次核准的四个平台完整快照作为 `CURRENT`。即使原来的七天通知已过期，离线工具仍可验证其签名并接续序号。请勿手工改写通知或重置序号。旧通知不能作为新格式的有效更新，已发布的 v5.0.0 客户端也不能读取新格式。详见[更新与恢复](../docs/installation-v5.zh-CN.md#更新与恢复)。

**撤回更新** 是同一版本唯一允许的变更。按上面的 `withdraw` 和 `verify` 命令生成并验证撤回快照。使用更高的序号，核实四个平台的版本、状态、签发时间和公钥指纹。经批准后将四份通知一起更新到专用分支，匿名回读并验签。保存撤回快照作为下一次签发的依据，修复版必须使用更高版本号。撤回不会卸载已经安装的程序。

**缓存与重放风险** 客户端在下载和切换前都会重新检查通知，跨重启保存已接受的版本和序号。收到新通知后会拒绝旧通知。如果缓存持续返回旧通知，尚未见过新版或撤回通知的设备仍可能一直接受旧的有效签名。排查时请将线上序号与最近核准的快照比对。若签名密钥丢失或泄露，暂停推送，通过独立渠道通知用户，并使用另行核验的安装包恢复。
