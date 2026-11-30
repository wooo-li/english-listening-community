# 安装英语熏听 2.1

[English](installation.md) · **简体中文**

选一台在定时播放期间会保持开机的设备作为主机。

- **Mac**　使用下方的 [Mac 安装向导](#mac-安装向导)。向导会自动查找家里的 Music Assistant，授权后打开熏听控制页。
- **Linux 或支持 Docker 的 NAS**　从[准备主机](#准备主机)开始。在 Docker 主机上进入解压后的源码目录，再执行命令。你需要 Docker 和 Compose 插件、一个可写的音频目录，以及能连接的 Music Assistant 服务。
- **已有 Home Assistant 集成**　参阅 [HA 兼容安装指南（英文）](installation-ha.md)。独立版 2.1 自带网页界面和家庭账号。

## Mac 安装向导

1. 安装并启动 Docker Desktop，确保其命令行工具可用。在 GitHub 点 **Code → Download ZIP** 并解压，或用 Git 克隆仓库。
2. 双击 **Install on Mac.command**。源码启动器使用 Mac 自带路径 `/usr/bin/python3`。如果 macOS 提示安装命令行工具（Command Line Tools），完成安装后再次双击启动器。
3. 向导找到 Music Assistant 后，核对服务名称，确认连接，再在 Music Assistant 的授权页登录。如果家里还没有这项服务，查找结束后可以选「帮我安装」。
4. 向导会构建并启动英语熏听，自动打开控制页。为家人创建熏听用户名和密码即可。向导会自动传递一次性设置凭证，有效期为 10 分钟。如果过期，重新打开安装器。

**已有 Music Assistant，但向导没找到。** 点「帮我安装」旁的「手动输入地址」，填入平常打开 Music Assistant 的网址，再点「检查地址」。只填主机名时默认使用端口 8095。如果平常的网址有其他端口，请一并填写。检查失败时可直接修改。确认显示的服务名称后，再到授权页登录。

**需要在这台 Mac 上新装 Music Assistant。** 点「帮我安装」。下载并启动后，为新的 Music Assistant 管理员设置用户名和密码，点「创建并连接」。向导会为共享音频目录配置本地音乐库，启动英语熏听，并打开家庭账号创建页。请保存这两组账号：Music Assistant 管理员账号用于管理音乐服务，熏听家庭账号用于登录控制页。

**发现音箱。** 向导安装的 Music Assistant 使用专用 Docker Compose 网络和独立数据卷。管理端口绑定在 Mac 的本机回环地址上，音频流端口则绑定在家庭局域网地址上。随该实例安装的登录代理会在家庭网络上发现 DLNA 音箱。首次启动请稍等片刻，让设备完成注册。如果音箱稍后才开机，到「计划设置 → 更换设备 → 刷新」查看。安装中断时，从原目录重新打开向导即可继续。

**让家人的手机访问。** 安装器默认勾选「登录 Mac 后自动启动熏听」，控制页默认仅供本机访问。勾选「允许家庭 Wi-Fi 访问」后，让 iPhone 和 Mac 接入同一个局域网，并保持 Mac 开机。用 iPhone 相机扫向导显示的二维码，在 Safari 打开控制页，用熏听家庭账号登录。要把图标放到桌面，点「分享 → 添加到主屏幕 → 添加」；如果有「作为网页 App 打开」选项，可以启用。二维码只包含控制页地址。Mac 地址变化时，重新打开向导即可查看新二维码；取消勾选即可关闭家庭 Wi-Fi 访问。本机回环地址仍可使用。

**再次打开与上传音频。** 重新打开向导会进入同一个安装实例。配置、SQLite 数据库、音频目录和构建日志位于 `~/Library/Application Support/English Listening/standalone`。如果是向导新装的 Music Assistant，到「音频库 → 新建播放列表 → 上传音频文件」，可以一次选多个文件并保存。连接已有 Music Assistant 时，可直接选它的播放列表和音箱；要上传音频，请按下文配置共享目录和文件系统提供方。用 Compose 部署也可以让家人通过局域网打开控制页。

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

1. 在浏览器打开 `public_url` 配置的完整地址。用 Compose 首次部署时，在主机上私下运行 `docker compose exec listening-service cat /data/setup-code.txt` 查看一次性设置码。在控制页输入设置码、家庭用户名和密码，密码长度为 8 至 128 个字符。
2. 打开「音频库」。选一个已有的 Music Assistant 播放列表，或点「新建播放列表」，上传音频并保存。也可以用「选择已有音频」添加曲目。
3. 打开一个计划，点「编辑计划」，选好播放列表和在线音箱，再点「保存计划」。点「立即播放」，确认音箱发声。如果设备离线，等它上线后点「重试播放」。
4. 在「编辑计划 → 每周安排」中选好播放日期、开始时间和时长，启用熏听并保存。在控制页核对下次播放时间。

## 数据保存与升级

私有数据目录中保存 `config.json`、家庭账号，以及记录学习进度和计划安排的 SQLite 数据库。音频文件保存在共享音频目录中。升级前请备份私有配置，并制作一份一致的 SQLite 数据库备份。保留原音频目录，重建服务时沿用原来的挂载目录和 Compose 项目。同一数据库只能由一个运行中的熏听实例写入。详见[配置参考（英文）](configuration.md)和 [NAS 备份与恢复（英文）](deployment-qnap.md)。

如果已有部署使用独立的 `compose.v2-dev.yaml`，升级时沿用原项目名、`EL_V2_DATA_DIR` 和端口。如果原有 Home Assistant 部署使用主机网络，请使用 [HA Compose 配置](../compose.ha.yaml)，并沿用原项目和环境配置。如果独立版示例使用的端口已被占用，请为 `EL_PORT` 选择空闲端口。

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

在 Mac 构建环境中安装 PyInstaller。请在与目标用户相同的 CPU 架构上，从 2.1 源码目录运行以下命令。构建工具会校验镜像版本和架构，打包镜像和 Python 运行环境，并应用临时签名。每次构建请使用新的输出文件名。

```sh
docker --context desktop-linux build -t english-listening:mac-preview .
python3 tools/build_mac_dmg.py --image english-listening:mac-preview English-Listening-Mac.dmg
```

公开分发 Mac 安装包前，还需完成 Developer ID 签名、Apple 公证，并对实际下载的发行包进行验收。

如果你已经拿到预览版 DMG，可以直接使用中文版家庭试装指南：[网页版](mac-family-trial.zh-CN.html) · [PDF 版](mac-family-trial.zh-CN.pdf)。
