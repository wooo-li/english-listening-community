# English Listening · 英语熏听

Schedule a playlist to play on a network speaker, repeat each track as many times as you choose, and pick up from the saved position the next day. Family members use the same three listening plans from a phone, tablet or desktop. The controls support English and Simplified Chinese.

**Version 2.1** runs as a standalone web app with a household login. English Listening manages schedules and learning progress in SQLite. Music Assistant (MA) manages the playlists, discovers speakers and delivers the audio. Once a plan is scheduled on a network speaker, you can close the browser.

## Get started

| Where will English Listening run? | First step |
|---|---|
| Mac with Docker Desktop | Download and extract the source ZIP (**Code → Download ZIP**), or clone this repository. Double-click **Install on Mac.command**. The [Mac wizard](docs/installation.md#mac-installer) can find an existing Music Assistant or install one locally. |
| Linux server or Docker-capable NAS | Follow the [Docker Compose instructions](docs/installation.md#prepare-the-host). Connect an existing Music Assistant or add one on a Linux host. The default control-page port is **19098**. |

Once the control page opens, create the household account. In **Library**, choose an existing Music Assistant playlist or upload multiple audio files into a new one. Open **Edit plan**, select the playlist and an online speaker, save, then choose **Listen now**. To schedule a session, enable listening in **Weekly schedule** and save the days, times and durations.

**中文快速开始**　在 Mac 上解压源码，双击 **Install on Mac.command**。安装向导会查找家里的 Music Assistant，也可以帮你安装。用 Linux 或 NAS 部署时请按下方安装指南配置 Docker。打开熏听控制页后，在「音频库」选择播放列表，再到「编辑计划」选择音箱。日常操作见[家庭使用手册](docs/USER_GUIDE.md)。

## Everyday use

- Set two plays per track and two rounds for a three-track playlist to hear **AA BB CC → AA BB CC**. The app remembers the track, position, repeat and round across sessions.
- Change speakers directly in **Plan settings → Change device**. MA can expose the same speaker through several protocols, such as AirPlay and DLNA. Each plan remembers its chosen output.
- Manage tracks in an MA playlist, upload several files at once, or reuse existing audio. Supported uploaded tracks offer inline title and album editing.
- For occasional playback on a computer, select **Local receiver (this device)** and enable audio. This preview uses the current browser as a speaker. Keep the control page open and the device awake. Mobile background and lock-screen playback are experimental.
- Each installation plays one plan at a time. Family members share the schedule and learning progress. New plans start with scheduled listening disabled.

## Documentation

| Guide | What it covers |
|---|---|
| [Installation](docs/installation.md) · [Configuration](docs/configuration.md) | First login and playback, host paths, tokens, ports and time zones |
| [家庭使用手册](docs/USER_GUIDE.md) | 中文操作说明、每周安排、设备切换和播放列表 |
| [QNAP operations](docs/deployment-qnap.md) · [Logs and diagnostics](docs/observability.md) | NAS configuration, backups, upgrades and troubleshooting |
| [Standalone architecture](docs/v2-architecture.md) · [2.1 playlist design](docs/design/playlist-management-v2.1.md) | Playback, persistence, receiver and library integration |
| [Development](docs/development.md) · [Contributing](CONTRIBUTING.md) · [Validation](validation/README.md) | Local tests, browser coverage and recorded hardware checks |
| [Security](SECURITY.md) · [Licensing](LICENSING.md) | Household access, private data and redistribution |

The current development baseline is **2.1.0.dev9**, integrated with MA 2.10.9. The standalone installation uses its own web UI. Existing HA installations have a separate [Home Assistant and MQTT guide](docs/installation-ha.md). The [1.0 baseline](docs/release-notes/1.0-baseline.md) records the earlier deployment.

The weekly schedule shows estimated content time, progress, remaining time and a completion date based on the enabled days in the plan’s time zone. Editing a playlist, repeat count, round count or weekly schedule previews the result before saving. Progress follows the playback cursor (including seeks), valued at the displayed plan settings. The estimate assumes scheduled sessions run as planned and excludes future manual listening, pauses and replay overhead. The current round uses its saved track order. Missing audio durations leave the estimate unavailable.

## License

Project-owned source is offered under [Apache-2.0](LICENSE). The complete application combined with Mutagen is distributed under [GPLv3 conditions](COPYING). See [licensing and distribution](LICENSING.md), [NOTICE](NOTICE) and [third-party notices](THIRD_PARTY_NOTICES.md). The installation guide builds the application from source.
