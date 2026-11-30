# 英语熏听 · English Listening

[English](README.md) · **简体中文**

选一个播放列表，让家里的网络音箱每天按时播放。每篇听几遍、整组听几轮，都可以自己设置。第二天从上次的位置接着听。家人可以用手机、平板或电脑管理同样的三个计划，界面支持简体中文和英文。

**2.1 版**提供独立的网页控制台，家人共用一个熏听账号。英语熏听用 SQLite 保存每周安排和学习进度。Music Assistant 是负责管理播放列表、发现音箱和传送音频的音乐服务。选好网络音箱并保存每周安排后，就可以关闭浏览器。

## 快速开始

| 在哪里运行熏听？ | 从哪里开始？ |
|---|---|
| 已安装 Docker Desktop 的 Mac | 在 GitHub 点 **Code → Download ZIP** 并解压，或用 Git 克隆仓库。双击 **Install on Mac.command**。[Mac 安装向导](docs/installation.zh-CN.md#mac-安装向导)会查找家里的 Music Assistant，也可以帮你在 Mac 上安装。 |
| Linux 服务器或支持 Docker 的 NAS | 按[安装指南](docs/installation.zh-CN.md#准备主机)用 Docker Compose 部署。可以连接已有的 Music Assistant，也可以在 Linux 主机上新装。熏听控制页的默认端口为 **19098**。 |

打开控制页后，先创建家庭账号。进入「音频库」，选择 Music Assistant 中已有的播放列表，或一次上传多个音频，新建一个播放列表。在「编辑计划」里选好列表和在线音箱，保存后点「立即播放」。要每天定时听，在「每周安排」里启用熏听，设好日期、开始时间和时长，再保存。

## 日常使用

- **重复与续播**　例如列表里有 A、B、C 三篇音频，每篇播放 2 遍、整组播放 2 轮，顺序就是 **AA BB CC → AA BB CC**。系统会记住当前音频、进度、重复次数和轮次。
- **更换音箱**　在「计划设置 → 更换设备」里操作。一个音箱可能同时提供 AirPlay 和 DLNA 等连接方式，每个计划会记住自己的选择。
- **管理音频**　直接编辑 Music Assistant 播放列表，可以一次上传多个文件，也可以选择已有音频。对于支持修改标签的已上传音频，可以逐首编辑标题和专辑。
- **在电脑上临时收听**　选择「本机接收端（当前设备）」并启用声音。收听期间请让控制页保持打开、设备保持唤醒。手机后台和锁屏播放仍是实验功能。
- 每套熏听服务一次播放一个计划，家人共享安排和学习进度。新建计划的定时熏听默认关闭。

「每周安排」会按计划所在时区和启用的日期，估算总内容时长、已完成时长、剩余时长和完成日期。编辑列表、重复次数、轮次或每周安排时，可以在保存前预览结果。快进或回退后，进度会按当前播放位置和页面上的计划设置重新计算。估算以按时完成定时熏听为前提，未计入之后的手动收听、暂停和额外重播。本轮沿用开始时保存的音频顺序。如果缺少音频时长，页面无法给出估算。

## 文档

| 指南 | 内容 |
|---|---|
| [安装指南](docs/installation.zh-CN.md) · [配置参考（英文）](docs/configuration.md) | 首次登录与播放、主机目录、访问令牌、端口和时区 |
| [家庭使用手册](docs/USER_GUIDE.md) | 每周安排、设备切换和播放列表 |
| [QNAP 运维（英文）](docs/deployment-qnap.md) · [日志与诊断（英文）](docs/observability.md) | NAS 配置、备份、升级和故障排查 |
| [独立版架构（英文）](docs/v2-architecture.md) · [2.1 播放列表设计（英文）](docs/design/playlist-management-v2.1.md) | 播放、数据存储、接收端和音频库 |
| [开发指南（英文）](docs/development.md) · [参与贡献（英文）](CONTRIBUTING.md) · [验证记录（英文）](validation/README.md) | 本地测试、浏览器覆盖范围和设备实测 |
| [安全说明（英文）](SECURITY.md) · [许可说明（英文）](LICENSING.md) | 家庭访问、私有数据和再分发 |

当前开发基线为 **2.1.0.dev9**，集成验证使用 Music Assistant 2.10.9。独立版自带网页界面。已有 Home Assistant 部署可参考 [Home Assistant 与 MQTT 指南（英文）](docs/installation-ha.md)。早期部署见 [1.0 基线记录（英文）](docs/release-notes/1.0-baseline.md)。

## 许可证

项目自有源码采用 [Apache-2.0](LICENSE)。与 Mutagen 一起分发的完整应用遵循 [GPLv3 的分发条件](COPYING)。详见[许可与分发说明](LICENSING.md)、[项目声明](NOTICE)和[第三方声明](THIRD_PARTY_NOTICES.md)。安装指南采用从源码构建的方式。
