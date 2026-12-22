# CuckooCue

**English** · [简体中文](README.zh-CN.md) · [Project homepage](https://wooo-li.github.io/english-listening-community/)

> Check your version first. If you use 3.x, keep it even if the app offers 5.0. [3.x guide](docs/installation.md) · [Separate 5.x installation](docs/installation-v5.md)

**CuckooCue is an open-source app for families who want to make English listening part of their child's day.** It runs on your home computer or NAS and uses Music Assistant to play English stories, songs and audiobooks on a schedule.

Choose a playlist from your phone, tablet or computer. A DLNA speaker in the kitchen can play a chapter over breakfast and pick up where it left off the next morning, even after you close the control page.

CuckooCue is under active development. Is there a feature you’d like to see, or something that could work better for your family? We welcome ideas of any size on [GitHub Issues](https://github.com/wooo-li/english-listening-community/issues).

**[Install the latest stable release](https://wooo-li.github.io/english-listening-community/install/)** · Choose your platform, then set up a home server or use another computer as a speaker.

The screenshots below show CuckooCue 3.0. On your phone, tap **Resume** to pick up a story. On your computer, choose which mornings to listen and for how long.

<a href="docs/assets/user-guide/en/mobile-plans.png"><img src="docs/assets/user-guide/en/mobile-plans.png" alt="CuckooCue on a phone showing the next session and a paused plan with its resume date" width="232"></a>
<a href="docs/assets/user-guide/en/weekly-schedule.png"><img src="docs/assets/user-guide/en/weekly-schedule.png" alt="Desktop weekly schedule set to 7:30 a.m. for 15 minutes on weekdays" width="575"></a>

In **Listening history**, hover over a day or tap it on your phone to see how long you listened on a schedule and how long you played manually.

<a href="docs/assets/user-guide/en/listening-history.png"><img src="docs/assets/user-guide/en/listening-history.png" alt="October 2 selected in Listening history, showing 15 minutes of scheduled listening and 4 minutes of manual playback above the expanded daily totals" width="810"></a>

Plans use their playlist artwork by default. To give a plan its own cover, [choose one of the 32 illustrations](docs/USER_GUIDE.en.md#change-the-plan-cover).

## Why listen to a story more than once?

A listening routine can start with one English story your child enjoys and understands. Listen together today, then come back to it a few days later. Suppose you have already shared a picture book about a bear looking for his rain boots. When the English audio plays over breakfast, “under the bed” might bring back the picture of the bear on the floor, peering under the bed frame. Three ideas help explain why you might choose that story and when to play it again.

- **Choose a story your child can follow.** In Stephen Krashen’s input hypothesis, *i+1* describes language a learner can understand from context even when some expressions are new. One way to choose a story is to pause halfway through and see whether your child has a guess about where the bear will look next. The plot gives those unfamiliar words something to refer to. [Krashen, 1982, chapter II](https://www.sdkrashen.com/content/books/principles_and_practice.pdf)
- **Leave room to pick up a pattern.** In Arthur Reber’s artificial grammar experiment, people who studied strings of letters grew sensitive to patterns in their order without first being taught the rules. This is an example of *implicit learning*. In the bear story, a child gets to hear *under* when the bear looks under the bed and again when he looks under the table. There is room to talk about the word after the story. [Reber, 1967](https://www.sciencedirect.com/science/article/pii/S002253716780149X)
- **Come back after a gap.** Hermann Ebbinghaus studied forgetting by measuring the work it took to relearn a series of syllables. Later experiments on spaced practice found that a useful review interval depends on how long someone hopes to remember the material. At home, you might listen together on Monday, play the scene again on Thursday and see whether your child remembers where the bear looked first. [Ebbinghaus, 1885, chapter VII](https://psychclassics.yorku.ca/Ebbinghaus/memory7.htm) · [Cepeda et al., 2008](https://digitalcommons.usf.edu/psy_facpub/1766/)

The app records playback position and listening time. Pointing to a picture, guessing what comes next or talking about the story together can tell you more about what your child understood.

## Get started

To set up a weekday listening plan, choose a playlist and a speaker, select Monday through Friday, and set the start time and session length (for example, 7:30 a.m. for 15 minutes). You can also choose how many times to repeat each track or the whole playlist.

Install the app on a computer or NAS that stays on. It uses Music Assistant (MA) to manage playlists and connect to speakers. Family members can adjust plans and check progress from a phone, tablet or computer in English or Simplified Chinese.

### From setting a schedule to hearing a story

![The control page saves the schedule. At playback time, the CuckooCue server asks Music Assistant to play on a network speaker, the server speakers or the control device’s browser.](docs/assets/playback/playback-en.svg)

[Editable draw.io source](docs/assets/playback/cuckoocue-playback.drawio)

**Can I close the control page on my phone?** Yes, when your plan uses a network speaker or a desktop receiver. Keep CuckooCue and Music Assistant running and the selected speaker available. If you use a browser as the speaker, keep its receiver page open and the device awake.

### Where can I listen?

- **A network speaker.** Choose a DLNA speaker that Music Assistant has discovered, such as the one in your living room. Once you save the schedule, you can close the control page on your phone. The speaker will play at the scheduled time.
- **A computer’s built-in or external speakers.** Enable the desktop receiver on the computer running CuckooCue, or install just the receiver on another household computer. Once paired, select that computer in your plan. Keep it awake with the receiver running. You can close the browser.
- **A phone, tablet or computer for a quick listen.** Open the control page on the device you want to hear, choose **Local receiver (this device)** and select **Enable audio**. Keep the page open and the device awake while listening. Background and lock-screen playback on mobile devices are experimental.

### Choose an installation method

**5.x** For a new household, set up Music Assistant first. Follow the [separate installation guide](docs/installation-v5.md) for native Mac, Windows or Linux servers and NAS or Compose.

**3.x** The table below applies only to 3.x packages.

| Where will CuckooCue run? | First step |
|---|---|
| Windows PC hosting the family server (preview) | Open the preview EXE and select **Install and open**. The controls open on that PC. [Windows setup guide](docs/installation.md#windows-desktop-preview) |
| Mac with Docker Desktop | Double-click **Install on Mac.command**. The [Mac wizard](docs/installation.md#mac-installer) can find an existing Music Assistant or install one locally. |
| Ubuntu/Debian desktop | Install the DEB and open **CuckooCue Setup** from Applications. [Desktop wizard](docs/installation.md#linuxnas-first-run-wizard) |
| Docker-capable NAS | Download the [NAS setup file](https://github.com/wooo-li/english-listening-community/releases/download/v3.0.13/CuckooCue-NAS-Web-Updates.compose.yaml) and deploy it in your container manager. Open the [first-run wizard](docs/installation.md#linuxnas-first-run-wizard) at the NAS address on port **19098**. |
| Headless Linux server | Extract the Compose ZIP and choose [one-command setup with web updates](docs/installation.md#deploy-once-with-web-updates-on-linux) or [manual setup](docs/installation.md#prepare-the-host). |
| Apple-silicon Mac used as a speaker for a household server | Open **Install on Mac.command** and choose **Use this Mac as a speaker**. [Receiver setup](docs/installation.md#mac-installer) |
| Windows or Linux desktop used as a speaker | On Windows, open the speaker EXE. On Ubuntu/Debian, choose an `english-listening-receiver_` package from the [3.x release](https://github.com/wooo-li/english-listening-community/releases/tag/v3.0.13), follow the instructions for your release, then [pair the speaker](docs/installation.md#use-another-computer-as-a-speaker). |

On first use, choose a household username and password and select **Create account**. Family members sign in with that account. In **Library**, choose an existing Music Assistant playlist or upload multiple audio files into a new one. Under **My plans**, choose **Create plan**, or open **Details → Edit plan** for an existing plan. Select the playlist and an online speaker, save, then choose **Listen now**. To schedule a session, switch on the days you want in **Weekly schedule**, set times and durations, and save. To take a break, select **Details → Pause plan**.

Completed and cancelled plans move to **Past plans**, where you can view their details or start a new plan with the same settings. Optional Chinese and English voice cues play on the selected speaker.

## Everyday use

For step-by-step instructions and screenshots on scheduling a plan, switching speakers and managing playlists, see the [household user guide](docs/USER_GUIDE.en.md).

- Set two plays per track and two rounds for a three-track playlist to hear **AA BB CC → AA BB CC**. The app remembers the track, position, repeat and round across sessions.
- Change speakers directly in **Plan settings → Change device**. MA can expose the same speaker through several protocols, such as AirPlay and DLNA. Each plan remembers its chosen output.
- Manage tracks in an MA playlist, upload several files at once, or reuse existing audio. Supported uploaded tracks offer inline title and album editing.
- Each installation plays one plan at a time. Family members share the schedule and learning progress. New plans start with scheduled listening disabled.

## Documentation

| Guide | What it covers |
|---|---|
| [Installation](docs/installation.md) · [Configuration](docs/configuration.md) | First login and playback, host paths, tokens, ports and time zones |
| [Moving from 3.x to 5.x](docs/migration.md) | Keeping your existing household data and preparing a backup |
| [Household user guide](docs/USER_GUIDE.en.md) | Weekly schedules, switching speakers and managing playlists |
| [QNAP operations](docs/deployment-qnap.md) · [Logs and diagnostics](docs/observability.md) | NAS configuration, backups, upgrades and troubleshooting |
| [Standalone architecture](docs/v2-architecture.md) · [2.1 playlist design](docs/design/playlist-management-v2.1.md) | Playback, persistence, receiver and library integration |
| [Development](docs/development.md) · [Contributing](CONTRIBUTING.md) · [Validation](validation/README.md) | Local tests, browser coverage and recorded hardware checks |
| [Security](SECURITY.md) · [Licensing](LICENSING.md) | Household access, private data and redistribution |

The first source release is **2.2.0**. It includes a [native host speaker](docs/installation.md#play-through-the-server-hosts-speakers). The Mac integration has been exercised with MA 2.10.9. The standalone installation uses its own web UI. The [1.0 baseline](docs/release-notes/1.0-baseline.md) records the earlier deployment.

The weekly schedule shows estimated content time, progress, remaining time and a completion date based on the enabled days in the plan’s time zone. Editing a playlist, repeat count, round count or weekly schedule previews the result before saving. Seeking or choosing **Skip track** updates content progress and the estimated finish date. Only time spent listening counts toward the session and listening history. The estimate assumes scheduled sessions run as planned and excludes future manual listening, pauses and replay overhead. The current round uses its saved track order. Missing audio durations leave the estimate unavailable.

## License

Project-owned source is offered under [Apache-2.0](LICENSE). The complete application combined with Mutagen is distributed under [GPLv3 conditions](COPYING). See [licensing and distribution](LICENSING.md), [NOTICE](NOTICE) and [third-party notices](THIRD_PARTY_NOTICES.md). Stable releases include prebuilt images and version-specific source materials.
