# 安装布谷铃 · CuckooCue

[English](installation.md) · **简体中文**

> 本文适用于 3.x 安装包。已有家庭请勿覆盖安装 5.x，先看[迁移指南](migration.zh-CN.md)。使用 5.x 安装包请看 [5.x 独立安装指南](installation-v5.zh-CN.md)。

选一台在定时播放期间会保持开机的设备，在[3.x 安装包](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13)下载对应安装包。已有布谷铃的家庭请看[原地升级](#数据保存与升级)。

- **Windows**　下载并双击 [Windows 桌面预览版](#windows-桌面预览版)。
- **Mac**　使用下方的 [Mac 安装向导](#mac-安装向导)。向导会自动查找家里的 Music Assistant，授权后打开熏听控制页。
- **Ubuntu／Debian 桌面或有容器管理器的 NAS**　全新安装可使用[图形安装向导](#linuxnas-首次安装向导)。
- **无桌面的 Linux 服务器**　全新安装请先看[一次部署并启用网页升级](#在-linux-上一次部署并启用网页升级)。需要自定义端口或数据目录时，选[手动配置](#准备主机)。

**家里已经装好布谷铃，只想多一个音箱？** 想让 Windows 或 Linux 电脑播放已有计划，请直接看[让另一台电脑当音箱](#让另一台电脑当音箱)。如果用的是 Mac，请看 [Mac 安装向导](#mac-安装向导)。

## Windows 桌面预览版

1. 下载并双击 [Windows 3.x 安装包](https://github.com/wooo-li/english-listening-community/releases/download/v3.0.13/CuckooCue-Setup-3.0.13-Windows-preview.exe)，点 **安装并打开**。以后在 Windows 开始菜单搜索 **CuckooCue** 就能找到布谷铃。
2. 如果出现 **获取 Docker Desktop**，点它并打开下载的安装程序，按提示完成安装。保留布谷铃窗口，运行组件启动后会自动继续。如果 Windows 提示重启，重新登录后从开始菜单打开布谷铃即可。
3. 在自动打开的浏览器里选择音乐服务。Music Assistant 帮你找到家里的播放列表和音箱。家里已经在用，就点服务名旁的 **连接**，按提示登录。如果没有找到，可以点 **手动输入地址**，填平常打开音乐服务的网址。想在这台电脑新装，就点 **帮我安装**，为音乐服务设置管理员用户名和密码，再点 **创建并连接**。
4. 给家人选一个布谷铃用户名和密码，再输入一次密码，点 **创建账号**，就能看到 **我的计划**。下次从开始菜单打开，会回到同一套计划。

**首次下载**　请保持安装窗口打开。向导会显示正在准备、下载或启动哪个组件，已经等了多久，以及「已下载 / 预计下载量（百分比）」。总量按本机架构计算，Docker 确认已缓存的部分会扣除。总量暂时无法确定时，先显示已知的下载量和用时。点 **帮我安装** 后，浏览器也会显示 Music Assistant 的进度。Docker 首次报告下载量前，向导显示预计大小和「正在等待 Docker 报告下载量」。较小的下载量用 kB 显示，进度不足 1% 时显示 **<1%**。已有缓存的组件可能直接进入启动阶段。

如果默认浏览器没有打开设置页，在向导里点 **使用 Microsoft Edge 打开**。设置完成后，也可以从开始菜单选择 **CuckooCue (Microsoft Edge)**。布谷铃会记住这次选择，下次直接用 Edge 打开。

如果 Docker 提示 **Virtual Machine Platform（虚拟机平台）** 未启用，重新打开 Docker 安装程序，选择 **All-users installation（为所有用户安装）**，请电脑管理员确认，让安装程序启用这个 Windows 功能。

选择 Docker Desktop 默认的 WSL 2 后端时，按提示安装或更新 WSL，如果提示重启，重启后从开始菜单打开 **CuckooCue**。需要管理员权限时，请管理这台电脑的人帮忙。[微软 WSL 安装指南](https://learn.microsoft.com/zh-cn/windows/wsl/install)

如果首次下载一直没有进展，或提示代理连接失败，打开 Docker Desktop 的 **Settings → Resources → Proxies**。网络需要代理时，先打开代理软件，再选择系统代理或填入网络管理员提供的代理地址。如果已经停用代理，清除 Windows 或 Docker 中原来填写的地址。应用设置后，回到布谷铃点 **重试**。[Docker 代理设置](https://docs.docker.com/desktop/settings-and-maintenance/settings/#proxies)

![Windows 安装包的浏览器向导在没有发现音乐服务时显示「帮我安装」和「手动输入地址」。](assets/installation/windows-first-run-zh.png)

试装包尚未签名，Windows 可能会提示发布者未知。这个预览版在当前电脑上打开控制页。要按时播放，请保持电脑唤醒、Docker Desktop 运行。电脑需满足 [Docker Desktop 的 Windows 系统要求](https://docs.docker.com/desktop/setup/install/windows-install/)。

### 在 Windows 上卸载

如果安装包带有后台更新程序，请先在文件资源管理器打开 `shell:startup`，删除 **CuckooCue Update** 快捷方式，再在任务管理器中结束 **CuckooCueUpdate.exe**。

**保留资料，方便以后再用。** 关闭安装向导，在 Docker Desktop 的 **Containers（容器）** 中找到 **cuckoocue-windows**，点整组的停止按钮（■）。在文件资源管理器地址栏输入 `shell:Programs`，删除 **CuckooCue** 快捷方式，以及 **CuckooCue (Microsoft Edge)**（如果有）。保留 Docker 数据卷和 `%LOCALAPPDATA%\CuckooCue` 文件夹，家庭账号、计划、进度和已上传音频都会留在这台电脑上。以后要恢复，先在 Docker Desktop 启动同一组容器（▶），再运行 Windows 安装包即可恢复开始菜单入口。

**彻底卸载并删除这套安装的数据。** 先备份要保留的资料。通过 **帮我安装** 创建的 Music Assistant 数据库也会一同删除。通过地址连接的已有 Music Assistant 是独立的。

1. 关闭安装向导，打开 Docker Desktop → **Containers（容器）**，停止并删除 **cuckoocue-windows** 这一组。
2. 打开 **Volumes（数据卷）**，逐一删除这组中存在的以下数据卷：`cuckoocue-windows_data`（家庭账号、计划和进度）、`cuckoocue-windows_audio`（已上传音频）、`cuckoocue-windows_music`（本机安装的 Music Assistant）、`cuckoocue-windows_pairing`（本机音乐服务身份）。
3. 按上文移除开始菜单快捷方式，在文件资源管理器地址栏输入 `%LOCALAPPDATA%`，删除其中的 **CuckooCue** 文件夹。Docker Desktop 和 WSL 可以继续使用。

## Linux／NAS 首次安装向导

准备一台可持续开机的主机，先安装并启动 Docker 和 Compose。此向导用于全新安装，控制页使用端口 **19098**。请在可信的家庭网络内完成首次设置。现有实例请按本指南的升级步骤操作。请从[3.x 安装包](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13)下载与你的主机对应的文件。

![Ubuntu 浏览器中的首次安装向导，在没有发现音乐服务时可选择「帮我安装」或「手动输入地址」。](assets/installation/linux-nas-first-run-zh.png)

1. **按主机类型打开布谷铃安装向导。**

   - **Ubuntu／Debian 桌面**：下载发布附件中以 `CuckooCue-Linux-` 开头的 DEB，双击安装，从应用菜单打开「布谷铃安装向导」。系统可能要求管理员确认。
   - **NAS**：下载 [3.x NAS 部署文件](https://github.com/wooo-li/english-listening-community/releases/download/v3.0.13/CuckooCue-NAS-Web-Updates.compose.yaml)，在容器管理器中创建应用，输入项目名，导入文件并部署。然后打开 `http://你的NAS地址:19098`。NAS 需要支持 Compose、主机网络和命名卷。
     - **管理员需要手动升级时**，可在 GitHub 发行版的附件中下载 `CuckooCue-NAS.compose.yaml`。布谷铃检查新版。管理员用容器管理器升级。此文件无需 Docker 管理接口权限。
     - **网页一键升级** · `CuckooCue-NAS-Web-Updates.compose.yaml`。**部署这个文件即授权独立更新程序管理本机 Docker。** 向导会随之启动；有新版时，登录的家庭用户可以点页脚版本号，再点 **升级到 v…**。发现新版或重启 NAS 都不会自动发起升级。如果所选发行版只提供手动版，可以直接使用手动版。

     网页升级版要求容器管理器允许更新程序连接本机 Unix 套接字 `/var/run/docker.sock`。这个接口通常能控制其他容器，并可能取得 NAS 主机的管理员级访问权限。请从布谷铃官方发行版取得部署文件。只有更新程序挂载这个接口，布谷铃控制页和 Music Assistant 都不挂载。部署后无需 SSH、额外输入管理员密码或单独设置开机任务。

2. **在向导里选择如何连接 Music Assistant。**

   - **家里已有 Music Assistant**：向导会查找音乐服务。点击带服务名的「连接」，在 Music Assistant 的页面登录，浏览器会自动返回布谷铃。如果没有找到，点「手动输入地址」，填入平时打开音乐服务的网址。可直接使用已有播放列表；上传本地文件需让已有 MA 与布谷铃共享音频目录。
   - **家里还没有 Music Assistant**：点「帮我安装」。通过 Ubuntu／Debian 桌面 DEB 安装时，向导会自动启动新服务。通过 NAS 或 Linux 网页升级 YAML 安装时，点「下载音乐服务部署文件」，把它导入为第二个项目，部署完成后回到向导点「已部署，继续」。为新服务设置管理员用户名和密码，点「创建并连接」。向导会配置共享音频库。此路径要求主机的 MA 默认端口 8095 可用。

3. **创建布谷铃家庭账号。** 在自动打开的「设置布谷铃」页填写家庭用户名、密码和确认密码，点「创建账号」。之后家人用这组家庭账号打开控制页。音乐服务管理员账号只在管理 Music Assistant 时使用。

## Mac 安装向导

**要在这台 Mac 上运行熏听服务器**，请在向导选择「设置或打开熏听服务器」，按以下步骤安装。

1. 安装并启动 Docker Desktop，确保其命令行工具可用。如果还没有安装文件，请从[3.x 安装包](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13)下载 Mac 向导 ZIP 并解压。
2. 双击 **Install on Mac.command**。源码启动器使用 Mac 自带路径 `/usr/bin/python3`。如果 macOS 提示安装命令行工具（Command Line Tools），完成安装后再次双击启动器。
3. 向导找到 Music Assistant 后，核对服务名称，确认连接，再在 Music Assistant 的授权页登录。如果家里还没有这项服务，查找结束后可以选「帮我安装」。
4. 向导会下载并启动对应版本的布谷铃镜像，自动打开控制页。填写家庭用户名、密码并确认密码，点「创建账号」。

**已有 Music Assistant，但向导没找到。** 点「帮我安装」旁的「手动输入地址」，填入平常打开 Music Assistant 的网址，再点「检查地址」。只填主机名时默认使用端口 8095。如果平常的网址有其他端口，请一并填写。检查失败时可直接修改。确认显示的服务名称后，再到授权页登录。

**需要在这台 Mac 上新装 Music Assistant。** 点「帮我安装」。下载并启动后，为新的 Music Assistant 管理员设置用户名和密码，点「创建并连接」。向导会为共享音频目录配置本地音乐库，启动英语熏听，并打开家庭账号创建页。请保存这两组账号：Music Assistant 管理员账号用于管理音乐服务，熏听家庭账号用于登录控制页。

**发现音箱。** 向导安装的 Music Assistant 使用专用 Docker Compose 网络和独立数据卷。管理端口绑定在 Mac 的本机回环地址上，音频流端口则绑定在家庭局域网地址上。随该实例安装的登录代理会在家庭网络上发现 DLNA 音箱。首次启动请稍等片刻，让设备完成注册。如果音箱稍后才开机，到「计划设置 → 更换设备 → 刷新」查看。安装中断时，从原目录重新打开向导即可继续。

**让家人的手机访问。** 安装器默认勾选「登录 Mac 后自动启动熏听」，控制页默认仅供本机访问。勾选「允许家庭 Wi-Fi 访问」后，让 iPhone 和 Mac 接入同一个局域网，并保持 Mac 开机。请先在 Mac 打开的控制页创建家庭账号，再回到向导。确认账号已创建后，二维码会自动出现；已有账号时可直接看到二维码。用 iPhone 相机扫码，在 Safari 打开控制页，用熏听家庭账号登录。要把图标放到桌面，点「分享 → 添加到主屏幕 → 添加」；如果有「作为网页 App 打开」选项，可以启用。二维码只包含控制页地址。Mac 地址变化时，重新打开向导即可查看新二维码；取消勾选即可关闭家庭 Wi-Fi 访问。本机回环地址仍可使用。

**再次打开与上传音频。** 重新打开向导会进入同一个安装实例。配置、SQLite 数据库、音频目录和构建日志位于 `~/Library/Application Support/English Listening/standalone`。如果是向导新装的 Music Assistant，到「音频库 → 新建播放列表 → 上传音频文件」，可以一次选多个文件并保存。连接已有 Music Assistant 时，可直接选它的播放列表和音箱；要上传音频，请按下文配置共享目录和文件系统提供方。用 Compose 部署也可以让家人通过局域网打开控制页。

**家里的 NAS 或另一台电脑已经运行熏听？** 要让 Apple 芯片 Mac 当音箱，双击 **Install on Mac.command**，选「将这台 Mac 用作音箱」。选择家庭 Music Assistant，或输入它的 HTTPS 地址，然后用 Music Assistant 管理员账号登录。如果发现的是另一台机器的 HTTP 地址，填入证书受这台 Mac 信任的 HTTPS 地址。只有管理员改过 Sendspin 端口时才需要展开「高级设置」，默认端口是 8927。

看到「扬声器已就绪」后，在原有家庭熏听控制页打开「计划设置 → 更换设备」，按电脑名称选择这台 Mac 并保存。音箱 Mac 无需安装 Docker，接收端会在用户登录时启动，关闭浏览器后仍可接收音频。定时熏听期间请让 Mac 保持唤醒。

<a id="只在-windows-或-linux-上安装接收端"></a>

## 让另一台电脑当音箱

例如，家里的 NAS 已经运行布谷铃和 Music Assistant，你想让书房的电脑到点讲故事。只需给书房电脑装一个**桌面接收端**。它在后台把家庭 Music Assistant 发来的音频送到这台电脑的扬声器，计划仍由原来的服务器管理。设置好后就可以关掉浏览器。

1. **Windows x64**：在要发声的电脑上下载并双击 [3.x 扬声器 EXE](https://github.com/wooo-li/english-listening-community/releases/download/v3.0.13/CuckooCue-Speaker-Setup-3.0.13-Windows-x64.exe)。包内已附播放器和 Python，无需安装 Docker。要搭建家庭服务器，请使用本指南开头的 Windows 桌面安装包。
   **Debian／Ubuntu 桌面**：从 [3.x 发布附件](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13)选择以 `english-listening-receiver_` 开头的安装包。Intel 或 AMD 电脑选 **amd64**，ARM 电脑选 **arm64**。双击 DEB 并点安装，按系统提示输入桌面管理员密码，再从应用菜单打开「布谷铃扬声器」。

   接收端需要 glibc 2.38 或更新版本，以及 systemd 用户会话。
2. 勾选「仅安装接收端」，点「继续」。输入家庭 Music Assistant 的 HTTPS 地址，点「连接此地址」。证书须受这台电脑信任。如果 MA 就在同一台电脑上，可用 HTTP 回环地址。只有改过 Sendspin 端口才需要打开「高级设置」。
3. 在 Music Assistant 页面用管理员账号登录。向导会检查默认音频输出、配对并启动接收端。看到「扬声器已就绪」后即可关闭安装页，在原有家庭控制页的「计划设置 → 更换设备」里按电脑名称选择音箱。

在 Ubuntu 24.04.5 上，amd64 和 arm64 都已验证：同一用户重新登录后，原来的扬声器会自动上线，无需重新配对。[查看两种架构的验收记录](../validation/linux-speaker-installer.zh-CN.md)

Windows 使用当前用户的登录任务，Linux 使用 systemd 用户服务。熏听期间请保持桌面用户已登录、电脑已唤醒。如需更换家庭 MA，重新打开向导，确认新身份并重新授权。

## 手动安装（Docker Compose）

如果安装向导已经打开了布谷铃控制页，可以直接跳到[登录并首次播放](#登录并首次播放)。

### 在 Linux 上一次部署并启用网页升级

全新安装时，如果解压后的 Compose ZIP 含有 `compose.web-updates.yaml`，在该目录运行一次：

```sh
docker compose -f compose.web-updates.yaml up -d
```

在家庭网络的浏览器里打开 `http://主机地址:19098`，将「主机地址」换成装布谷铃的 Linux 主机地址。连接已有的 Music Assistant，或按[首次安装向导](#linuxnas-首次安装向导)下载音乐服务部署文件。在无桌面 Linux 上，把下载的文件放到服务器，在它所在的目录运行 `docker compose -f Music-Assistant.compose.yaml up -d`，再回到向导继续。创建家庭账号后即可打开控制页。更新程序会随 Docker 启动。以后有新版时，登录控制页，点页脚版本号，再点「升级」。无需另外注册后台任务。

这份文件与 NAS 网页升级版相同。**部署即授权更新程序访问本机 Docker 管理接口**，它可以控制其他容器，通常具有主机管理员级权限。此方式使用主机网络和 Docker 命名卷。如果你已有使用 `./data/standalone` 或自定义端口的安装，请继续沿用原项目和数据目录，参见[数据保存与升级](#数据保存与升级)。需要自行指定目录、端口或保留手动升级时，按下面的步骤使用 `compose.yaml`。

### 准备主机

在主机上启动 Docker 和 Compose，从发布页下载并解压 **CuckooCue-Compose** ZIP。在解压后含有 `compose.yaml` 的目录中打开终端，再运行以下命令。

```sh
mkdir -p audio
(
  umask 077
  mkdir -p data/standalone
  cp .env.example .env
  cp app-config.example.json data/standalone/config.json
)
id -u
id -g
```

让私有数据目录和配置文件仅对服务所有者开放，目录权限设为 `0700`，配置文件为 `0600`。编辑 `.env`：

| 设置 | 填什么 |
|---|---|
| `PUID`、`PGID` | 填写拥有私有数据并能写入音频目录的账号 UID 和 GID。上面的 `id` 命令显示当前账号的值。 |
| `TZ` | 每周安排使用的 IANA 时区，例如 `Asia/Singapore`。 |
| `AUDIO_DIR` | 主机上与 Music Assistant 共享的音频目录。熏听服务需要读写权限。Music Assistant 需要读取文件和遍历目录的权限，包括之后新上传的文件。 |
| `DATA_DIR` | 默认使用 `./data/standalone`。如果修改了这个路径，请把 `config.json` 放在所选目录中，并在后续步骤中使用相应路径。 |

<a id="连接-music-assistant"></a>

### 连接已有 Music Assistant 或在 Linux 上新装

**使用已有的 Music Assistant。** 填写熏听容器可以访问的 Music Assistant 局域网主机名或 IP 地址和端口，通常为 8095。容器中的 `localhost` 指向熏听容器本身。已有播放列表由 Music Assistant 提供音频流。跨两台主机上传音频时，要在两台主机上挂载同一个网络共享，并让 `AUDIO_DIR` 和 Music Assistant 的文件系统提供方指向这份共享。只在两台主机上创建同名目录，文件不会自动共享。

**在新的 Linux 主机上启动 Music Assistant。** 可选的 Compose 配置使用主机网络发现音箱，并把共享音频目录挂载为 `/media/english`。在私有 `.env` 中加入 `COMPOSE_FILE=compose.yaml:compose.ma.yaml`，后续 Compose 命令就会管理这两个服务。使用示例路径时，运行：

```sh
mkdir -p data/music-assistant
docker compose up -d music-assistant
```

通过端口 **8095** 打开 Music Assistant，完成首次设置。

在 Music Assistant 中为共享音频目录配置本地文件系统提供方（**local filesystem**）。如果 Music Assistant 也在 Docker 中运行，在它的容器中同样把该目录挂载为 `/media/english`。找到提供方的实例 ID（通常以 `filesystem_local--` 开头），并创建 Music Assistant 访问令牌。确认目标音箱已出现在 Music Assistant 中并能正常播放。

编辑私有的 `config.json`：

| 字段 | 填什么 |
|---|---|
| `ma_url` | 熏听服务可以访问的 Music Assistant 地址，例如 `http://music.example:8095`。请将示例主机名替换为实际地址。 |
| `ma_token` | 该 Music Assistant 服务的访问令牌。 |
| `provider_id` | 上一步找到的本地文件系统提供方实例 ID。 |
| `public_url` | 家人实际打开的完整控制页地址，包括协议和端口，例如 `http://listening.example:19098`。登录时会校验这个来源地址。 |
| `timezone` | 每周安排和跨日结算使用的 IANA 时区，与 `TZ` 保持一致。 |

将 `auth_mode` 保持为 `local`，`mqtt` 保持为 `{}`，容器内部端口保持为 `8098`。Compose 默认通过主机端口 `19098` 提供服务。如果在 `.env` 中修改了 `EL_PORT`，请同步更新 `public_url`。稍后可以在控制页选择音箱。

### 下载、检查并启动

```sh
docker compose config --quiet
docker compose pull listening-service
docker compose run --rm --no-deps listening-service python -m listening --config /data/config.json --check
docker compose up -d listening-service
docker compose ps
curl -fsS http://localhost:19098/health
```

官方镜像支持 amd64 和 arm64，公开下载无需登录 GitHub。若下载失败，请检查主机能否访问 ghcr.io，然后重新运行拉取命令。

健康检查使用实际对外开放的端口。如果 `EL_BIND_ADDRESS` 绑定到特定局域网地址，检查时也请使用该地址。成功响应会包含应用版本。如果启动失败，运行 `docker compose logs --tail=80 listening-service`，检查挂载目录的所有者、文件权限，以及 JSON 中是否还有未替换的占位值。配置检查会验证设置和文件系统访问；下一步的首次播放可验证 Music Assistant 连接。

首次设置完成后，`/health` 会检查定时任务是否在运行、最近是否完成过一轮检查。刚启动时如果短暂返回 HTTP 503，可能是首轮检查还没结束，请稍等几秒再试。定时任务异常退出或单轮检查超时时，服务会自动重启并读取上次保存的进度。如果持续报错，请先查看服务日志再尝试播放。

如果暂停后续播、换曲或开始新一轮时进度异常，请在 **导出诊断** 的记录中查看 `playback.position`。`ahead` 和 `behind` 表示读数跳变，`stalled` 表示位置暂时没有推进，`recovered` 表示读数恢复。若页面卡住，可对照 `http.slow_poll` 检查服务端响应耗时。播放器报告的速度不能证明实际出声速度。

如果定时播放延迟或重启后进度异常，请尽快在控制页底部点击 **导出诊断**。按计划和会话编号查找记录。

- 查看 `schedule_start_requested` 的 `delay_seconds`，结合 `schedule_deferred` 判断是否在等其他计划。查 `scheduler.lock_wait` 和 `scheduler.slow_phase` 可以区分等待操作锁和具体步骤耗时。
- 查 `scheduler.failed` 和 `service.restart_requested`，再用下一次启动的 `previous_run_id` 对照上次的 `run_id`。出现 `scheduler.ready` 说明调度已完成一轮检查。
- 查 `checkpoint_failed`，只有 `outcome` 为 `rolled_back` 才确认执行了回滚。对比本次尝试写入的 `attempted_position_seconds` 和重启后 `recovery_pending` 中的 `position_seconds`。突然断电或磁盘写满时，最后一条日志可能没有留下。详见[日志与诊断](observability.md)。

## 登录并首次播放

1. 在浏览器打开 `public_url` 配置的完整地址。在「设置布谷铃」页填写家庭用户名、密码（8 至 128 个字符），确认密码后点「创建账号」。能访问这个新实例的人都可以先创建唯一的家庭账号，请在分享地址前完成这一步。
2. 打开「音频库」。选一个已有的 Music Assistant 播放列表，或点「新建播放列表」，上传音频并保存。也可以用「选择已有音频」添加曲目。
3. 在「我的计划」点「创建计划」，或从已有计划的「详细信息」进入「编辑计划」。选好播放列表和在线音箱，再点「保存计划」。点「立即播放」，确认音箱发声。如果设备离线，等它上线后点「重试播放」。
4. 在「编辑计划 → 每周安排」中打开需要定时熏听的日期，设好开始时间和时长并保存。在控制页核对下次播放时间。

播放次数、本机接收端和每日操作见[家庭使用手册](USER_GUIDE.md)。

## 数据保存与升级

**请勿从 3.x 原地升级到 5.x。** 请保留原服务、数据卷和备份。参见[迁移指南](migration.zh-CN.md)和 [5.x 独立安装](installation-v5.zh-CN.md)。

以下步骤仅适用于 3.x 系列内的更新。使用 v3.0.13 时，控制页遇到更高的大版本会显示「查看迁移指南」。

如果当前控制页支持版本提醒，点页脚版本号即可与最新稳定版比较，查看升级建议。选择 **立即检查更新** 可马上刷新结果。详见[家庭使用手册](USER_GUIDE.md#查看版本和升级建议)。

使用含后台更新程序的 Mac ZIP、Windows EXE 或 Ubuntu／Debian DEB 安装后，点控制页页脚的版本号即可查看新版。Mac 和 Windows 的更新程序会在安装用户登录后启动，Ubuntu／Debian 的更新程序会在开机时启动。待 Docker 和控制页就绪，登录家庭账号，点 **升级到 v…** 才会下载和安装该版本。Windows 登录后还需要 Docker Desktop 运行。已发布的 v3.0.6 安装包没有自动注册更新程序，也没有附带网页升级 YAML；请按原安装方式升级。离线预览 DMG 和手动部署的实例同样沿用原安装方式。

等本次播放结束，备份家庭数据和上传的音频，再按原来的安装方式升级。升级后可在控制页页脚查看版本号，并打开已有计划核对进度。

- **Windows 桌面向导**：退出打开的安装向导，用原来的 Windows 用户双击新版 EXE，点 **安装并打开**。向导会复用这台电脑上已有的端口和 Docker 数据卷。以后仍可从开始菜单打开 **CuckooCue**。
- **Ubuntu／Debian 桌面向导**：用系统软件安装器安装新版 DEB，然后从应用菜单打开 **布谷铃安装向导**。启动器会用新版镜像启动原来的项目。
- **Linux Compose ZIP 或 NAS 的网页升级版**（`compose.web-updates.yaml` 或 `CuckooCue-NAS-Web-Updates.compose.yaml`）：点页脚版本号，选择 **升级到 v…**。容器管理器中，导入的项目运行更新程序，它另外管理一个项目名以 `-runtime` 结尾的布谷铃服务。重新部署时使用原项目名、原更新状态卷和原家庭数据卷；状态卷保存已经确认的镜像版本。不要删除卷，也不要单独重新部署 `-runtime` 项目。Music Assistant 独立运行。
- **NAS 手动升级版**：在容器管理器中编辑原来的布谷铃项目，用新版 `CuckooCue-NAS.compose.yaml` 更新部署定义后重新部署。沿用原项目名和数据卷，保留单独的 Music Assistant 项目。如果容器管理器只允许新建项目，请先确认它能复用原有数据卷再继续。

**为已有的手动 Compose 安装启用网页升级**

安装者先用原安装方式更新到含此功能的版本。在 Docker 主机上，用原 Docker 用户将下面的命令设为常驻启动任务。将两个路径换成安装包和原 Compose 项目的绝对路径。需要类 Unix 系统、Python 3.9 或更高版本、Docker Compose、原 `.env` 文件和官方布谷铃镜像。

    python3 /path/to/kit/tools/compose_update_worker.py /path/to/original-compose-project

启用后，已登录家庭账号的用户可以从页脚更新布谷铃。更新程序沿用原数据目录，上一版环境文件保存在项目的 `.cuckoocue-updater/before.env`，配置和数据库备份保存在私有数据目录的 `pre-upgrade-*` 中。自定义镜像及不兼容的数据迁移请按原安装方式升级。

**已有 Mac 向导实例：** 下载并解压新版 Mac 向导，双击启动器，选择服务器，再点「打开或升级到」所列版本。原有家庭账号、计划、进度和音频目录由同一实例继续使用。

**已有标准 Linux／NAS Compose 实例（含 v3.0.1）：** 将新版 Compose 安装包解压到单独目录。等当前播放结束，在原来运行服务的目录、使用相同的 Compose 项目和环境执行：

```sh
sh /path/to/new-kit/tools/upgrade-compose.sh
```

升级工具先拉取并检查镜像，保留旧版环境文件，在数据目录内备份配置和 SQLite 数据库，然后只重建布谷铃服务。脚本会报告自定义镜像配置，请由维护者核对后升级。播放期间或距下次定时不足五分钟时请稍后重试。

私有数据目录中保存 `config.json`、家庭账号，以及记录学习进度和计划安排的 SQLite 数据库。音频文件保存在共享音频目录中。升级前请备份私有配置，并制作一份一致的 SQLite 数据库备份。保留原音频目录，重建服务时沿用原来的挂载目录和 Compose 项目。同一数据库只能由一个运行中的熏听实例写入。详见[配置参考（英文）](configuration.md)和 [NAS 备份与恢复（英文）](deployment-qnap.md)。

如果已有部署使用独立的 `compose.v2-dev.yaml`，升级时沿用原项目名、`EL_V2_DATA_DIR` 和端口。如果独立版示例使用的端口已被占用，请为 `EL_PORT` 选择空闲端口。

## 重置家庭账号密码

### 在 Docker 主机上操作

使用手动版 `compose.yaml` 时，进入原来启动服务的目录，用原项目生成一次性重置码：

```sh
docker compose exec listening-service python -m listening --reset-password
```

Linux 或 NAS 网页升级版的布谷铃容器在以 `-runtime` 结尾的项目里。用 `docker ps` 找到该项目的 `listening-service` 容器，执行 `docker exec -it 容器名 python -m listening --reset-password`。使用图形化容器管理工具时，也可以打开该容器的终端，执行下面的命令。

### 在容器终端中操作

```sh
python -m listening --reset-password
```

### 使用重置码

把显示的重置码私下交给家人。打开熏听登录页，点「忘记密码？」，输入重置码，再输入两次新密码。之后用原来的用户名和新密码登录。

重置码在 15 分钟后过期。再次运行命令会替换之前的重置码。成功重置密码后，已登录的会话会退出，计划、学习进度和播放列表保留。

## Mac 原生 Server 预览版（仅供本地测试）

此节仅供维护者测试原生预览版。正式版请看 [5.x 安装指南](installation-v5.zh-CN.md)。已有布谷铃的家庭请直接打开原控制页，避免创建两套定时。如果需要新装 Music Assistant，请使用标准 Mac 安装向导。

在独立的测试账号下打开 **CuckooCue Server**，选择或输入已有 Music Assistant 的地址，点 **确认连接**，在 Music Assistant 中授权。若 MA 使用本机回环地址并运行在 Docker Desktop 中，勾选对应选项，让它能取回提示音。默认只在这台 Mac 上访问。选择 **允许家庭 Wi-Fi 访问** 后，请先在 Mac 上创建家庭账号，再从手机登录。

已有布谷铃时，选 **打开已有家庭**，填控制页的局域网 IP 和端口即可。向导会先检查本机默认端口，其他端口需手动填写。只想在电脑上听，选 **仅让这台电脑当音箱** 进入扬声器下载页。只有首次安装或需要独立的定时服务时才选 **创建新家庭**。勾选「创建独立家庭，使用新的计划和进度。」后点 **确认连接**。新家庭不会导入 3.x 的账号、音频文件或音箱绑定。

![Mac 原生预览版提供三个入口，创建新家庭时需勾选独立家庭确认框](assets/installation/native-mac-zh.png)

系统服务预览版请看 [Linux 安装](../validation/native-linux.md) 和 [Windows 安装](../validation/native-windows.md)。单独启用的「在线预览版」使用独立签名测试源，不影响稳定版下载。下图为默认的本地模式。

**正在使用 3.x？** 请保留当前安装和数据。原生预览版会单独创建家庭。需要用隔离副本测试时，请看[离线迁移与恢复说明](../validation/native-handoff.md)。不要给同一个家庭同时运行两套定时服务。

**测试升级**　点页脚版本号查看「本地预览版」。只有提供了匹配的签名测试包时才能点 **升级到 v…**。更新程序会等到允许切换时备份，再检查新版调度服务。若播放占用，请稍后重试。启动失败会尝试恢复上个版本。这里不会查询或发布 GitHub 正式版。

![中文版本面板显示本地预览包和升级按钮](assets/installation/preview-update-zh.png)

预览程序自带 Python，连接其他机器上的 MA 时无需在 Mac 安装 Docker。账号、设置与进度保存在 `~/Library/Application Support/CuckooCue Preview`。登录后服务自动启动。关闭控制页不影响网络音箱定时播放，请保持 Mac 唤醒。音频库可以使用 MA 中的已有音频，上传须先验证共享目录。此预览版不接管现有安装。

维护者可在独立 Python 3.13 环境安装项目依赖和 PyInstaller 6，运行 `python tools/build_native_mac.py dist/native`。生成的应用仅供本地验证，未做公开分发公证。

## 构建 Mac 预览安装包（维护者）

在 Mac 构建环境中安装 PyInstaller。请在与目标用户相同的 CPU 架构上，从当前源码目录运行以下命令。构建工具会校验镜像版本和架构，打包镜像和 Python 运行环境，并应用临时签名。每次构建请使用新的输出文件名。

```sh
docker --context desktop-linux build -t english-listening:mac-preview .
python3 tools/build_mac_dmg.py --image english-listening:mac-preview English-Listening-Mac.dmg
```

公开分发这个 DMG 前，还需完成 Developer ID 签名、Apple 公证，并对实际下载的发行包进行验收。

GitHub 稳定版提供的是上文的 Mac 向导 ZIP。如果你单独收到了预览版 DMG，可以直接使用中文版家庭试装指南：[网页版](mac-family-trial.zh-CN.html) · [PDF 版](mac-family-trial.zh-CN.pdf)。

<a id="用服务器主机的扬声器播放22-预览"></a>

## 用服务器主机的扬声器播放

Apple 芯片 Mac 安装向导提供「将这台 Mac 的扬声器用于熏听」。勾选后，向导会下载并校验原生播放器，与 Music Assistant 配对。播放器在登录 Mac 后启动，声音走 Mac 的音频输出。在「计划设置 → 更换设备」中选择「本机扬声器（电脑名称）」并保存。手机上看到的也是这台主机。可关闭所有控制页，定时播放期间请让 Mac 保持登录和唤醒。需要停用时，重新打开安装器并取消勾选。

连接已有 Music Assistant 时，需要启用 Sendspin。若它运行在本机 Docker Desktop 中，除网页端口外，还需要把容器内的 TCP 8927 映射到主机回环地址。Mac 向导新装的 MA 会配置这两个端口。已有容器的端口映射由其管理者更新。

Mac 播放器主动连接 MA，仅开放本机用户的控制套接字。同机配对可以使用回环地址。跨机器配对时，请输入 MA 的 HTTPS 地址，其证书须受主机信任并与域名匹配。配对凭据通过 MA 的网页 API 传递，音频走独立的 Sendspin 加密连接。

一个 Mac 接收端只绑定一台家庭 MA，以 Sendspin 公钥识别，正常重连无需确认。要指定另一台 MA，可在这台 Mac 的安装向导展开「更换接收端的 MA 地址」。同一地址重装 MA 后公钥发生变化，也要在 Mac 上打开安装向导，核对新旧公钥，点击「确认重新绑定」，再向新 MA 授权。点击「保留原绑定」可取消。换绑只调整接收端，计划仍由原熏听服务管理。

**Linux 和 Windows 预览。** 在运行熏听服务器的物理主机上安装对应的 [Sendspin CLI 1.0.1](https://github.com/Sendspin/sendspin-cpp-cli/releases/tag/v1.0.1)，选好连接的扬声器，要求配对，并指定熏听使用的同一个 Music Assistant 的 Sendspin 地址。Linux 服务账号需要能访问所选声卡；Windows x64 使用上游提供的用户登录任务。播放器启动后，在熏听源码目录用主机上的 Python 3 绑定：

```sh
python3 tools/bind_host_speaker.py --data ./data/standalone --ma-url https://ma.example.org
```

请填实际的熏听数据目录和受信任的 MA 网页地址。Windows 可把 `python3` 换成 `py -3`。绑定工具读取本机播放器身份，核实 MA 已为其建立播放队列后，在页面刷新设备并保存即可。Linux 和 Windows 的实机声卡和自启仍待验收。

使用网络音箱时，Music Assistant 需要从熏听服务读取六段内置提示音。如果 MA 访问服务的地址与浏览器不同，可在 `config.json` 的 `announcement_base_url` 填入 MA 能访问的熏听服务地址。Mac 向导新装的 MA 使用内部 Compose 网络；跨机器的 MA 需要能连到熏听服务，例如启用家庭 Wi-Fi 访问后使用 Mac 的家庭网络地址。

### 发布渠道

使用 3.x 时请保留原安装包。5.x 预览使用独立的签名更新源。保留原安装，不要用预览版替换现有家庭。
