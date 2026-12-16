# Native preview updates

Test builds have no built-in production key. Without an embedded public key, updates are disabled. A build containing a trusted RSA public key uses the existing local preview channel by default. For a controlled lab only, enable the separate preview feed by creating an empty `online.enabled` file in the installation root. Removing it restores local mode. No URL, command, filename, or key is accepted from the web page.

The maintainer prepares a matching signed 5.x executable on each target platform using the same public key as the bootstrap. Use `tools/pack_native_preview.py` with the executable, private signing key path, empty destination and version. Keep the private key offline and out of all bundles. The test feed layout is `preview/<sys.platform>-<platform.machine()>/` under the project site. Publish the content-addressed payload before replacing metadata in an authorized future release. This PR does not upload a feed or change Latest. Refresh signed metadata within seven days. Installed slots continue to validate offline after the offer expires. OS developer signatures are separate.

The panel downloads only metadata before authorization. A click pins a version and digest. Revalidation, timed transfer and progress reporting precede the short cutover window. Only a matching, healthy scheduler may commit. Inspect before repair if neither slot starts. The current preview uses the service's non-admin identity for staging as well as serving. A separate writer and signing-key rotation review remain required before enabling public distribution.

原生预览包默认不附带正式公钥。没有可信公钥时关闭升级。实验环境可在安装目录放置空的 `online.enabled` 文件以启用在线预览，删除后恢复本地模式。只在用户明确点击后下载预览程序。签名、摘要、系统、架构、兼容性和版本需要匹配。没有启用公开测试源，稳定下载页保持不变。

## Reinstall and offline restart

Windows and Linux check the installed launcher before replacing it. A downgrade, missing or different trust anchor, unfinished cutover or unknown protocol requires repair. Older previews without this check must be migrated separately. Key changes require a trusted installer and explicit recovery. The feed cannot authorize its own replacement key. An expired offer cannot be staged again. A previously selected signed payload can still boot offline after expiry.

The installed service checks that its account cannot create files beside the launcher. Program Files and /usr/lib contain the protected bootstrap. Candidate slots are service-owned, verified on each launch and run without elevation. This does not protect state against compromise of the service account or a local administrator.
