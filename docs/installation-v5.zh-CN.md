# 布谷铃 5.x 安装指南

[English](installation-v5.md) · **简体中文**

先在[下载页](https://wooo-li.github.io/english-listening-community/zh/install/)核对版本。只有显示 5.x 时才按本文安装。若仍显示 3.x，请使用 [3.x 指南](installation.zh-CN.md)。内部验收只使用维护者提供的独立安装包和测试家庭。

**已有 3.x 家庭？** 请继续打开原来的控制页。即使看到 5.0 提醒，也请勿点「升级」。5.x 不能原地升级，不会导入原账号、计划、进度或音频。请保留原服务和完整备份，勿复用数据目录、卷、项目名或端口。不要让两套定时任务控制同一台音箱。

请先看[从 3.x 迁移到 5.x](migration.zh-CN.md)。NAS 迁移向导目前只供管理员在隔离副本上演练。

## 第一次安装

家里只需一台布谷铃服务器。先[安装 Music Assistant](https://www.music-assistant.io/installation/) 或使用家中已有的服务，确认可以打开它的网页并授权连接。原生服务不需要 Docker，也不会替你安装 Music Assistant。只想控制播放的家人可以直接使用浏览器。手机登录后，可以[把布谷铃添加到主屏幕](USER_GUIDE.md#添加到手机主屏幕)。

| 系统 | 安装与打开 | 自启和数据目录 |
| --- | --- | --- |
| Apple 芯片 Mac | 打开 DMG，将 CuckooCue Server 拷到「应用程序」并打开。 | 当前用户登录后启动。保留 `~/Library/Application Support/CuckooCue Server`。 |
| Windows x64 | 双击服务器 EXE，确认管理员授权，从开始菜单打开 CuckooCue Server。 | 开机启动。数据在 `%ProgramData%\CuckooCue Server`。 |
| Ubuntu 24.04，amd64 或 arm64 | 安装与处理器匹配的服务器 DEB，打开「布谷铃服务」。 | 开机启动。数据在 `/var/lib/cuckoocue-server`。 |
| NAS 或其他 Docker 主机 | 见下方[容器安装](#容器安装)。 | 保留原项目和数据卷。 |

打开前核对版本、架构及发布清单 `CuckooCue-release.json` 中的 SHA-256。系统可能提示发布者未知或拦截未公证的应用。请保留系统保护，来源或身份不符时停止。更新签名和操作系统对安装包的验证是两项独立检查。

1. 如果已有服务器，选「打开已有家庭」，填控制页的局域网地址和端口，点「检查并打开」。无桌面的 Ubuntu 可用 `sudo /usr/lib/cuckoocue-server/address` 查看设置链接，用 SSH 将该端口转发到本机相同端口。不要分享设置链接。
2. 第一次安装请选择「创建新家庭」，选择或填写 Music Assistant 地址。手机需要访问控制页或 Music Assistant 在另一台设备上时，勾选「允许家庭 Wi-Fi 访问」。如果 Music Assistant 在本机 Docker Desktop 中运行，请勾选对应选项。勾选「创建独立家庭，使用新的计划和进度。」后点「确认连接」，在 Music Assistant 中授权。
3. 先创建家庭账号。开启家庭 Wi-Fi 访问后，给家人分享服务器的局域网地址和控制页实际端口。请勿分享仅本机能打开的 `127.0.0.1` 或首次设置链接。重新打开同一入口，确认账号、播放列表和计划。若再次要求创建账号，先检查服务和数据目录。

![Mac 服务器首次设置，可打开已有家庭或连接 Music Assistant 创建新家庭](assets/installation/server-v5-zh.png)

**5.2 连续播放功能**随 Mac、Windows、Linux 安装包、网页升级包及官方 Docker 镜像提供。服务器启动时会用 FFmpeg 和 FFprobe 静音试解码。已有的 NAS 和 Docker 安装只需正常升级服务器，保留原项目和数据卷，无需修改 YAML 或另装工具。这两个工具是服务器启动的必需组件。如果网页升级时检查失败，系统会保留或恢复旧版。首次安装时若容器提示音频工具缺失或检查失败，请保留数据卷，重新下载官方镜像。仅安装扬声器的电脑无需额外工具。

## 让电脑当音箱

已经有家庭服务时，只需在出声的电脑上安装扬声器包。Mac 的服务器 DMG 不含独立扬声器安装包。

1. Windows x64 打开扬声器 EXE。Ubuntu 桌面安装 `english-listening-receiver` 的 DEB，Intel 或 AMD 选 amd64，ARM 选 arm64，然后打开「布谷铃扬声器」。
2. 勾选 **仅安装接收端**，点 **继续**。选择家里的 Music Assistant 并点 **连接**，或输入地址后点 **连接此地址**。跨电脑配对需要这台电脑信任的 HTTPS 地址。请在 Music Assistant 中授权。
3. 回到布谷铃，在计划的 **播放设备** 旁点 **刷新**，选这台电脑。以后同一用户登录桌面时会自动连接，定时播放期间请保持电脑登录并唤醒。详见[家庭使用手册](USER_GUIDE.md)。

**Windows 连接电视**时，请在出声的电脑上安装新版扬声器包，并在 Windows 声音设置中把电视选为默认输出。接收端会在通过 HDMI 或 DisplayPort 播放时请求保持屏幕唤醒，无需更改电源计划。仅升级布谷铃服务器不会更新独立扬声器包。

## 容器安装

在可信的家庭网络中，新建独立项目。NAS 用户导入 `CuckooCue-NAS-Web-Updates.compose.yaml`。Linux 用户解压服务器 Compose ZIP，按 `START.txt` 运行 `docker compose -f compose.web-updates.yaml up -d`。这两种方式都会授权更新程序管理主机 Docker。需要手动管理时，选择发布附件中的 `CuckooCue-NAS.compose.yaml` 或 ZIP 中的 `compose.yaml`。

首次使用向导时，在浏览器打开 `http://主机局域网地址:19098`，按提示完成设置。端口已占用时先检查现有实例。网页升级版请保留项目名和以 `_v5_data`、`_v5_updates` 结尾的数据卷。NAS 向导还使用 `cuckoocue-v5-wizard-audio` 存放音频和 `cuckoocue-v5-wizard-pairing` 保存配对信息。不要手工创建或删除隐藏的归属标记。

新版容器配置在服务就绪后每 2 分钟检查一次健康状态。Docker Engine 25 及以上版本在启动时会更频繁地检查。网页升级版 NAS 会在更新程序接管后保存新间隔，等下次正常重建服务容器时生效。旧引擎上的既有安装可能保留原间隔。手动维护的 Compose 项目需要更新部署文件才会采用新间隔。这项设置不影响熏听排期和升级请求检查。

### 手动配置 Compose ZIP

仅在需要自定义路径或端口时使用 ZIP 中的 `compose.yaml`。它需要预先配置，不要同时启动网页升级版。

1. 在全新的解压目录中，将 `.env.example` 复制为 `.env`。创建 `./data/v5` 和 `./audio`，将 `app-config.example.json` 复制为 `./data/v5/config.json`。修改 `DATA_DIR` 或 `AUDIO_DIR` 时同步调整实际路径。
2. 在 `.env` 中设置 `PUID` 和 `PGID`，确保服务用户可读写两个目录。仅允许该用户访问数据目录和配置文件。让 Music Assistant 的本地文件系统媒体源指向同一个音频目录。
3. 在 `config.json` 中填写 `ma_url`、私密的 `ma_token`、该媒体源的实例 ID（`provider_id`）、`timezone` 和 `public_url`。后者使用主机局域网地址和 `EL_PORT`（默认 19098）。保留容器内端口 8098、`/data` 和 `/media/english`。
4. 在解压目录执行 `docker compose -f compose.yaml up -d`，打开 `public_url` 创建家庭账号。

## 更新与恢复

**从 5.1.2 升级。** 已启用网页配套升级的家庭可以在版本面板直接升级到 5.1.3。请先等播放结束，备份家庭数据和音频。5.1.3 仍可从原地址下载。此后，签名通知仍在 GitHub 的更新分支，程序文件改从 GitHub Releases 下载，无需手工打开 .bin 文件。NAS 服务器镜像仍从 GHCR 下载。原生 5.2在切换前会自动核验两个音频工具。新版启动检查失败时，系统会恢复上一版。

**原来安装的是 5.0.x？** 请先看[从 5.0 升级到 5.1](upgrade-from-5.0.zh-CN.md)，按安装方式完成一次设置。

**从 5.1 开始配套升级。** 新安装的原生服务和 NAS 网页升级版带有固定启动器。切换前会验证同一份签名清单并备份数据库和设置。熏听服务和更新程序都通过检查后才确认升级。新版启动失败时尝试恢复上一组，确认前中断也会在重启后选回旧版。两组均失败时请保留备份并修复安装。音频需单独备份。固定启动器、Music Assistant、独立扬声器和自定义 Compose 更新脚本仍单独维护。

**已有 5.0 启动器。** 仅升级熏听服务会保留原启动器。原生版请在原电脑上保留数据重新运行一次新安装包。

在 Mac 上，请等收听结束后打开新版 DMG，双击 **CuckooCue Server**。安装助手会备份数据库和设置，短暂重启后台服务，并核对熏听服务和更新程序的版本。若提示「收听正在进行或即将开始」，请在收听结束后点「重试」。如果新版未能启动，安装助手会尝试恢复原启动器。音频仍需单独备份。

标准 NAS 网页升级版请先完成原网页升级，确认服务版本和镜像摘要与新 YAML 一致，再用原项目名和原有两个数据卷重新部署网页升级版 YAML。不要修改镜像锁定值或删除卷。若版本或挂载不同，先停下来核对。手动升级版继续手动维护。

点页脚版本号，选择「立即检查更新」。原生服务验证签名通知，容器版检查同一大版本的发布包。先备份数据和音频，等待播放结束，再确认升级。独立扬声器需另行更新。

**Mac、Windows 和 Linux 原生服务**从 v5.0.1 起，每个版本的更新通知只签发一次，没有到期日。电脑长时间离线后，联网检查更新即可。客户端仍会验证签名和程序文件。

**已安装 v5.0.0 原生服务的家庭**仍使用旧的七天通知。旧通知过期或更新源切换到新格式后，控制页可能显示「更新包校验失败」。现有播放和计划不受影响。请保留当前安装，备份数据，在原电脑上从[官网下载页](https://wooo-li.github.io/english-listening-community/zh/install/)获取对应系统的安装包。NAS 和其他 Docker 安装不受这次变更影响。

容器版显示「当前使用预发布版本」时，可以照常使用，等 5.x 稳定版发布后再检查更新。如果显示「安装包尚未就绪」，请保留当前版本，稍后重试。

如果原生正式版显示「更新已撤回」，说明这个版本已停止提供。可以继续使用已安装的版本，稍后点「立即检查更新」查看是否有修复版。撤回不会自动卸载已安装的程序。

如果版本面板提示有新版，点击升级指南会打开目标版本的这一节。请先核对安装方式和备份，再决定是否升级。

内部候选版只接受本机放入的同渠道[签名更新](../validation/native-feed.md)，没有公开更新源。请勿用 3.x 安装包或稳定版更新包覆盖候选版。

### 更新联网问题

正常联网的家庭不用设置代理。超时、临时断线或服务暂时不可用时，每个下载步骤最多尝试三次。遇到代理认证错误或证书验证错误，请先检查相应设置和设备时间。不要关闭证书验证。签名或文件校验不通过时，停止安装。

- **版本列表、升级配置包、签名清单或更新程序文件**。检查运行服务的设备能否访问 GitHub 和下载站点。能在手机打开 GitHub 不代表后台服务也能访问。
- **Docker 镜像**。检查 Docker 引擎访问 GHCR 的网络和代理。引擎代理和容器内更新程序的代理分别生效。
- **需要代理的家庭**。原生服务优先使用服务环境中的 `CC_UPDATE_PROXY` 或 `HTTPS_PROXY`，也可使用运行账户可见的系统静态代理。支持 HTTP 代理通过 CONNECT 访问 HTTPS 站点及 `NO_PROXY` 例外。只在浏览器中配置的代理、PAC 和 SOCKS 不在支持范围内。
- **NAS 和 Compose**。新版部署文件会传入 Compose 环境里的更新代理和例外列表。若管理器没有继承这些值，可在原项目环境中指定 `CC_UPDATE_PROXY=http://proxy.example:7890`，将示例换成容器可达的代理。不要把密码写进共享 YAML。保留原项目名、挂载和数据卷。需要重建服务时，先备份并避开播放时段。代理只用于对外更新，不改变局域网播放。

这些功能在安装新版本的对应组件后生效。旧更新程序如果无法连接，请先恢复原网络或从[官网](https://wooo-li.github.io/english-listening-community/zh/install/)下载匹配的安装包，按原安装方式升级。不要清空数据或另建家庭。

## 停用与卸载

只想暂时停止定时播放时，在计划详情里选 **暂停计划** 即可。卸载前请等待播放和上传结束，停止对应服务，私下备份整个数据目录、音频和 Music Assistant 配置。保留隐藏文件、权限和匹配的安装包。

| 安装方式 | 如何停用或移除 |
| --- | --- |
| Mac | 在当前用户的终端运行 `launchctl bootout gui/$(id -u)/org.cuckoocue.server`。将 `~/Library/LaunchAgents/org.cuckoocue.server.plist` 移到备份目录，再移除「应用程序」中的 CuckooCue Server。仅移除应用仍可能在登录时启动后台服务。 |
| Windows | 在「服务」中停止 `CuckooCueServer`。备份后，在「设置 → 应用 → 已安装的应用」中卸载 **CuckooCue Server**。 |
| Ubuntu | 停止 `cuckoocue-server.service`，备份后从软件管理器移除 `cuckoocue-server`。 |
| NAS 或 Compose | 先停更新程序，再停对应的熏听服务。网页升级版的熏听服务在以 `-v5-runtime` 结尾的项目中。保留所有数据卷、挂载目录和项目名，不要勾选删除卷。 |
| 仅扬声器 | Windows 在任务计划程序中找到指向当前用户接收端的 `English Listening Receiver …`，禁用并结束它。要卸载时，先备份配对信息，再移除这个任务以及 `%LOCALAPPDATA%\english-listening\receiver` 和 `%LOCALAPPDATA%\CuckooCue\SpeakerSetup` 两个子目录。Ubuntu 以登录用户执行 `systemctl --user disable --now english-listening-receiver.service`，再移除 `english-listening-receiver` 软件包。 |

恢复时先停服务并另存当前目录，在原机器、原账号下恢复配套程序和整份备份。Windows 和 Ubuntu 安装器检测到已有数据但缺少原服务程序时会停止安装。请保留数据，勿清空目录重试。核对账号、计划、曲目位置和历史后再恢复定时。
