# Windows native preview · Windows 原生预览版

Use a clean x64 Windows guest with an existing Music Assistant. Run the unsigned preview installer only from your own verified build. Approve the installation and open **CuckooCue Server Preview**. The private setup link requires local administrator approval. Select the server or enter its URL, choose **Connect** and authorize in Music Assistant. Create a household account. The service runs under its own identity at boot. The optional speaker is separate and requires an interactive user. Uninstall retains the preview's ProgramData folder. An orphaned directory requires administrator review before another clean install.

请使用隔离的 Windows x64 测试机和已有的 Music Assistant。核对预览包后双击安装，确认管理员授权，再打开「CuckooCue Server Preview」。读取本机私有设置链接需要管理员确认。选择或填写 MA 地址，点击「确认连接」，在 MA 中授权并创建家庭账号。服务随系统启动，本机扬声器仍需单独安装并登录使用。卸载保留预览数据，重新安装前请管理员核对。

Test service startup, logout, restart before login, start-menu reopen, duplicate launch and stop during setup. An automated restart test does not substitute for a full reboot.

## Reopen the control page · 重新打开控制页

Administrator access is for the initial setup link. After setup, open the same shortcut without elevation. The opener checks the local server identity before opening the page. If the address belongs to another service, inspect the installation instead of creating another account.

首次设置链接需要管理员权限。设置完成后，普通用户可用同一快捷方式打开控制页。打开前会核对本机实例身份。端口被其他服务占用时，请先检查原实例，避免重复创建账号。
