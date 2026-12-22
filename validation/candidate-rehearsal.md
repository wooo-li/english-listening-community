# Internal candidate acceptance · 内部候选版验收

The development branch remains on the maintenance source version. The export step injects the requested RC number into an isolated copy. A rehearsal uses a new temporary signing key on each runner. RC2 simulates an upgrade target for RC1 from the same source. Never redistribute these packages or use them to update a household.

开发分支保留维护线源码版本，导出时只在隔离副本中写入候选版号。各台验收机使用独立临时密钥。RC2 来自同一份源码，仅用于验证 RC1 的升级路径。不要分发演练包或用于家庭升级。

## Evidence · 验收依据

- Record the PR merge tree, build commit, platform, version, installer and executable SHA-256, key fingerprint and run link. The Native preview workflow logs receipts and destroys temporary private keys with its working directories. It never uploads the candidate bundles.
- Windows x64 and Ubuntu amd64/arm64 install the RC1 package on disposable hosted runners. Check automatic startup registration, authorization with a simulated Music Assistant, sign-in, service restart and reinstall. macOS arm64 mounts the DMG read-only and checks its code signature and payload. This does not establish notarization or an interactive first launch.
- In separate temporary homes, exercise the installed executable with a simulated paused Plan 3. Verify the same account, instance, configuration, progress, seven seconds of history and backup after an accepted update and after a signed program fails to start. The service restarts without a machine reboot.
- Linux also checks the stable-format container templates and ZIP with fixture digests. The local image runs without networking in an isolated project. Recreate the container and restore a stopped household backup. This does not validate registry pulls or a physical NAS.

记录合并文件树、构建提交、平台、版本、安装包与程序摘要、公钥指纹和运行链接。Windows 和两种 Ubuntu 使用临时验收机安装原包，核对自启注册、模拟授权、登录、服务重启和重装。Mac 只读挂载 DMG 并验证签名与文件，不代表公证或用户首次打开已经通过。另用隔离家庭测试升级和失败回退，核对账号、实例、暂停的计划、完整进度、七秒历史和备份。容器使用演练摘要，在隔离环境验证重建与恢复，不代表已验证真实仓库拉取或实体 NAS。

## Still required · 待完成

Repeat the checks with the exact delivery packages before distributing them. Keep public 3.x updates unchanged. Physical restart, interactive operating-system warnings, listening and production signing remain separate decisions.

实际分发前，用最终交付包重新验收，保留 3.x 公开更新路径。实机重启、系统交互提示、现场试听和正式签名另行确认。
