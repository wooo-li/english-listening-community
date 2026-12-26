# Windows native preview · Windows 原生预览版

Use a clean x64 Windows guest with an existing Music Assistant. Run the unsigned preview installer only from your own verified build. Approve the installation and open **CuckooCue Server Preview**. The private setup link requires local administrator approval. Select the server or enter its URL, choose **Connect** and authorize in Music Assistant. Create a household account. The service runs under its own identity at boot. The optional speaker is separate and requires an interactive user. Uninstall retains the preview's ProgramData folder. An orphaned directory requires administrator review before another clean install.

请使用隔离的 Windows x64 测试机和已有的 Music Assistant。核对预览包后双击安装，确认管理员授权，再打开「CuckooCue Server Preview」。读取本机私有设置链接需要管理员确认。选择或填写 MA 地址，点击「确认连接」，在 MA 中授权并创建家庭账号。服务随系统启动，本机扬声器仍需单独安装并登录使用。卸载保留预览数据，重新安装前请管理员核对。

Test service startup, logout, restart before login, start-menu reopen, duplicate launch and stop during setup. An automated restart test does not substitute for a full reboot.

## Reopen the control page · 重新打开控制页

Administrator access is for the initial setup link. After setup, open the same shortcut without elevation. The opener checks the local server identity before opening the page. If the address belongs to another service, inspect the installation instead of creating another account.

首次设置链接需要管理员权限。设置完成后，普通用户可用同一快捷方式打开控制页。打开前会核对本机实例身份。端口被其他服务占用时，请先检查原实例，避免重复创建账号。

## System shutdown regression · 系统关机回归

Run `tests/test_windows_shutdown.ps1` on Windows. It exercises the Windows service control handler with a temporary child. Both manual stop and pre-shutdown must wait for a delayed save. An unexpected exit must still trigger the failure path. It does not register a service or restart Windows.

在 Windows 上运行 `tests/test_windows_shutdown.ps1`。测试用临时子进程验证普通停服和系统预关机都会等待延迟保存完成，也验证意外退出仍会进入失败处理。测试不注册服务，也不重启电脑。

**Repeat on every rebuilt Windows candidate.** Use an isolated Windows machine with playback and schedules off. Record the build, account, plans, progress and history. Check a normal service stop and start. Then restart Windows. Confirm orderly service shutdown in the application log, no Service Control Manager 7031 for CuckooCue, a single automatic start before login, matching Server and Updater versions, and unchanged data. Keep event timestamps and the installer digest. The Windows service wrapper ships in the installer. Replacing the server payload alone leaves the old wrapper in place.

**每次重建 Windows 候选包后都要复测。** 在隔离的 Windows 环境关闭定时并确保没有播放。记录构建、账号、计划、进度和历史。先正常停止并启动服务，再重启 Windows。核对应用有正常停止日志、系统没有布谷铃的 7031 事件、登录前只自动启动一次、Server 与 Updater 版本一致且数据不变。保留事件时间和安装包摘要。Windows 服务启动器随安装包交付，单独替换服务程序会保留原启动器。

The first offline v5.1.0 build from f722160 still reported event 7031 during a real restart. The local replacement registered for [Windows pre-shutdown](https://learn.microsoft.com/en-us/windows/win32/services/service-control-handler-function). On Windows 11 x64 it logged a clean stop and restarted before login. No new 7031 appeared, and the test account, three plans, position and listening history matched the backup. Repeat on the sealed build.

基于 f722160 的第一份离线包在整机重启时仍出现 7031。改用 Windows 预关机通知的本地修正版在 Windows 11 x64 上正常停止，并在登录前自动启动。未新增 7031，测试账号、三份计划、进度及熏听历史与备份一致。正式候选包仍需单独复测。
