# Native Linux service preview · Linux 原生服务预览版

Use an isolated Ubuntu 24.04 amd64 or arm64 guest with an existing Music Assistant. Install the preview DEB and open **CuckooCue Server Preview**. Approve local access to the setup link. On a headless host, run `sudo /usr/lib/cuckoocue-preview/address` and open its private URL over a same-port SSH loopback tunnel. Select or enter the MA address and choose **Connect**. Approve in MA and create the household account. Select **Allow home Wi-Fi access** only on a trusted network. The system service starts at boot. Package removal retains /var/lib/cuckoocue-preview. Never replace the stable Compose install with this preview.

请在隔离的 Ubuntu 测试机上使用已有的 Music Assistant。安装预览版 DEB，打开「布谷铃服务预览版」，确认本机授权。选择或填写 MA 地址，点「确认连接」，在 MA 中授权后创建家庭账号。仅在可信家庭网络中选择「允许家庭 Wi-Fi 访问」。系统服务会在开机时启动，卸载保留数据。无桌面时，管理员可使用上面的命令并通过同端口 SSH 转发打开本机私有设置链接。不要将链接发给别人。

Acceptance includes fresh setup, service restart, no second household, account and plan preservation. A service restart alone does not establish unattended recovery after a full machine reboot.

## Reopen the control page · 重新打开控制页

Administrator access is for the initial setup link. After setup, open the same shortcut without elevation. The opener checks the local server identity before opening the page. If the address belongs to another service, inspect the installation instead of creating another account.

首次设置链接需要管理员权限。设置完成后，普通用户可用同一快捷方式打开控制页。打开前会核对本机实例身份。端口被其他服务占用时，请先检查原实例，避免重复创建账号。
