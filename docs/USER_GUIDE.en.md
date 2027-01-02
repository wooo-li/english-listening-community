# CuckooCue household guide

**English** · [简体中文](USER_GUIDE.md)

> **Already using 3.x?** Keep your installation and read the [migration guide](migration.md). A fresh 5.x installation starts with no plans or listening progress.

If someone has already set up CuckooCue, open the control page they shared on your phone or computer. You only need one household. CuckooCue plays Music Assistant playlists on a weekly schedule and remembers the track, position, repeat and playlist round.

For a new installation, match the version on the download page to the [5.x guide](installation-v5.md) or the [3.x guide](installation.md). On Windows, open **CuckooCue Server** (5.x) or **CuckooCue** (3.x desktop preview) from Start.

## Add to your phone’s Home Screen

Sign in on your phone and tap **Show me how** in **My plans**. Once you add the little house icon, tap it to open the same household controls. Your phone still needs a connection to your server.

![Home Screen tip between the next session and current plans, with a second entry in the footer.](assets/user-guide/en/home-screen-tip.png)

- **iPhone** — Open the controls in Safari. Choose **Share** from the Page Menu or tap the Share icon. Scroll to **Add to Home Screen**. Turn on **Open as Web App** if available, check the name, then tap **Add**.
- **Android phone** — In Chrome, tap **⋮** beside the address bar. Select **Install and create shortcut → Create shortcut → Add**. Some versions show **Add to Home screen** or **Install**. Follow the prompts.

| iPhone · Safari | Android · Chrome |
| --- | --- |
| ![Share icon, Add to Home Screen and the Open as Web App switch](assets/user-guide/en/home-screen-ios.png) | ![More menu, shortcut option and Add button](assets/user-guide/en/home-screen-android.png) |

**The tip lasts three days.** The 72 hours start when you first sign in at this address in this phone browser. Refreshing or signing in again keeps the original deadline. **Got it** closes the guide. **Not now** dismisses the tip early. You can still tap **Add to Home Screen** in the footer. Both the tip and the footer link are hidden in a standalone web app.

If you opened the page in another app and cannot find the option, tap **Copy link** and paste it into Safari or Chrome. Switching browsers or clearing site data can bring back the tip.

## Choose a speaker for everyday listening

If your plan plays through a network speaker or a paired computer, you can close the control page on your phone after setting the schedule. For browser playback, keep the receiver page open and the device playing the audio awake.

![The control page saves the schedule. At playback time, the CuckooCue server asks Music Assistant to play on a network speaker, the server speakers or the control device’s browser.](assets/playback/playback-en.svg)

- **Computer speakers.** Select the paired computer under **Output device**, for example **Host speaker (computer name)**. Its desktop receiver plays through the built-in speakers or an attached speaker. Leave the computer awake with the user signed in and the receiver running for scheduled listening. On Ubuntu, the receiver reconnects automatically when the same user signs in again. For example, a PC in a bedroom can play a plan managed on the family NAS. Follow the [5.x speaker guide](installation-v5.md#use-a-computer-as-a-speaker) or the [3.x receiver guide](installation.md#use-another-computer-as-a-speaker).
- **A network speaker.** Select a speaker Music Assistant has discovered, such as your living room DLNA speaker. Leave it powered on and connected to your home network. If the same speaker also offers AirPlay, use the name and protocol to identify the output.

**Listening on a TV connected to a Windows PC?** Select the TV as the default Windows audio output. When the updated CuckooCue Speaker detects HDMI or DisplayPort audio and starts receiving a stream, it asks Windows to keep the display awake. Your normal display timeout applies again after a pause, stop or disconnection.

## Play an existing plan

1. Open the household listening address, or scan the QR code in the 3.x Mac wizard, and sign in with the household username and password. With **Allow home Wi-Fi access** selected, the wizard shows the QR code after the household account is created.

   If you see **Set up CuckooCue**, choose a household username and password (8–128 characters), confirm the password and select **Create account**. The control page opens. The next person who opens the address sees **Welcome back** and signs in with the same household account.

   ![The first-run page asks for a username, password and password confirmation above Create account.](assets/user-guide/en/create-account.png)

   On **Welcome back**, enter your household username and password and choose **Sign in**. The language and theme pickers are available before sign-in. **My plans** and **Listening history** use the same theme.

   ![The CuckooCue sign-in form with Username, Password, Sign in and Forgot password.](assets/user-guide/en/sign-in.png)

2. In **My plans**, choose **Create plan** or open an existing plan through **Details → Edit plan**. Then select a playlist and an online **Output device**, then choose **Save plan**. You can create a playlist in **Library** first.
3. Choose **Listen now**, adjust **Volume**, and check the track name and **Learning progress**. Use **Tracks** to pick an episode, **Pause** for a break, **Resume** to continue, **Skip track** to hear the next track, or **Skip today** to put the plan aside for the day.

When nothing is playing, **Next scheduled listening** shows the earliest upcoming session across your enabled plans, including its date, time, speaker and scheduled duration. Select the card to open that plan. If nothing is scheduled, the page shows your plans or the option to create one. Use **Theme** to choose Terracotta, Tea garden or Marigold. This browser remembers your choice.

![The home page shows the next listening session above the active Tree House Stories plan and the paused Morning Songs plan.](assets/user-guide/en/my-plans.png)

### Find the plan that's playing

Open **My plans**. **Now playing** shows the plan name, current track, speaker and time left in this session. Select the **plan name or cover** to open its details. To pause without leaving the page, select **Pause playback**. The button is on the right on a computer and below the track [on a phone](assets/user-guide/en/mobile-plans.png).

The corresponding card keeps its place in the list. Look for the sound wave, **Now playing** label and highlighted border. If another session is scheduled, select the **Next scheduled listening** row below the playback controls to open that plan.

![Numberblocks 6 is playing. The title and cover at the top open its details, and the second plan card is highlighted.](assets/user-guide/en/now-playing.png)

### Change the plan cover

Open **Details → Edit plan → Plan cover**. The default, **Use playlist cover**, shows the same artwork as the playlist in Library. If the playlist has no cover, CuckooCue randomly assigns one of 32 illustrations to the plan. It stays the same across refreshes and devices.

Select **Choose an illustration** to see all 32 covers grouped under **Minimal landscapes**, **Picture book** and **Apple-inspired**. Pick any cover, then select **Save plan**. The new cover appears on both the home and detail pages. To switch back, select **Use playlist cover** and save. **Cancel** keeps the previously saved cover.

![All three illustration groups are visible, with Turning pages selected in the Apple-inspired group.](assets/user-guide/en/plan-cover-picker.png)

When you select **Save plan**, the editor marks all invalid fields with a red border and a light red background and scrolls to the first one. Each highlight clears as you correct that field. On a computer, the weekly schedule groups identical warnings and lists the affected days. On a phone, warnings appear below each affected day. Problems that affect the whole plan, such as a connection timeout, appear by the Save button. Your edits stay in place while you make corrections and save again.

![The mobile editor shows “Choose an output device, then save the plan.” below the device selector.](assets/user-guide/en/save-device-required.png)


The tabs across the top are **My plans**, **Library**, **Past plans** and [Listening history](#view-listening-history).

The household shares the plans. Open [Past plans](#create-a-plan-from-a-past-plan) to view a completed or cancelled plan. Each installation plays one plan at a time. Starting another plan pauses the active one, even if it uses another speaker. Manual playback can replace music on the selected speaker. Stagger the weekly schedules if the family uses several plans.

## View listening history

Open **Listening history**. By default, **Daily totals** lists scheduled listening, manual playback and total time for each of the last 12 days. Hover over a bar or tap it on your phone to see the scheduled and manual times in a popup.

![Daily totals lists the most recent day first. December 31 shows 25 minutes of scheduled listening and 10 minutes of manual playback, totaling 35 minutes.](assets/user-guide/en/listening-daily.png)

Select a bar or a date in the table to open **Plan breakdown** for that day. For example, the 35 minutes on December 31 came from three plans with 15, 12 and 8 minutes of listening. Each plan shows its current name and cover.

![Selecting December 31 shows both listening times in the popup and the time spent on each of three plans below.](assets/user-guide/en/listening-history.png)

Select another bar to change days. Select the same bar again, the **×** beside the date or **Daily totals** to go back. Opening **Plan breakdown** directly shows the last day you selected on this page, or the most recent day on the page if you haven't selected one.

## Voice announcements

In **Edit plan**, **Voice announcements** is on by default. A new manual or scheduled session starts with a short spoken cue. Reaching the session time limit plays an ending cue. Finishing the last playlist round plays a single plan-completion message. Pausing, resuming, switching speakers and reconnecting are silent. The cues use the selected output and are excluded from listening time and learning progress.

Each cue opens with *Ripples*, a short piano and harp prelude. Both Mandarin and English announcements play offline. If a cue file is missing, the lesson still starts and ends normally.

**Announcement language** defaults to **Follow page language**. Save the plan in the language you want to hear, or select Chinese or English explicitly. A scheduled session uses the saved choice even with the page closed. Older plans without a saved language initially use English.

![Voice announcements is on and Announcement language is set to English voice.](assets/user-guide/en/voice-prompts.png)

## Interface language

Use the language menu at the top of the control page to follow the browser language or choose English or Simplified Chinese. The Library shares that browser’s preference. The header reads **CuckooCue** in English and shows the bilingual name in Simplified Chinese. Switching language preserves the current plan draft and playback progress. Plan names, track titles, playlists, filenames and device names retain their original text.

## Check the version and upgrade advice

### Households on 5.x

Starting with v5.1.1, temporary network failures trigger up to two automatic retries. Wait for them to finish. If the update stops before switching, check the server’s connection and choose **Retry update**. If the version check itself failed, choose **Check for updates now**. You can also choose **Download manually** and follow the [installation guide](installation-v5.md#update-connectivity).

![Example versions showing the timed-out step, attempt count and retry button](assets/installation/update-network-en.png)

If **One step left** appears beside the version after a 5.0 upgrade, select the version, then **View instructions**. Complete the one-time setup on the original server. The v5.1.0 release lacks this reminder. You can [open the steps for your platform](upgrade-from-5.0.md) directly.

![The Windows server reminder links to instructions for the original computer](assets/installation/launcher-windows-en.png)

Select the version in the footer and choose **Check for updates now**. Native servers download the update after you confirm and show bytes received, total size and percentage.

With a 5.1 launcher, the version panel shows **Updater** when it is online. After you confirm an update, the panel shows the download size and percentage when the total is known. On NAS, **Downloading the updater** and **Downloading the server** are separate steps. If Docker reports no reliable total, the bar shows activity and the panel shows measured bytes without a percentage. You can reopen this panel later.

**Elapsed** counts from the start of the download, including retries and changes between components. Reopening the panel keeps the same timer. **Speed** uses the change in bytes reported for the current component over the last 10 seconds. A dash means there aren’t enough readings yet, such as when a download starts or retries.

If the updater is still connected but reports no progress for 60 seconds, the panel suggests checking your connection and proxy settings. Docker may still be processing the image. If the panel says the updater hasn’t checked in, make sure the background updater is running. The panel refreshes when it reconnects. You don’t need to start the update again.

![Example on a phone showing 8.4 of 21 MB downloaded, 17 seconds elapsed and a speed of 1.3 MB/s.](assets/user-guide/en/update-progress.png)

If you upgraded from 5.0, check that **Updater** matches **Installed version**. If you see **Couldn’t reach the update service**, try again later. If **Update verification failed** appears, keep the installed version and ask the installer to check the source.

On the **v5.0.0 native server**, an expired notice or a change in notice format can also trigger this warning. You can keep listening. Ask the installer to check [Updates and recovery](installation-v5.md#updates-and-recovery). Notices for subsequent stable native releases have no expiry date. NAS and other Docker installations are unaffected.

On a stable native installation, **Update withdrawn** means the publisher has stopped offering that version. Keep listening on the installed version. Choose **Check for updates now** later to look for a replacement. A withdrawn update does not automatically uninstall an existing version.

**5.x native servers** check signed offers. Containers check for updates within their major version. If a container shows **You’re using a prerelease**, you can keep listening while you wait for the first stable 5.x release. After migration, check **Installed version**. The panel shows an update success message only when it matches the running version.

Follow [5.x updates and recovery](installation-v5.md#updates-and-recovery).

### Households on 3.x

After you sign in, the controls automatically check GitHub for the latest stable release. When an update is available, **↑ Update available** appears beside the version in the footer. Select either to compare versions, read the advice and open the release notes or upgrade instructions.

Select **Check for updates now** to ask GitHub for the latest stable release immediately. Matching versions show **Up to date**. If GitHub is unreachable, listening can continue as usual. Use the same button to try again later.

Only select **Upgrade to v…** if the target is also a 3.x release. If you only see upgrade instructions, ask the person who installed CuckooCue to follow the [steps for your installation](installation.md#persistence-and-upgrades). The panel shows download and verification, backup, startup and the result. You can close it and return later. If playback is active or scheduled within five minutes, try again after listening. If the new service fails its checks, the worker attempts to restore the previous version and reports the outcome.

![Version information on a phone, with the installed and latest versions, the Check for updates now button and the update badge in the footer.](assets/user-guide/en/version-info.png)

On v3.0.13, **View migration guide** opens the 3.x instructions and leaves your data unchanged. Follow the link to **3.x data migration** in the release notes or read the [5.x migration guide](migration.md). This example uses v5.0.0.

![Version panel with a link to the migration guide for a new major release.](assets/user-guide/en/migration.png)

## Read the plan page

Plan details use the theme chosen on **My plans**. On a computer, **Playback controls** and **Listening progress** appear side by side. On a phone, playback comes first, followed by progress and one row for each day of the weekly schedule.

The cover beside the plan name identifies the whole plan. **Playback controls** shows the current track’s artwork from Music Assistant, using its album cover when the track has none of its own. If neither is available, a music note picks up your chosen theme. Pausing keeps the current artwork in place. Before the first track starts, only text appears.

![Track 6 paused at the beginning with Tracks beside the title. The daily goal shows 12 seconds heard and 14:48 remaining.](assets/user-guide/en/playback.png)

| What you see | What it tells you |
|---|---|
| **Tracks** | Open the playlist for this round and choose a track. |
| **Track position** | Position and duration of the current or most recently paused track. **No track started** means the plan has not begun. |
| **Volume** | Current volume of the actual output device. It takes effect immediately. Each speaker keeps its own volume when you switch devices. |
| **Today's listening goal** | Today’s target, time credited and time remaining. The current session countdown appears during playback and pauses, and disappears when the session ends. |
| **Manual session** | The remaining manual time and whether it shares today’s target. |
| **Learning progress** | **Track** is the track within the list, **Play** is its current repeat within this round, and **Playlist round** is the pass through the whole list. |
| **Next session** and **Last operation** | The next scheduled start and the result of the most recent action. Check these after saving or when an action fails. |

**Track position** keeps updating while the page waits for speaker status. If the reported position jumps unexpectedly, the display holds the last confirmed position until reliable readings return. If the audio speeds up or the pitch rises, note the time and whether you just paused, resumed or moved the slider. Select **Export diagnostics** in the footer right away. With default logging, the export includes readings from the last 15 seconds even when progress looks normal. If the problem continues, export again after 30 seconds. No audio is recorded.

To seek, drag **Track position** and release to apply. Arrow keys adjust by seconds. Escape cancels a preview. A playing track continues from the new position. On a paused track the new position takes precedence the next time you choose **Resume**, including with **Restart current track**. Seeking changes neither credited time nor repeat count. The furthest seek is just before the end so that playback can finish the track normally. Seeking is unavailable for an unknown duration, a track shorter than two seconds, an offline output, or a completed or skipped plan.

When you release the **Volume** or **Track position** slider, the page briefly keeps your selection while the speaker catches up. If the old value returns after a few seconds, check that the speaker is online.

## Pause and resume a plan

Open **My plans → Details → Pause plan**. Choose **Resume on a date** and pick a date, or select **Until I resume it**. Confirm with **Pause plan**. No separate save is needed.

![Pause plan offers a date picker and an option to resume manually.](assets/user-guide/en/pause-plan.png)

An amber **Plan paused** badge appears alongside the resume date or **Until manually resumed**. When idle, the home card and plan header turn gray and the cover fades. You can still choose **Play now**. During playback the home card is highlighted and keeps the **Plan paused** badge. The plan drops out of **Next scheduled listening**. Your weekly schedule and progress are preserved.

![The gray plan header shows an amber Plan paused badge, the resume date, Change resume date and Resume plan.](assets/user-guide/en/plan-paused.png)

- The schedule resumes at midnight on the selected date in the plan’s time zone, even with the control page closed. Audio starts at the next scheduled time.
- Open **Details → Change resume date** to adjust the pause. To resume early, choose **Resume plan** and confirm. Missed sessions are skipped.
- Pausing a plan leaves current audio playing. Use **Pause** to stop the audio. Listening on demand or editing the weekly schedule keeps the plan paused.

## Schedule listening and set repeats

New plans start with all seven days off. Open **Edit plan → Weekly schedule**, switch on the days you want, set local start times (24-hour clock) and durations, then select **Save plan**. Leave all days off to listen on demand only. **Cancel** discards the draft.

You can enter `7:30` or `07:30` for half past seven in the morning. When you leave the field or save the plan, both appear as `07:30`. Always use two digits for minutes, as in `7:05`.

![Weekly schedule with a 07:30 start and a 15-minute duration on weekdays. Saturday and Sunday are switched off.](assets/user-guide/en/weekly-schedule.png)

![Mobile weekly schedule with both the Thursday start time of 25:00 and the duration of 121 minutes highlighted in red. The text below explains how to correct them.](assets/user-guide/en/schedule-warning.png)

| Plan setting | How to use it |
|---|---|
| **Plan name**, **Playlist** | Give the plan a familiar name and choose the audio to play. |
| **Plays per track** | 1–20 plays per track per round, including the first play. |
| **Playlist rounds** | 1–100 passes through the playlist, counted across days. |
| Daily **Duration · min** | 1–120 minutes. Sets the day’s scheduled target and the length of a fresh independent manual session. A day with scheduling switched off still has a manual duration. |
| **Resume behavior** | Continue from the saved position or restart the current track when resuming. Restarting a track keeps the current round. |
| **Manual listening** | Choose whether manual listening has its own timer or counts toward today’s target. |

For example, with tracks A and B, three plays per track and two rounds, the order is **AAA BBB → AAA BBB**. When the day’s time runs out, the next session picks up where this one ended. Finishing the last round completes the plan even if minutes remain.

Each start uses the administrator’s configured time zone. A local time skipped by the spring clock change is skipped that day. A time repeated in autumn starts once. Changes to repeats, schedule and timing rules normally apply to the next new session. A paused session retains its settings and remaining time. Saving a device switch takes effect immediately. Changing the playlist prompts for a progress reset. If you see **Saved settings changed elsewhere**, choose **Reload saved plan** and reapply your edit to the latest version.

### Manual time and learning progress

Under **Edit plan → Plan settings → Manual listening**, choose **Separate from daily target** (the default) or **Count toward daily target**, then save. For example, after ten minutes of manual listening with a 30-minute target, the independent option leaves all 30 scheduled minutes available. The shared option leaves 20 minutes. Both advance the same track, repeat and round. Resuming a paused session uses its remaining minutes. Unused session time expires at midnight, while learning progress carries over.

### Continuous playback and fades (experimental)

Starting with 5.2, CuckooCue uses continuous playback for eligible audio after installation or upgrade on Mac, Windows, Linux and NAS. No setting or Docker configuration change is needed. Local MP3s that the server can read and identify are eligible. Other audio and browser receivers use standard playback.

If audio preparation fails before playback, CuckooCue tries standard Music Assistant playback. Once a play command has been sent, a delayed response triggers a player status check to avoid duplicate playback.

When your household server enables continuous playback, **My plans** and **Playback controls** show **Preparing audio…**, **Opening message**, **Fading out…** or **Closing message**. Messages do not count toward listening time. You can still pause during a message or fade-out. Seeking, choosing a track and skipping are temporarily unavailable.

The audio fades in and out for up to three seconds without changing the speaker volume setting. With position-based resume, a 15-minute session counts as 15 minutes in history. The next session picks up at the point corresponding to 14:57. A completed plan stays complete.

![During the closing message, Tracks is disabled and Pause is available.](assets/user-guide/en/audio-fade.png)

**Standard playback** means the plan is using the original playback method. If playback is interrupted, check that your speaker is available before choosing **Resume**.

### Choose a track

Open the plan and select **Tracks** beside the title in **Playback controls**. The list highlights the current track. With 10 or more tracks, you can search by title or track number.

![The track picker highlights track 6 of 13 in Tree House Stories. Each row shows the number, title and duration.](assets/user-guide/en/track-list.png)

- During playback, choosing another track starts it immediately from the beginning.
- While paused, choose a track and press **Resume** when ready. Between sessions, you can choose where to start next time.

Choosing a track updates learning progress and the estimated finish date. The round stays the same and the selected track starts on its first play. If you listen for 12 seconds, jump from track 6 to track 11 and go back, your listening history still shows 12 seconds. Only time actually spent listening counts, including time spent replaying a track.

### Skip a track

In **Playback controls**, choose **Skip track** to skip the rest of the track and any remaining repeats of it in this round. During playback the next track starts immediately. While paused, the next track waits at the beginning until you choose **Resume**.

For example, skip the first five-minute track 12 seconds into a 15-minute scheduled session. Only those 12 seconds count toward today’s goal and listening history. You still have 14 minutes and 48 seconds left. Content progress moves ahead and the estimated finish date is recalculated.

Skipping the last track of a round moves to the first track of the next round. **Skip track** is hidden for a single-track playlist and on the last track of the final round.

### Pause, resume or skip a day

Tap once on **My plans** or in **Details**. The button shows **Pausing…** or **Resuming…** and stays disabled for at least two seconds. A network speaker may still play briefly. Your position is saved when you pause. Time spent waiting for pause confirmation does not count toward listening time.

If there is still no confirmation after about five seconds, choose **Check pause again** or **Check playback again**. Checking a pause never starts playback. Checking a resume does not restart the track. To cancel an unconfirmed resume, choose **Pause** in **Details** or **Pause playback** on **My plans**.

| State | Available action |
|---|---|
| **Ready** or **Session ended** | **Tracks** sets the starting track. **Listen now** starts a new manual session if the plan has a playlist, an available output and time available. |
| **Playing** | **Tracks** switches to the selected track. **Pause** freezes the session timer. **Skip track** starts the next track. **Skip today** pauses playback and marks today as skipped. |
| **Paused** | **Tracks** selects another track and keeps playback paused. **Resume** continues the session. **Skip track** moves to the next track and stays paused. **Skip today** is also available. |
| **Skipped today** | **Undo skip** clears the flag. Then choose **Resume** or **Listen now** to hear audio. A future scheduled start that day can still run. The skip flag expires the next day. |
| **Completed** | All rounds are finished. In **Past plans**, open **Details** and choose **Create from this plan** to start again with fresh progress. |
| **Connecting** or **Unavailable** | Wait for the connection and check the output. |

A 30-minute session that starts at 18:00 and pauses at 18:10 has about 20 minutes left. Resuming at 18:30 gives an approximate finish of 18:50. A pause stays in effect even within the scheduled window. With **Continue from saved position**, pausing at the very end of a track can replay a short tail on resume. Playback then advances to the next repeat or track. Only actual listening consumes session time.

## Choose or change the output

In **Plan settings → Change device**, choose an online output and select **Save**. This saves only the device. **Cancel** restores the previous choice. You can also change the output in **Edit plan** and use **Save plan**. Music Assistant supplies the list. The same physical speaker may appear as both AirPlay and DLNA. Identify it by its name and protocol.

![Study Speaker via AirPlay is selected in Plan settings. Save applies the new output and Cancel keeps the previous one.](assets/user-guide/en/change-speaker.png)

The list loads when the page opens. Choose **Refresh** to look again without losing a draft. Other offline devices are collapsed under **Show offline devices**. The plan’s saved device stays visible even if it goes offline. The service keeps that selection until you change it.

Saving a switch during playback stops the old output and continues the same track and repeat on the new one with the remaining session time. A paused session stays paused. Saving while ready, ended or skipped leaves playback idle. A brief gap is normal. If the new speaker is busy or the old speaker cannot confirm it has stopped, the transfer is refused. If startup fails after the old output stops, the new device can already be saved. Check the device and **Last operation** before retrying.

If **Listen now** or **Resume** reports an offline device, check its power and network. For a browser receiver, reopen it on the device that should play. When it is ready, choose **Retry playback**. Reconnecting alone does not retry the failed manual request.

### Optional: listen temporarily in this browser

The receiver panel uses the theme selected on the control page. To try a story on the phone or computer in your hand, use the browser that has the control page open.

1. In **Edit plan → Plan settings → Output device**, select **Local receiver (this device)**. In the panel, choose **Enable audio** and wait for **Ready to receive**.
2. Choose **Back to controls** to hide the panel. When you see **Connected · not saved**, choose **Save plan**, then **Listen now** or **Resume**.

![The CuckooCue receiver in Terracotta. Enable audio appears below the status message, with Back to controls in the upper right.](assets/user-guide/en/browser-receiver.png)

Keep the control page open and the device awake. You can hide the panel while listening. Refreshing or closing the page disconnects the receiver. To reconnect, choose **Open local receiver** and follow the prompts. Playback with a phone locked or in the background for long periods is experimental. [Browser receiver validation record](../validation/v2-persistent-receiver.md)

## Add and manage playlists

Open a playlist card in **Library** to see its tracks. Choose **← All playlists** to return. The four navigation links stay available while viewing or editing a playlist. Library uses the theme you chose on the home page.

![Library shows all four navigation links above the playlist cards.](assets/user-guide/en/library.png)

**Library** shows the playlists in Music Assistant. Family members work on the same playlists. A source provider can limit which changes are available.

1. Choose **New playlist**, enter a name and select **Upload audio files**. Select multiple audio files in one file dialog. The editor checks the files before saving. For an existing playlist, open it and choose **Edit playlist**.
   On a 5.x native server, uploads require a shared audio folder that Music Assistant can read. If the folder is unavailable, select **Choose existing audio** or reconnect the folder and try again.
   ![The playlist editor shows upload and selection controls, editable Title and Album fields, reorder arrows and Save.](assets/user-guide/en/playlist-editor.png)

2. To reuse audio already indexed by Music Assistant, choose **Choose existing audio**, search, select tracks and choose **Add selected audio**. Tracks already in the editor are marked.
   ![Home Again is selected. The two tracks already in the playlist are marked Already added, and Add selected audio is available.](assets/user-guide/en/choose-audio.png)

3. Use the up and down arrows to change track order. **Remove** takes a track out of the list and keeps its audio file. For supported uploads, edit **Title** and **Album** inline, use filenames as titles, or set an album for selected tracks.
4. Choose **Save** and wait for confirmation. **Cancel** asks whether to discard unsaved changes. After a failed save, **Retry save** continues the same operation. For a partial save, reopen the playlist and check what Music Assistant accepted before making more changes.
   If you see “Music Assistant could not read the uploaded audio”, keep the editor open. Check the files and make sure Music Assistant scans the folder CuckooCue writes to. Once fixed, choose **Retry save** without uploading again.
5. **Use in a plan** opens the selected plan for editing. **Save plan** applies the choice. Replacing an existing plan’s playlist prompts to reset its old learning progress.

Use the filter beside Library search to show only playlists created or imported by this installation. The browser remembers your choice. Music Assistant’s own editable playlists can be renamed. Legacy file-based lists take their names from filenames, but eligible lists still allow track edits and deletion. Manage read-only lists at their source. Edit a given list in one place at a time. A listening round keeps its saved track order, and a later round picks up the changes.

**Delete playlist** asks for confirmation and preserves the audio files. A playlist referenced by a plan, draft or saved session in this installation cannot be deleted. The screen identifies the plans using it.

## Create a plan from a past plan

Open **Past plans** to see the most recently ended plan first. Each entry shows **Completed on** or **Cancelled on** and the date in your household’s time zone.

![Past plans lists completed and cancelled plans in order of their end dates.](assets/user-guide/en/past-plans.png)

Choose **Details** to see the original progress, weekly schedule and end date. Choose **Create from this plan** to reuse its playlist, speaker and schedule. Adjust the name or settings, then choose **Save plan**. The new plan appears in **My plans** with playback and learning progress starting from zero. The original stays in **Past plans** with its saved progress.

![Past plan details show the cancellation date and the Create from this plan button.](assets/user-guide/en/past-plan-detail.png)

## Start a plan again from the beginning

In **Edit plan → Advanced**, choose **Reset learning progress…**. This marks the draft. **Keep current progress** or **Cancel** lets you back out. To proceed, choose **Save and reset**, read the confirmation and confirm again. This stops the plan and clears its saved track, repeat and round. **The reset cannot be undone.** It does not restore minutes already spent from today’s shared budget. A time change, connection problem or silent speaker does not require a reset.

## Troubleshooting and diagnostics

| What happened | What to check |
|---|---|
| The page will not open or asks for sign-in | Use the address supplied by your administrator and sign in with the household account. Ask for a password reset code if needed. |
| The plan is silent | Check its saved output, power, connection, device volume and system mute. Refresh the device list after connecting a speaker. Once online, select **Retry playback**. |
| No sound at a scheduled time | Check whether the plan is paused, then check the day switch, time, skip flag, remaining target and whether all rounds are complete. A scheduled session avoids interrupting unrelated music on the speaker. |
| A button is dimmed or shows a spinner | Wait for the current action to finish. To save edits, check the name and playlist. For a local output, wait for verification. Look at **Last operation** for the actual result. |
| A playlist is missing or in the wrong order | Wait for the save, then choose **Refresh**. To reorder an editable list, open **Edit playlist**, use the arrows and save. |
| The receiver panel fails to appear | Open the control page on the device you want to hear. Refresh once after an upgrade, then enable audio again. |
| Playback was interrupted by a shutdown | Resume from the most recent saved position. A short passage may repeat. Starting a new round or loading a long playlist can also introduce a brief gap. |

Session timing follows actual playback. Pauses, connection waits and buffering can delay the end time. If you contact your administrator, include the time, plan name, visible state and **Last operation**.

The lower-left corner of the control page shows the running version. Include this information when reporting a problem.

Choose **Export diagnostics** at the bottom of the control page to download a ZIP with sanitized recent logs, version and progress information. Exporting leaves playback and unsaved edits alone. The archive excludes audio, passwords, access tokens, raw configuration and the database, but contains timestamps, plan/session numbers and anonymized device identifiers. Share it privately with a trusted maintainer. By default logs rotate through seven files of about 10 MB each, so export soon after an incident. See [logs and diagnostics](observability.md).

### Update availability

If you see **A different major version is available** or **Installation files are not ready**, keep your current installation. Keep preview data separate. A failed connection shows **Couldn’t check GitHub**.
