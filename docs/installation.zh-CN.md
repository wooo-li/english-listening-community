# 安装英语熏听 2.2

[English](installation.md) · **简体中文**

选一台在定时播放期间会保持开机的设备作为主机。

- **Mac**　使用下方的 [Mac 安装向导](#mac-安装向导)。向导会自动查找家里的 Music Assistant，授权后打开熏听控制页。
- **Linux 或支持 Docker 的 NAS**　从[准备主机](#准备主机)开始。在 Docker 主机上进入解压后的源码目录，再执行命令。你需要 Docker 和 Compose 插件、一个可写的音频目录，以及能连接的 Music Assistant 服务。

## Mac 安装向导

**家里的 NAS 或另一台电脑已经运行熏听？** 要让 Apple 芯片 Mac 当音箱，双击 **Install on Mac.command**，选「将这台 Mac 用作音箱」。选择家庭 Music Assistant，或输入它的 HTTPS 地址，然后用 Music Assistant 管理员账号登录。如果发现的是另一台机器的 HTTP 地址，填入证书受这台 Mac 信任的 HTTPS 地址。只有管理员改过 Sendspin 端口时才需要展开「高级设置」，默认端口是 8927。

看到「扬声器已就绪」后，在原有家庭熏听控制页打开「计划设置 → 更换设备」，按电脑名称选择这台 Mac 并保存。音箱 Mac 无需安装 Docker，接收端会在用户登录时启动，关闭浏览器后仍可接收音频。定时熏听期间请让 Mac 保持唤醒。

**要在这台 Mac 上运行熏听服务器**，请在向导选择「设置或打开熏听服务器」，按以下步骤安装。

1. 安装并启动 Docker Desktop，确保其命令行工具可用。在 GitHub 点 **Code → Download ZIP** 并解压，或用 Git 克隆仓库。
2. 双击 **Install on Mac.command**。源码启动器使用 Mac 自带路径 `/usr/bin/python3`。如果 macOS 提示安装命令行工具（Command Line Tools），完成安装后再次双击启动器。
3. 向导找到 Music Assistant 后，核对服务名称，确认连接，再在 Music Assistant 的授权页登录。如果家里还没有这项服务，查找结束后可以选「帮我安装」。
4. 向导会构建并启动英语熏听，自动打开控制页。为家人创建熏听用户名和密码即可。向导会自动传递一次性设置凭证，有效期为 10 分钟。如果过期，重新打开安装器。如果仍在向导的等待页，也可以点「打开账号设置页」取得新的凭证。

**已有 Music Assistant，但向导没找到。** 点「帮我安装」旁的「手动输入地址」，填入平常打开 Music Assistant 的网址，再点「检查地址」。只填主机名时默认使用端口 8095。如果平常的网址有其他端口，请一并填写。检查失败时可直接修改。确认显示的服务名称后，再到授权页登录。

**需要在这台 Mac 上新装 Music Assistant。** 点「帮我安装」。下载并启动后，为新的 Music Assistant 管理员设置用户名和密码，点「创建并连接」。向导会为共享音频目录配置本地音乐库，启动英语熏听，并打开家庭账号创建页。请保存这两组账号：Music Assistant 管理员账号用于管理音乐服务，熏听家庭账号用于登录控制页。

**发现音箱。** 向导安装的 Music Assistant 使用专用 Docker Compose 网络和独立数据卷。管理端口绑定在 Mac 的本机回环地址上，音频流端口则绑定在家庭局域网地址上。随该实例安装的登录代理会在家庭网络上发现 DLNA 音箱。首次启动请稍等片刻，让设备完成注册。如果音箱稍后才开机，到「计划设置 → 更换设备 → 刷新」查看。安装中断时，从原目录重新打开向导即可继续。

**让家人的手机访问。** 安装器默认勾选「登录 Mac 后自动启动熏听」，控制页默认仅供本机访问。勾选「允许家庭 Wi-Fi 访问」后，让 iPhone 和 Mac 接入同一个局域网，并保持 Mac 开机。请先在 Mac 打开的控制页创建家庭账号，再回到向导。确认账号已创建后，二维码会自动出现；已有账号时可直接看到二维码。用 iPhone 相机扫码，在 Safari 打开控制页，用熏听家庭账号登录。要把图标放到桌面，点「分享 → 添加到主屏幕 → 添加」；如果有「作为网页 App 打开」选项，可以启用。二维码只包含控制页地址。Mac 地址变化时，重新打开向导即可查看新二维码；取消勾选即可关闭家庭 Wi-Fi 访问。本机回环地址仍可使用。

**再次打开与上传音频。** 重新打开向导会进入同一个安装实例。配置、SQLite 数据库、音频目录和构建日志位于 `~/Library/Application Support/English Listening/standalone`。如果是向导新装的 Music Assistant，到「音频库 → 新建播放列表 → 上传音频文件」，可以一次选多个文件并保存。连接已有 Music Assistant 时，可直接选它的播放列表和音箱；要上传音频，请按下文配置共享目录和文件系统提供方。用 Compose 部署也可以让家人通过局域网打开控制页。

## 只在 Windows 或 Linux 上安装接收端

这次发布提供安装包的构建脚本。在解压后的源码目录运行 `python3 tools/build_receiver_installer.py --help` 查看可选平台，再把 `--help` 替换为目标平台名。生成的安装包位于 `dist/receiver`。如果家人已经帮你准备好安装包，直接从下面第 1 步开始。

如果家里已经运行熏听和 Music Assistant，在有扬声器的电脑上使用这个入口即可。

1. **Windows x64**：完整解压 **English Listening Receiver** 安装包，双击 **Install Receiver.cmd**。包内已附 Python。**Debian / Ubuntu 桌面**：在软件安装器中打开对应架构的 **amd64** 或 **arm64** DEB 包，安装后从应用菜单打开「熏听接收端」。系统会安装音频依赖，并可能要求确认安装。Linux 包需要 glibc 2.38 及以上版本和 systemd 用户会话。
2. 勾选「仅安装接收端」，点「继续」。输入家庭 Music Assistant 的 HTTPS 地址，点「连接此地址」。证书须受这台电脑信任。如果 MA 就在同一台电脑上，可用 HTTP 回环地址。只有改过 Sendspin 端口才需要打开「高级设置」。
3. 在 Music Assistant 页面用管理员账号登录。向导会检查默认音频输出、配对并启动接收端。看到「扬声器已就绪」后即可关闭安装页，在原有家庭控制页的「计划设置 → 更换设备」里按电脑名称选择音箱。

Windows 使用当前用户的登录任务，Linux 使用 systemd 用户服务。熏听期间请保持桌面用户已登录、电脑已唤醒。如需更换家庭 MA，重新打开向导，确认新身份并重新授权。

## 准备主机

以下命令用于全新安装。升级时请保留已有的私有配置和数据库。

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

## 连接 Music Assistant

**使用已有服务。** 填写熏听容器可以访问的 Music Assistant 局域网主机名或 IP 地址和端口，通常为 8095。容器中的 `localhost` 指向熏听容器本身。已有播放列表由 Music Assistant 提供音频流。跨两台主机上传音频时，要在两台主机上挂载同一个网络共享，并让 `AUDIO_DIR` 和 Music Assistant 的文件系统提供方指向这份共享。只在两台主机上创建同名目录，文件不会自动共享。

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

## 构建、检查并启动

```sh
docker compose config --quiet
docker compose build listening-service
docker compose run --rm --no-deps listening-service python -m listening --config /data/config.json --check
docker compose up -d listening-service
docker compose ps
curl -fsS http://localhost:19098/health
```

如果无法连接 Docker Hub，可以先用 `docker pull public.ecr.aws/docker/library/python:3.13-slim` 从公共 ECR 镜像拉取官方 Python 镜像，再执行 `docker tag public.ecr.aws/docker/library/python:3.13-slim python:3.13-slim`，然后重新构建。如果主机需要通过公共 PyPI 镜像安装依赖，可以执行 `docker compose build --build-arg PIP_INDEX_URL=https://your-mirror.example/simple listening-service`，把示例网址换成可信的镜像地址，网址中不要包含凭据。

健康检查使用实际对外开放的端口。如果 `EL_BIND_ADDRESS` 绑定到特定局域网地址，检查时也请使用该地址。成功响应会包含应用版本。如果启动失败，运行 `docker compose logs --tail=80 listening-service`，检查挂载目录的所有者、文件权限，以及 JSON 中是否还有未替换的占位值。配置检查会验证设置和文件系统访问；下一步的首次播放可验证 Music Assistant 连接。

## 登录并首次播放

1. 在浏览器打开 `public_url` 配置的完整地址。若看到「设置码」，点「在哪里找到设置码？」查看对应说明。用 Compose 首次部署时，点「复制命令」，在服务器的 Compose 项目目录中私下运行 `docker compose exec listening-service cat /data/setup-code.txt` 查看一次性设置码。在控制页输入设置码、家庭用户名和密码，密码长度为 8 至 128 个字符。家人只需使用建好的家庭账号登录。
2. 打开「音频库」。选一个已有的 Music Assistant 播放列表，或点「新建播放列表」，上传音频并保存。也可以用「选择已有音频」添加曲目。
3. 打开一个计划，点「编辑计划」，选好播放列表和在线音箱，再点「保存计划」。点「立即播放」，确认音箱发声。如果设备离线，等它上线后点「重试播放」。
4. 在「编辑计划 → 每周安排」中选好播放日期、开始时间和时长，启用熏听并保存。在控制页核对下次播放时间。

播放次数、本机接收端和每日操作见[家庭使用手册](USER_GUIDE.md)。

## 数据保存与升级

私有数据目录中保存 `config.json`、家庭账号，以及记录学习进度和计划安排的 SQLite 数据库。音频文件保存在共享音频目录中。升级前请备份私有配置，并制作一份一致的 SQLite 数据库备份。保留原音频目录，重建服务时沿用原来的挂载目录和 Compose 项目。同一数据库只能由一个运行中的熏听实例写入。详见[配置参考（英文）](configuration.md)和 [NAS 备份与恢复（英文）](deployment-qnap.md)。

如果已有部署使用独立的 `compose.v2-dev.yaml`，升级时沿用原项目名、`EL_V2_DATA_DIR` 和端口。如果独立版示例使用的端口已被占用，请为 `EL_PORT` 选择空闲端口。

## 重置家庭账号密码

### 在 Docker 主机上操作

进入原来启动英语熏听的目录，使用相同的 Compose 项目生成一次性重置码：

```sh
docker compose exec listening-service python -m listening --reset-password
```

如果 NAS 有图形化容器管理工具，也可以打开正在运行的熏听容器终端，使用下面的命令。

### 在容器终端中操作

```sh
python -m listening --reset-password
```

### 使用重置码

把显示的重置码私下交给家人。打开熏听登录页，点「忘记密码？」，输入重置码，再输入两次新密码。之后用原来的用户名和新密码登录。

重置码在 15 分钟后过期。再次运行命令会替换之前的重置码。成功重置密码后，已登录的会话会退出，计划、学习进度和播放列表保留。首次安装使用的设置码仅用于创建账号。

## 构建 Mac 预览安装包（维护者）

在 Mac 构建环境中安装 PyInstaller。请在与目标用户相同的 CPU 架构上，从当前源码目录运行以下命令。构建工具会校验镜像版本和架构，打包镜像和 Python 运行环境，并应用临时签名。每次构建请使用新的输出文件名。

```sh
docker --context desktop-linux build -t english-listening:mac-preview .
python3 tools/build_mac_dmg.py --image english-listening:mac-preview English-Listening-Mac.dmg
```

公开分发 Mac 安装包前，还需完成 Developer ID 签名、Apple 公证，并对实际下载的发行包进行验收。

如果你已经拿到预览版 DMG，可以直接使用中文版家庭试装指南：[网页版](mac-family-trial.zh-CN.html) · [PDF 版](mac-family-trial.zh-CN.pdf)。

## 用服务器主机的扬声器播放（2.2 预览）

Apple 芯片 Mac 安装向导新增「将这台 Mac 的扬声器用于熏听」。勾选后，向导会下载并校验原生播放器，与 Music Assistant 配对。播放器在登录 Mac 后启动，声音走 Mac 的音频输出。在「计划设置 → 更换设备」中选择「本机扬声器（电脑名称）」并保存。手机上看到的也是这台主机。可关闭所有控制页，定时播放期间请让 Mac 保持登录和唤醒。需要停用时，重新打开安装器并取消勾选。

连接已有 Music Assistant 时，需要启用 Sendspin。若它运行在本机 Docker Desktop 中，除网页端口外，还需要把容器内的 TCP 8927 映射到主机回环地址。2.2 向导新装的 MA 会配置这两个端口。已有容器的端口映射由其管理者更新。

Mac 播放器主动连接 MA，仅开放本机用户的控制套接字。同机配对可以使用回环地址。跨机器配对时，请输入 MA 的 HTTPS 地址，其证书须受主机信任并与域名匹配。配对凭据通过 MA 的网页 API 传递，音频走独立的 Sendspin 加密连接。

一个 Mac 接收端只绑定一台家庭 MA，以 Sendspin 公钥识别，正常重连无需确认。要指定另一台 MA，可在这台 Mac 的安装向导展开「更换接收端的 MA 地址」。同一地址重装 MA 后公钥发生变化，也要在 Mac 上打开安装向导，核对新旧公钥，点击「确认重新绑定」，再向新 MA 授权。点击「保留原绑定」可取消。换绑只调整接收端，计划仍由原熏听服务管理。

**Linux 和 Windows 预览。** 在运行熏听服务器的物理主机上安装对应的 [Sendspin CLI 1.0.1](https://github.com/Sendspin/sendspin-cpp-cli/releases/tag/v1.0.1)，选好连接的扬声器，要求配对，并指定熏听使用的同一个 Music Assistant 的 Sendspin 地址。Linux 服务账号需要能访问所选声卡；Windows x64 使用上游提供的用户登录任务。播放器启动后，在熏听源码目录用主机上的 Python 3 绑定：

```sh
python3 tools/bind_host_speaker.py --data ./data/standalone --ma-url https://ma.example.org
```

请填实际的熏听数据目录和受信任的 MA 网页地址。Windows 可把 `python3` 换成 `py -3`。绑定工具读取本机播放器身份，核实 MA 已为其建立播放队列后，在页面刷新设备并保存即可。Linux 和 Windows 的实机声卡和自启仍待验收。

使用网络音箱时，Music Assistant 需要从熏听服务读取六段内置提示音。如果 MA 访问服务的地址与浏览器不同，可在 `config.json` 的 `announcement_base_url` 填入 MA 能访问的熏听服务地址。Mac 向导新装的 MA 使用内部 Compose 网络；跨机器的 MA 需要能连到熏听服务，例如启用家庭 Wi-Fi 访问后使用 Mac 的家庭网络地址。
