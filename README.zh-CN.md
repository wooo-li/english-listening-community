# 布谷铃 · CuckooCue

[English](README.md) · **简体中文** · [布谷铃项目首页](https://wooo-li.github.io/english-listening-community/zh/)

> **已有 3.x 家庭？** 保留原安装和数据，先看[迁移指南](docs/migration.zh-CN.md)。5.x 全新安装不会继承原来的计划和进度。

**布谷铃（CuckooCue）是一款为家庭设计的开源英语熏听软件。** 把它装在家里的电脑或 NAS 上，就能通过 Music Assistant 让音箱定时播放孩子喜欢的英文故事、儿歌和有声书。

如果你想让孩子在早餐时「磨耳朵」，可以在手机、平板或电脑上选好播放列表，让厨房里的 DLNA 音箱每天播一段。关掉控制页也会按时播放，第二天还能从上次的位置接着听。

布谷铃正在持续开发中。你希望它多一个什么功能？家里用起来还有哪里不方便？欢迎在 [GitHub Issues](https://github.com/wooo-li/english-listening-community/issues) 里告诉我们。

**[安装最新稳定版](https://wooo-li.github.io/english-listening-community/zh/install/)** · 选择要安装的系统，再选择安装家庭服务，或让已有电脑当音箱。

从 5.0 升级？即使控制页已显示 5.1，也请[检查是否还需更新启动器](docs/upgrade-from-5.0.zh-CN.md)。

手机上打开「我的计划」，顶部就能看到[正在播放的计划](docs/USER_GUIDE.md#找到正在播放的计划)。点计划名称或封面查看详情，也可以直接暂停播放。电脑上可以勾选收听日，设好每天的开始时间和时长。

<a href="docs/assets/user-guide/mobile-plans.png"><img src="docs/assets/user-guide/mobile-plans.png" alt="手机首页顶部显示正在播放的 Numberblocks 6、暂停播放按钮和下次定时熏听" width="232"></a>
<a href="docs/assets/user-guide/weekly-schedule.png"><img src="docs/assets/user-guide/weekly-schedule.png" alt="电脑上的每周安排，已设为周一至周五早上 7:30 听 15 分钟" width="575"></a>

打开[熏听历史](docs/USER_GUIDE.md#查看熏听历史)，点柱子查看当天每个计划听了多久。再点同一根柱子，返回「每日汇总」。

<a href="docs/assets/user-guide/listening-history.png"><img src="docs/assets/user-guide/listening-history.png" alt="熏听历史显示 12 月 31 日共听了 35 分钟，下方列出三个计划各自的定时和手动时长" width="810"></a>

计划默认跟随播放列表封面，也可以[从 32 张插画里为计划挑选封面](docs/USER_GUIDE.md#更换计划封面)。

## 什么是熏听？

在这个项目里，熏听指的是把孩子愿意听、能跟得上的英语故事放进日常生活，隔些日子再回来听。比如，孩子已经看过一本小熊找雨靴的绘本。早餐时放起英文版，听到 “under the bed”，孩子也许会想起小熊趴在地板上、往床底张望的那幅画。选什么、为什么值得再听，可以从三个角度来想。

- **先听懂故事，再遇见新词。** Stephen Krashen 用 *i+1* 描述「可理解输入」：孩子能借助上下文理解大意，而其中有些表达超出了现有水平。挑故事时，可以看看孩子听到一半能不能猜出小熊接下来会去哪里找。即使有几个词陌生，情节也能给它们提供线索。[Krashen，1982，第 II 章](https://www.sdkrashen.com/content/books/principles_and_practice.pdf)
- **给孩子自己发现规律的机会。** Arthur Reber 在人工语法实验中发现，参与者接触一组字母串后，逐渐对其中的排列规律敏感，即使事先没人讲解规则。这是「内隐学习」的一个例子。亲子共听时，小熊一会儿往床底找，一会儿往桌底找，孩子可以在两个场景里听见同一个 *under*，家长也可以等故事讲完再聊这个词。[Reber，1967](https://www.sciencedirect.com/science/article/pii/S002253716780149X)
- **留一点时间，再听一回。** 艾宾浩斯用重新学会一组音节所省的功夫来研究遗忘；后来的间隔学习实验发现，合适的复习间隔与希望记住多久有关。在家可以先试一个简单的安排：周一一起听，周四再放到小熊找靴子那一段，听听孩子还记得它先找了哪里。[艾宾浩斯，1885，第 VII 章](https://psychclassics.yorku.ca/Ebbinghaus/memory7.htm) · [Cepeda 等，2008](https://digitalcommons.usf.edu/psy_facpub/1766/)

应用记录的是播放位置和收听时长。孩子听懂了多少，可以在一起指图、猜情节和聊故事时慢慢了解。

## 快速开始

给上学日建一个熏听计划时，先选播放列表和音箱，再勾选周一到周五，设好开始时间和时长，例如早上 7:30 开始、每次 15 分钟。想多听几遍，也可以设置每篇播放几次、整个列表循环几轮。

把应用装在一台保持开机的电脑或 NAS 上。它通过 Music Assistant 管理播放列表、连接音箱。家人可以用手机、平板或电脑打开同一个控制页，用中文或英文调整计划、查看进度。

### 从设好计划到音箱响起

![控制页保存计划，布谷铃服务端到点后请求 Music Assistant 播放到网络音箱、服务器端扬声器或控制端浏览器。](docs/assets/playback/playback-zh.svg)

[可编辑的 draw.io 源文件](docs/assets/playback/cuckoocue-playback.drawio)

**可以关掉手机控制页吗？** 用网络音箱或桌面接收端播放时，可以。只要布谷铃和 Music Assistant 保持运行，所选播放设备在线，到了时间就会播放。如果用浏览器临时播放，请保持发声设备上的接收页面打开，并让设备保持唤醒。

### 可以用哪些设备播放？

- **家里的网络音箱**：在计划中选择 Music Assistant 已发现的 DLNA 音箱，例如「客厅 · DLNA」。保存定时安排后，即使关掉手机上的控制页，音箱也会按时播放。
- **电脑自带的扬声器或外接音箱**：在运行家庭服务的电脑或另一台兼容的电脑上安装桌面接收端。配对后，在计划中选这台电脑即可。播放时让电脑保持唤醒、接收端保持运行，浏览器可以关闭。
- **临时用手机、平板或电脑播放**：在想用来听故事的设备上打开控制页，选择「本机接收端（当前设备）」并点「启用声音」，声音就从这台设备播出。收听时请保持页面打开、设备唤醒；手机后台和锁屏播放仍属实验功能。

### 选择安装方式

先看[下载页](https://wooo-li.github.io/english-listening-community/zh/install/)顶部的版本号。若显示 **3.x**，请按 [3.x 安装指南](docs/installation.zh-CN.md)操作。以下适用于 **5.x**。

| 想做什么 | 选择哪一项 |
| --- | --- |
| 第一次安装家庭服务 | 准备好 Music Assistant，在一台保持开机的电脑上安装 **CuckooCue Server**。Windows x64 选 EXE，Apple 芯片 Mac 选 DMG，Ubuntu 选对应处理器的服务器 DEB。[首次设置](docs/installation-v5.zh-CN.md#第一次安装) |
| 用 NAS 或 Docker 主机运行服务 | NAS 导入 YAML，Linux 服务器解压 Compose ZIP。按[容器安装指南](docs/installation-v5.zh-CN.md#容器安装)部署后，打开主机的 19098 端口。 |
| 只让电脑出声 | 给 Windows 或 Linux 桌面安装[扬声器包](docs/installation-v5.zh-CN.md#让电脑当音箱)，配对家里的 Music Assistant。 |
| 只想用手机或电脑控制播放 | 打开家人分享的控制页，用原家庭账号登录，无需安装。 |

完成或取消的计划会归入「历史计划」，可以查看详情，也可以沿用设置创建新计划。可选的中英文语音提示通过选中的音箱播放。

首次打开控制页，填写家庭用户名和密码，确认密码后点「创建账号」。家人以后用这个账号登录。进入「音频库」，选择 Music Assistant 中已有的播放列表，或一次上传多个音频，新建一个播放列表。在「我的计划」点「创建计划」，或从已有计划的「详细信息」进入「编辑计划」。选好列表和在线音箱，保存后点「立即播放」。要定时听，在「每周安排」里打开需要的日期，设好开始时间和时长，再保存。放假时可以在「详细信息」里点「暂停计划」。

## 日常使用

设置每周安排、更换音箱、管理播放列表的完整步骤和界面截图，请看[家庭使用手册](docs/USER_GUIDE.md)。

- **重复与续播**　例如列表里有 A、B、C 三篇音频，每篇播放 2 遍、整组播放 2 轮，顺序就是 **AA BB CC → AA BB CC**。系统会记住当前音频、进度、重复次数和轮次。
- **更换音箱**　在「计划设置 → 更换设备」里操作。一个音箱可能同时提供 AirPlay 和 DLNA 等连接方式，每个计划会记住自己的选择。
- **管理音频**　直接编辑 Music Assistant 播放列表，可以一次上传多个文件，也可以选择已有音频。对于支持修改标签的已上传音频，可以逐首编辑标题和专辑。
- 每套熏听服务一次播放一个计划，家人共享安排和学习进度。新建计划的定时熏听默认关闭。

「每周安排」会按计划所在时区和启用的日期，估算总内容时长、已完成时长、剩余时长和完成日期。编辑列表、重复次数、轮次或每周安排时，可以在保存前预览结果。拖动进度条、用 **选集** 切换音频或点击 **跳过本集** 后，内容进度和预计完成日期会重新计算。只有实际收听的时间才计入本次时长和熏听历史。估算以按时完成定时熏听为前提，未计入之后的手动收听、暂停和额外重播。本轮沿用开始时保存的音频顺序。如果缺少音频时长，页面无法给出估算。

## 文档

| 指南 | 内容 |
|---|---|
| [5.x 安装指南](docs/installation-v5.zh-CN.md) · [3.x 安装指南](docs/installation.zh-CN.md) · [配置参考（英文）](docs/configuration.md) | 首次登录与播放、主机目录、访问令牌、端口和时区 |
| [从 3.x 迁移到 5.x](docs/migration.zh-CN.md) | 如何保留家庭数据、准备备份及核对进度 |
| [家庭使用手册](docs/USER_GUIDE.md) | 每周安排、设备切换和播放列表 |
| [QNAP 运维（英文）](docs/deployment-qnap.md) · [日志与诊断（英文）](docs/observability.md) | NAS 配置、备份、升级和故障排查 |
| [5.x 架构（英文）](docs/architecture-v5.md) · [2.1 播放列表设计（英文）](docs/design/playlist-management-v2.1.md) | 播放、数据存储、接收端和音频库 |
| [开发指南（英文）](docs/development.md) · [参与贡献（英文）](CONTRIBUTING.md) · [验证记录（英文）](validation/README.md) | 本地测试、浏览器覆盖范围和设备实测 |
| [安全说明（英文）](SECURITY.md) · [许可说明（英文）](LICENSING.md) | 家庭访问、私有数据和再分发 |

旧版部署参见 [3.x 服务器主机扬声器指南](docs/installation.zh-CN.md#用服务器主机的扬声器播放)和 [1.0 基线记录（英文）](docs/release-notes/1.0-baseline.md)。

## 许可证

项目自有源码采用 [Apache-2.0](LICENSE)。与 Mutagen 一起分发的完整应用遵循 [GPLv3 的分发条件](COPYING)。详见[许可与分发说明](LICENSING.md)、[项目声明](NOTICE)和[第三方声明](THIRD_PARTY_NOTICES.md)。稳定版附有预构建镜像和对应版本的源码资料。
