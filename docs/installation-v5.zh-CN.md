# 布谷铃 5.x 安装指南

[English](installation-v5.md) · **简体中文**

先在[下载页](https://wooo-li.github.io/english-listening-community/zh/install/)核对版本。只有显示 5.x 时才按本文安装。若仍显示 3.x，请使用 [3.x 指南](installation.zh-CN.md)。内部验收只使用维护者提供的独立安装包和测试家庭。

**已有 3.x 家庭？** 请继续打开原来的控制页。即使看到 5.0 提醒，也请勿点「升级」。5.x 不能原地升级，不会导入原账号、计划、进度或音频。请保留原服务和完整备份，勿复用数据目录、卷、项目名或端口。不要让两套定时任务控制同一台音箱。

管理员可以用向导在[独立副本上演练 NAS 自动迁移与回退](nas-migration.zh-CN.md)。正式使用的 3.x 请继续保留。

## 第一次安装

家里只需一台布谷铃服务器。先准备好 Music Assistant，确认可以打开它的网页并授权连接。原生服务不需要 Docker，也不会替你安装 Music Assistant。只想控制播放的家人可以直接使用浏览器。

| 系统 | 安装与打开 | 自启和数据目录 |
| --- | --- | --- |
| Apple 芯片 Mac | 打开 DMG，将 CuckooCue Server 拷到「应用程序」并打开。 | 当前用户登录后启动。保留 `~/Library/Application Support/CuckooCue Server`。 |
| Windows x64 | 双击服务器 EXE，确认管理员授权，从开始菜单打开 CuckooCue Server。 | 开机启动。数据在 `%ProgramData%\CuckooCue Server`。 |
| Ubuntu 24.04，amd64 或 arm64 | 安装与处理器匹配的服务器 DEB，打开「布谷铃服务」。 | 开机启动。数据在 `/var/lib/cuckoocue-server`。 |
| NAS 或其他 Docker 主机 | 见下方[容器安装](#容器安装)。 | 保留原项目和数据卷。 |

打开前核对版本、架构及发布清单 `CuckooCue-release.json` 中的 SHA-256。系统可能提示发布者未知或拦截未公证的应用。请保留系统保护，来源或身份不符时停止。更新签名和操作系统对安装包的验证是两项独立检查。

1. 如果已有服务器，选「打开已有家庭」，填控制页的局域网地址和端口，点「检查并打开」。无桌面的 Ubuntu 可用 `sudo /usr/lib/cuckoocue-server/address` 查看设置链接，用 SSH 将该端口转发到本机相同端口。不要分享设置链接。
2. 第一次安装请选择「创建新家庭」，选择或填写 Music Assistant 地址。想让手机访问时，勾选「允许家庭 Wi-Fi 访问」。勾选「创建独立家庭，使用新的计划和进度。」后点「确认连接」，在 Music Assistant 中授权。
3. 先创建家庭账号，再把控制页网址分享给家人。重新打开同一入口，确认账号、播放列表和计划。若再次要求创建账号，先检查服务和数据目录。

![Mac 服务器首次设置，可打开已有家庭或连接 Music Assistant 创建新家庭](assets/installation/server-v5-zh.png)

只想让电脑出声时，使用 Windows 或 Linux 的「仅让这台电脑当音箱」，选择对应架构的扬声器安装包，连接家里已有的 Music Assistant。它不会创建第二套定时。Mac 的服务器 DMG 不包含独立扬声器安装包。日常播放见[家庭使用手册](USER_GUIDE.md)。

## 容器安装

在可信的家庭网络中，新建独立项目。NAS 用户导入 `CuckooCue-NAS-Web-Updates.compose.yaml`。Linux 用户解压服务器 Compose ZIP，按 `START.txt` 运行 `docker compose -f compose.web-updates.yaml up -d`。这两种方式都会授权更新程序管理主机 Docker。需要手动管理时，选择发布附件中的 `CuckooCue-NAS.compose.yaml` 或 ZIP 中的 `compose.yaml`。

打开主机的 19098 端口，按页面提示完成首次设置。网页升级版请保留项目名和以 `_v5_data`、`_v5_updates` 结尾的数据卷。手动 Compose 默认使用 `./data/v5`。不要手工创建或删除隐藏的归属标记。

## 更新与恢复

点页脚版本号，选择「立即检查更新」。原生服务验证签名通知，容器版检查同一大版本的发布包。先备份数据和音频，等待播放结束，再确认升级。独立扬声器需另行更新。


如果原生正式版显示「更新已撤回」，说明这个版本已停止提供。可以继续使用已安装的版本，稍后点「立即检查更新」查看是否有修复版。撤回不会自动卸载已安装的程序。

如果版本面板提示有新版，点击升级指南会打开目标版本的这一节。请先核对安装方式和备份，再决定是否升级。

内部候选版只接受本机放入的同渠道[签名更新](../validation/native-feed.md)，没有公开更新源。请勿用 3.x 安装包或稳定版更新包覆盖候选版。

卸载或测试升级前，先停止服务，私下备份整个数据目录，保留隐藏文件、访问权限、对应安装包和构建记录。结束试用时，先停用登录项或停止服务，再移除对应的测试应用或软件包，保留数据。需要恢复时，先停服务并另存故障目录，再在原机器、原账号下恢复配套程序和整份备份，核对登录、计划和进度。不要混合两个目录。
