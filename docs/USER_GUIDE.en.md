# Household guide to English Listening

**English** · [简体中文](USER_GUIDE.md)

English Listening plays Music Assistant playlists on a weekly schedule. It remembers the track, position, repeat and playlist round between sessions. If you are setting up the service for the first time, start with the [installation guide](installation.md).

## Start your first session

1. Open the listening address supplied by your administrator on your phone or computer. Sign in with the household account. On first setup, the Mac wizard supplies the one-time credential automatically. For a Compose installation, ask your administrator for the setup code. Choose a password of 8–128 characters.
2. In **My plans**, choose **Create plan** or open an existing plan through **Details → Edit plan**. Then select a playlist and an online **Output device**, then choose **Save plan**. You can create a playlist in **Library** first.
3. Choose **Listen now**, adjust **Volume**, and check the track name and **Learning progress**. Use **Pause** for a break, **Resume** to continue, or **Skip today** to put the plan aside for the day.

![Breakfast Stories in My plans shows the next scheduled start, the remaining time and the Details button.](assets/user-guide/en/my-plans.png)

The household shares the plans. Use **Past plans** to view a completed or cancelled plan. **Create from this plan** copies its settings into a new plan with fresh progress. Each installation plays one plan at a time. Starting another plan pauses the active one, even if it uses another speaker. Manual playback can replace music on the selected speaker. Stagger the weekly schedules if the family uses several plans.

## Voice announcements

In **Edit plan**, **Voice announcements** is on by default. A new manual or scheduled session starts with a short spoken cue. Reaching the session time limit plays an ending cue. Finishing the last playlist round plays a single plan-completion message. Pausing, resuming, switching speakers and reconnecting are silent. The cues use the selected output and are excluded from listening time and learning progress.

Each cue opens with *Ripples*, a short piano and harp prelude. Xiaoxiao reads the Mandarin announcements and Ana reads the English announcements. The recordings play offline. If a cue file is missing, the lesson still starts and ends normally.

**Announcement language** defaults to **Follow page language**. Save the plan in the language you want to hear, or select Chinese or English explicitly. A scheduled session uses the saved choice even with the page closed. Older plans without a saved language initially use English.

![Voice announcements is on and Announcement language is set to English voice.](assets/user-guide/en/voice-prompts.png)

## Interface language

Use the language menu at the top of the control page to follow the browser language or choose English or Simplified Chinese. The Library shares that browser’s preference. Switching language preserves the current plan draft and playback progress. Plan names, track titles, playlists, filenames and device names retain their original text.

## Read the plan page

![The Little Bear is playing at 2:08 of 5:12. The daily goal, session countdown and learning progress appear below.](assets/user-guide/en/playback.png)

| What you see | What it tells you |
|---|---|
| **Track position** | Position and duration of the current or most recently paused track. **No track started** means the plan has not begun. |
| **Volume** | Current volume of the actual output device. It takes effect immediately. Each speaker keeps its own volume when you switch devices. |
| **Today's listening goal** | Today’s target, time credited and time remaining. The current session countdown appears during playback and pauses, and disappears when the session ends. |
| **Manual session** | The remaining manual time and whether it shares today’s target. |
| **Learning progress** | **Track** is the track within the list, **Play** is its current repeat within this round, and **Playlist round** is the pass through the whole list. |
| **Next session** and **Last operation** | The next scheduled start and the result of the most recent action. Check these after saving or when an action fails. |

To seek, drag **Track position** and release to apply. Arrow keys adjust by seconds. Escape cancels a preview. A playing track continues from the new position. On a paused track the new position takes precedence the next time you choose **Resume**, including with **Restart current track**. Seeking changes neither credited time nor repeat count. The furthest seek is just before the end so that playback can finish the track normally. Seeking is unavailable for an unknown duration, a track shorter than two seconds, an offline output, or a completed or skipped plan.

## Schedule listening and set repeats

New plans start with scheduled listening disabled. Open **Edit plan → Weekly schedule**. Choose the days, local start times (24-hour clock) and durations, then enable listening and **Save plan**. The amber status bar means disabled and the teal bar means enabled. While editing, a clock marks an unsaved change. **Cancel** discards the draft. Disabling the weekly schedule preserves your arrangements and allows manual listening. Use **Pause** to stop audio already playing.

![Weekly schedule with a 07:30 start and a 15-minute duration on weekdays. Saturday and Sunday are switched off.](assets/user-guide/en/weekly-schedule.png)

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

### Pause, resume or skip a day

| State | Available action |
|---|---|
| **Ready** or **Session ended** | **Listen now** starts a new manual session if the plan has a playlist, an available output and time available. |
| **Playing** | **Pause** freezes the session timer. **Skip today** pauses playback and marks today as skipped. |
| **Paused** | **Resume** continues the session. **Skip today** is also available. |
| **Skipped today** | **Undo skip** clears the flag. Then choose **Resume** or **Listen now** to hear audio. A future scheduled start that day can still run. The skip flag expires the next day. |
| **Completed** | All rounds are finished. In **Past plans**, choose **Create from this plan** to start again with fresh progress. |
| **Connecting** or **Unavailable** | Wait for the connection and check the output. |

A 30-minute session that starts at 18:00 and pauses at 18:10 has about 20 minutes left. Resuming at 18:30 gives an approximate finish of 18:50. A pause stays in effect even within the scheduled window. With **Continue from saved position**, pausing at the very end of a track can replay a short tail on resume. Playback then advances to the next repeat or track. Only actual listening consumes session time.

## Choose or change the output

In **Plan settings → Change device**, choose an online output and select **Save**. This saves only the device. **Cancel** restores the previous choice. You can also change the output in **Edit plan** and use **Save plan**. Music Assistant supplies the list. The same physical speaker may appear as both AirPlay and DLNA. Identify it by its name and protocol.

![Study Speaker via AirPlay is selected in Plan settings. Save applies the new output and Cancel keeps the previous one.](assets/user-guide/en/change-speaker.png)

The list loads when the page opens. Choose **Refresh** to look again without losing a draft. Other offline devices are collapsed under **Show offline devices**. The plan’s saved device stays visible even if it goes offline. The service keeps that selection until you change it.

Saving a switch during playback stops the old output and continues the same track and repeat on the new one with the remaining session time. A paused session stays paused. Saving while ready, ended or skipped leaves playback idle. A brief gap is normal. If the new speaker is busy or the old speaker cannot confirm it has stopped, the transfer is refused. If startup fails after the old output stops, the new device can already be saved. Check the device and **Last operation** before retrying.

If **Listen now** or **Resume** reports an offline device, check its power and network. For a browser receiver, reopen it on the device that should play. When it is ready, choose **Retry playback**. Reconnecting alone does not retry the failed manual request.

## Use this computer or phone as a speaker

The **Local receiver (this device)** preview uses the speakers of the device displaying the control page. For a network speaker, you can close the browser and the server will still start scheduled playback. For a browser receiver, keep the page open and the device awake.

1. In **Edit plan → Plan settings → Output device**, select **Local receiver (this device)**. The receiver panel opens inside the control page. **Open local receiver** reopens the same panel.
2. Choose **Enable audio** and wait for **Ready to receive**. The panel uses the household session. Opening it grants no sound permission by itself.
3. Choose **Back to controls** or **Back to listening controls**, or press Escape. The panel closes while its connection and plan draft stay active.
4. Check for **Connected · not saved**, then choose **Save plan**. You can confirm a freshly verified receiver even if its device ID is the same as before. Start or resume playback from the plan.

![The local receiver shows Audio not enabled and the Enable audio button.](assets/user-guide/en/browser-receiver.png)

One control page can reuse its receiver across plans. Reopening the panel shows the connection, track when available and live software volume. The plan controls playback. Check the operating system’s volume and mute setting too. In the saved view, the shortcut appears when this browser’s saved receiver is offline. If the plan uses a different computer, open the page on that computer.

After a lock, sleep or network interruption, an audio-enabled page makes a limited number of automatic reconnect attempts. Leave it open. Choose **Reconnect** if needed, then **Resume** in the plan. **Disconnect** stops automatic recovery until you enable the receiver again. Closing, refreshing or leaving the control page ends its receiver; enable audio again on the new page. If **Save plan** stays disabled, reopen the panel, wait for readiness, then return so the plan can verify the device. Connecting and verifying leave the plan unsaved.

**Ready** means the browser can receive audio. Playback may still be paused, buffering or waiting for the previous output to stop. Detection can lag briefly after disconnection. The saved listening position and remaining time allow recovery. A ready receiver can also play at the plan’s next scheduled time. An administrator who opens the separate `/receiver` page must keep that tab open for the life of its connection.

Foreground use on phones and tablets is experimental. Adding a Home Screen icon is convenient for opening the controls. It does not keep a phone awake for unattended listening. The preview has software checks on an awake Mac running Chrome. Windows Chrome/Edge, physical iPhone/iPad sound, long periods in the background, lock-screen playback and idle scheduled starts have separate acceptance limits. See the [receiver validation record](../validation/v2-persistent-receiver.md).

## Add and manage playlists

**Library** shows the playlists in Music Assistant. Family members work on the same playlists. A source provider can limit which changes are available.

1. Choose **New playlist**, enter a name and select **Upload audio files**. Select multiple audio files in one file dialog. The editor checks the files before saving. For an existing playlist, open it and choose **Edit playlist**.
   ![The playlist editor shows upload and selection controls, editable Title and Album fields, reorder arrows and Save.](assets/user-guide/en/playlist-editor.png)

2. To reuse audio already indexed by Music Assistant, choose **Choose existing audio**, search, select tracks and choose **Add selected audio**. Tracks already in the editor are marked.
   ![Home Again is selected. The two tracks already in the playlist are marked Already added, and Add selected audio is available.](assets/user-guide/en/choose-audio.png)

3. Use the up and down arrows to change track order. **Remove** takes a track out of the list and keeps its audio file. For supported uploads, edit **Title** and **Album** inline, use filenames as titles, or set an album for selected tracks.
4. Choose **Save** and wait for confirmation. **Cancel** asks whether to discard unsaved changes. After a failed save, **Retry save** continues the same operation. For a partial save, reopen the playlist and check what Music Assistant accepted before making more changes.
5. **Use in a plan** opens the selected plan for editing. **Save plan** applies the choice. Replacing an existing plan’s playlist prompts to reset its old learning progress.

Use the filter beside Library search to show only playlists created or imported by this installation. The browser remembers your choice. Music Assistant’s own editable playlists can be renamed. Legacy file-based lists take their names from filenames, but eligible lists still allow track edits and deletion. Manage read-only lists at their source. Edit a given list in one place at a time. A listening round keeps its saved track order, and a later round picks up the changes.

**Delete playlist** asks for confirmation and preserves the audio files. A playlist referenced by a plan, draft or saved session in this installation cannot be deleted. The screen identifies the plans using it.

## Start a plan again from the beginning

In **Edit plan → Advanced**, choose **Reset learning progress…**. This marks the draft. **Keep current progress** or **Cancel** lets you back out. To proceed, choose **Save and reset**, read the confirmation and confirm again. This stops the plan and clears its saved track, repeat and round. **The reset cannot be undone.** It does not restore minutes already spent from today’s shared budget. A time change, connection problem or silent speaker does not require a reset.

## Troubleshooting and diagnostics

| What happened | What to check |
|---|---|
| The page will not open or asks for sign-in | Use the address supplied by your administrator and sign in with the household account. Ask for a password reset code if needed. |
| The plan is silent | Check its saved output, power, connection, device volume and system mute. Refresh the device list after connecting a speaker. Once online, select **Retry playback**. |
| No sound at a scheduled time | Check the saved weekly status, day switch, time, skip flag, remaining target and whether all rounds are complete. A scheduled session avoids interrupting unrelated music on the speaker. |
| A button is dimmed or shows a spinner | Wait for the current action to finish. To save edits, check the name and playlist. For a local output, wait for verification. Look at **Last operation** for the actual result. |
| A playlist is missing or in the wrong order | Wait for the save, then choose **Refresh**. To reorder an editable list, open **Edit playlist**, use the arrows and save. |
| The receiver panel fails to appear | Open the control page on the device you want to hear. Refresh once after an upgrade, then enable audio again. |
| Playback was interrupted by a shutdown | Resume from the most recent saved position. A short passage may repeat. Starting a new round or loading a long playlist can also introduce a brief gap. |

Session timing follows actual playback. Pauses, connection waits and buffering can delay the end time. If you contact your administrator, include the time, plan name, visible state and **Last operation**.

Choose **Export diagnostics** at the bottom of the control page to download a ZIP with sanitized recent logs, version and progress information. Exporting leaves playback and unsaved edits alone. The archive excludes audio, passwords, access tokens, raw configuration and the database, but contains timestamps, plan/session numbers and anonymized device identifiers. Share it privately with a trusted maintainer. By default logs rotate through seven files of about 10 MB each, so export soon after an incident. See [logs and diagnostics](observability.md).
