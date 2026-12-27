# 从 5.0 升级到 5.1

[English](upgrade-from-5.0.md) · [Windows](#windows) · [Mac](#mac) · [Linux](#linux) · [NAS](#nas) · [Docker Compose](#docker-compose)

**如果你最初装的是 5.0.x，即使网页已经显示 5.1，也可能还差一步。** 网页能更新熏听服务，但旧启动器仍留在原设备上。请安装者在运行布谷铃的电脑或 NAS 上操作一次。以后就能在网页里同时更新熏听服务和更新程序。

首次安装就是 5.1 原生版或网页升级版的家庭可以跳过。只用手机控制或只装了扬声器的家人无需操作。3.x 用户请看[迁移指南](migration.zh-CN.md)。

## 先看是否已经完成

点控制页左下角的版本号。若「当前版本」和「更新程序」都显示相同的 5.1 版本，就已经完成。更新程序刚启动时可能要稍等片刻。暂时看不到这一行时，先确认更新程序在线。

![完成示例，当前版本和更新程序都是 v5.1.0](assets/installation/launcher-ready-zh.png)

**开始前**，等本次播放结束，避开下次定时。记下控制页地址、账号和当前进度，备份[家庭数据目录](installation-v5.zh-CN.md#第一次安装)、音频及 Music Assistant 配置。保留原安装和原数据，不要先卸载。下方提示图为新版界面示例，已发布的 v5.1.0 没有「还差一步」提示。

## Windows

先[核对版本并备份](#先看是否已经完成)，等播放结束再操作。

1. 在原电脑打开 [Windows 下载页](https://wooo-li.github.io/english-listening-community/zh/install/)，点 **下载服务器 EXE**。选服务器包，跳过扬声器包。
2. 双击安装包，确认来源和管理员授权，沿用原安装位置。无需先在网页升级。
3. 从开始菜单打开 **CuckooCue Server**，用原账号登录，按文末清单核对。

![Windows 示例，版本面板指向原电脑上的服务器安装步骤](assets/installation/launcher-windows-zh.png)

## Mac

先[核对版本并备份](#先看是否已经完成)，等播放结束再操作。

1. 用当初安装布谷铃的用户登录原来的 Apple 芯片 Mac，在 [Mac 下载页](https://wooo-li.github.io/english-listening-community/zh/install/mac.html)点 **下载服务器 DMG**。
2. 打开 DMG，将 **CuckooCue Server** 拷到「应用程序」替换旧版，双击打开。保留系统保护。如果系统拦截，先停下并核对来源。
3. 安装助手会先备份设置和数据库，再重启服务。若提示正在收听或定时即将开始，请等播放结束后点 **重试**。打开原控制页核对。

## Linux

先[核对版本并备份](#先看是否已经完成)，等播放结束再操作。

用 Docker 安装的家庭请直接看 [Docker Compose](#docker-compose)。

1. 在原 Ubuntu 24.04 主机打开 [Linux 下载页](https://wooo-li.github.io/english-listening-community/zh/install/linux.html)，点 **下载服务器 DEB**。Intel 或 AMD 选 amd64，ARM 选 arm64。
2. 打开 DEB，用软件安装器确认升级和管理员授权。保留已有的 `/var/lib/cuckoocue-server`。无桌面的主机可在下载目录执行 `sudo apt install ./cuckoocue-server_5.1.0_amd64.deb`，将文件名换成实际下载的版本和架构。
3. 打开「布谷铃服务」或原控制页，确认服务已经自动启动。

## NAS

先[核对版本并备份](#先看是否已经完成)，等播放结束再操作。

以下步骤适用于最初导入 **网页升级版 YAML** 的标准项目。手动版和自定义安装请继续用原方式维护。无法确定安装方式时，先让原安装者核对。

1. 打开控制页，点页脚版本号，再点 **立即检查更新**。如果还在 5.0，先在网页完成升级。记下升级后「当前版本」的完整版本号。
2. 打开[该版本的发布页](https://github.com/wooo-li/english-listening-community/releases)，在对应版本的附件中下载 `CuckooCue-NAS-Web-Updates.compose.yaml`。若网页已经是 5.1.0，可[直接下载 v5.1.0 网页升级版 YAML](https://github.com/wooo-li/english-listening-community/releases/download/v5.1.0/CuckooCue-NAS-Web-Updates.compose.yaml)。
3. 在容器管理器打开原项目。核对运行中的熏听服务镜像与 YAML 的 `CC_INITIAL_IMAGE`，版本和 `@sha256` 摘要都要一致。不要拿更新程序的镜像或本地镜像 ID 做比较。若不一致或看不到摘要，请先停在这里。
4. 用新 YAML **更新原项目**，保留原项目名和原来以 `_v5_data`、`_v5_updates` 结尾的两个卷，保持音频和配对挂载不变。不要新建项目或勾选删除数据卷。网页升级版允许更新程序管理主机 Docker。
5. 重新部署，等待服务启动，再打开原来的控制页。

![NAS 示例，保留原项目和数据卷再部署](assets/installation/launcher-container-zh.png)

## Docker Compose

原来使用 `compose.web-updates.yaml` 的家庭，先[核对版本并备份](#先看是否已经完成)，再按 [NAS](#nas) 的前三步升级并核对。下载对应版本的 **Compose ZIP** 并解压到单独目录。用其中的 `compose.web-updates.yaml` 更新原项目，保留两个原有数据卷。在解压后的文件所在目录执行以下命令前，将 `YOUR_PROJECT` 换成原项目名。

```sh
docker compose -p YOUR_PROJECT -f compose.web-updates.yaml up -d
```

使用 `compose.yaml`、手动版 YAML 或自定义更新脚本时，沿用原部署方式，不要同时启动网页升级版。

## 最后核对

- 登录原账号，检查播放列表、计划、曲目位置和熏听历史。若要求重新创建家庭，请停止操作，检查原账号、数据目录或挂载。
- 点页脚版本号，确认「更新程序」和「当前版本」一致。若仍提示「还差一步」，确认刚才更新的是运行服务的原设备，刷新页面后再检查。
- v5.0.0 原生版显示「更新包校验失败」时，旧通知格式可能已不兼容。保留现有数据，直接按上面的 Windows、Mac 或 Linux 步骤安装新版。无需等待网页升级成功。
- 安装失败时保留原数据和备份，参阅[停用与卸载中的恢复说明](installation-v5.zh-CN.md#停用与卸载)。若新服务已写入数据，请先另存当前目录。
