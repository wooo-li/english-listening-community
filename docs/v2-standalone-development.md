# 2.0 standalone controls: shared-MA development profile

This document records the 2.0 development baseline. For the current 2.1 deployment and library, see [Installation](installation.md) and [2.1 playlist management](design/playlist-management-v2.1.md).

Historical status at the time of the 2.0 preview: implementation and validation were in progress. This is an
operator-managed development profile, not the finished installer for families.
Both 1.0 and 2.0 are development environments that have not entered household
production use. The 1.0 application and its configuration remain separate from
2.0. Network speakers, including the
B&W Zeppelin scenario, remain a mandatory 2.0 product requirement; this profile
does not establish that acceptance.

**Web receiver dev13 development preview — deployed 2026-11-13:** the same-origin
receiver passed Mac software integration with the real shared MA server, 439
backend tests locally and in the NAS image, 351 UI checks, isolated NAS receiver
and control-page checks, and state-preserving v2 promotion. Windows/iOS, physical
sound and B&W hardware acceptance remain separate product gates. See the
[deployment and acceptance record](../validation/v2-web-receiver.md).

See the [2.0 feasibility design](design/v2-feasibility.md) for the intended product
boundary and the [1.0 baseline](release-notes/1.0-baseline.md) for the frozen release.

## What runs

Add one English Listening application container with its own source/image,
private configuration, persistent data directory and published HTTP port. It
connects to the existing MA server. Do not replace, restart or reconfigure the
1.0 application, HA, MQTT broker or MA to enable this profile.

```text
Browser: standalone controls and Library
                  |
             same-origin HTTP
                  |
        2.0 development application
        separate database and login
                  |
           Music Assistant API
                  |
       existing Music Assistant server
         shared library and audio files
                  |
       MA network speakers / Web receivers
```

The application container does not require HA, MQTT, host networking or its own
LAN discovery. It needs HTTP access to the existing MA endpoint. A separate
dedicated receiver page supplies browser audio; opening the standalone control
page alone does not create an audio receiver. Visiting MA is no longer necessary
to open this v2 receiver.

The staged [v2 Web receiver candidate](design/browser-receiver.md#v2-standalone-proposal--2026-11-12)
adds a same-origin `/receiver` page, verified output selection and managed-session
lifecycle using this framework. It reuses the application container, SQLite,
local login and MA credential. It adds no HA/MQTT, database service, CDN runtime
or separately installed client. NAS deployment is recorded separately below;
these implementation choices alone do not establish platform or physical sound
acceptance.

The existing HA mode remains the default when `auth_mode` is omitted. Existing
HA deployments retain their HA authentication, MQTT presentation and scheduling
behavior. `auth_mode: "local"` selects the independent login and control page.

## Required separation

| Item | Development profile |
| --- | --- |
| Container and HTTP port | Additional application container and an unused published port |
| Config and persistent state | Dedicated private mount; never the 1.0 data directory or database |
| Database writer | One application process per development database |
| Audio root and playlist catalog | Intentionally shared with existing MA |
| Outputs | Shared MA device catalog; each plan saves its own selected output |
| Scheduling | Enabled or disabled per plan through that version's GUI; no development-wide lock |
| MQTT | Not used by the standalone profile; its config sets `mqtt: {}` |

Do not copy another instance's session/recovery state into the new database.
Private state must remain outside the audio root. Back up the new state directory
separately. Stopping or removing the development container must not stop 1.0 or
delete shared audio/library files.

## Configuration contract

These are private deployment settings, not family-facing UI options:

| Setting | Meaning |
| --- | --- |
| `auth_mode: "local"` | Independent household sign-in and standalone controls |
| `mqtt: {}` | Disable the HA/MQTT presentation path for this standalone profile |
| `ma_url`, `ma_token` | Existing MA connection and backend credential; never returned to the browser |
| `provider_id` | Existing `filesystem_local` provider instance used by imports |
| `audio_root` | Mount of the existing audio directory understood by that MA provider |
| `data_dir` | Dedicated development database, upload staging and private setup-code directory |
| `public_url` | Exact browser origin at the application root, including its published port |
| `port` | Application listener port; an operator may publish a different external port |
| `player_id` | Optional initial real output ID; empty means no output selected |

Local-mode JSON loading supplies empty `ha_url` and `player_id` when omitted.
A user selects an actual MA device through **Edit plan → Plan settings → Output
device**. There is no development output allowlist. The server does not translate
a label such as "local receiver" into another ID. In the staged candidate, the
control page resolves its temporary local-device choice through an authenticated
launch result and saves only the verified real MA output ID.

The retired `dev_mode` and `dev_player_ids` JSON fields are ignored by `Config.load`
so an earlier private config can still load. They no longer lock scheduling or
restrict output selection; remove them from maintained configs. New templates
do not include them.

Validate private settings with the existing `python -m listening --config ...
--check` command before starting the development instance. Current setup tools
do not provide a complete standalone installer or automatic backend provisioning.

## Operator launch example

This remains a development workflow. Create a fresh private data directory and
place an edited copy of `app-config.standalone-dev.example.json` at its
`config.json`. Set the existing MA URL, server credential, filesystem provider,
public browser origin and timezone. An omitted or empty initial `player_id` starts
with no output selected; choose a device in the GUI before playing. The internal
listener stays at 8098 with the supplied
Compose file; its default external port is 19098.

```sh
# Run from the 2.0 checkout, with these paths set for your own installation.
EL_V2_DATA_DIR=/absolute/private/v2-data AUDIO_DIR=/absolute/shared/audio \
  docker compose -p listening-v2-dev -f compose.v2-dev.yaml up -d --build
```

Open the configured public URL. Retrieve `setup-code.txt` privately from the new
data directory and use it to create the household account. Do not substitute the
1.0 data directory. In **Edit plan**, select a network output or open the
dedicated receiver through **Local receiver (this device)** as described below.
Choose an existing playlist, Save, then Listen now. The older
[test receiver](../tools/v2-feasibility/web-receiver/README.md) remains an isolated
feasibility tool, not the family-facing launch path.

## Web receiver workflow

This workflow is available in the **deployed dev13 development preview**. It
retains operator-managed installation and does not claim a finished consumer
installer or background/lock-screen playback support.

1. Open the desired plan and choose **Edit plan → Plan settings → Output device
   → Local receiver (this device)**. This refers to the device/browser running
   Controls, not the NAS or another computer.
2. Selection tries to open/focus the separate receiver immediately. If blocked,
   **Open local receiver** provides a direct retry. An existing receiver is reused
   without navigation or an audio-session restart.
3. In the receiver page, click **Enable audio**. It uses the existing same-origin
   household login; the browser does not receive MA credentials. An expired
   login returns through the fixed local receiver route after sign-in.
4. Click **Back to listening controls**. It focuses the opener, or opens Controls
   separately when there is no opener. It leaves the receiver page connected.
5. The output draft shows **Connected · not saved** after authenticated identity
   verification. Click **Save plan** to bind it. Opening, connecting and refreshing
   never save a plan or issue a playback command.
6. Start/resume from the plan. Saving an output change still switches a playing
   session immediately; a paused session stays paused. A separately eligible
   scheduled start can use its already-saved ready receiver.

The receiver has connection status, current metadata when available, its own
live software volume, audio/reconnect/disconnect actions and a link to Controls.
It has no duplicate Listen now/Pause/Resume or **Use for this plan** button.
Volume does not become a plan default, is not copied from another output, and
does not change OS volume or unmute the OS.

In normal plan view, an offline receiver associated with this browser has an
**Open local receiver** shortcut. For another device/browser, the UI asks the
user to open the receiver there; it never rebinds the plan to the current device
merely because that other device is offline. Reconnection restores availability,
not an interrupted stream: use **Resume** in the plan. Progress and remaining
listening time are kept according to the managed-session recovery rules.

Device catalog behavior remains initial load and manual **Refresh**. A launch
has bounded one-second status checks for up to two minutes. Lifecycle messages
only request a fresh authenticated receiver status read; they cannot bind an
output. Existing plan/player polling continues, and fresh offline player evidence
can override an older cached ready indication. There is no new ten-second full
catalog refresh. The Weekly schedule banner follows the real plan state, not
receiver connectivity or a development-wide lock.

Mac Chrome software checks have passed with real MA. Windows Chrome/Edge remains
an intended desktop target requiring a real platform run. Phone/tablet
foreground playback is experimental; the candidate offers a PCM path and a
foreground notice. Real iPhone/iPad, lock-screen, background and long-idle
scheduled playback are not accepted. The UI's device is the browser/OS audio
output, not a directly selected server soundcard. Keep the receiver page open;
closing Controls alone does not close it.

### Candidate lifecycle and validation limits

The candidate uses a session-bound one-use admission ticket, SDK identity plus a
fresh marker verified against MA, generation-fenced leases and owned-session
render permits. The configured telemetry interval is one second, freshness
threshold five seconds and server monitor interval approximately half a second.
Timer/mock tests establish the intended lease branch, not an unconditional
five-second physical stop guarantee. Network delay, stalled processes, browser
freezing and output buffers need actual integration acceptance.

The browser reports render-clock evidence from native source intervals, with
overlaps counted once and reported base/output latency subtracted. Engine combines this with owned-queue evidence;
MA's advancing time or decoded/submitted chunks alone are insufficient. This is
software evidence, not proof that a physical speaker was audible. Interrupted
receivers must reconnect and Resume explicitly; stale permits cannot start audio
or overwrite a newer displayed session. Midnight still expires unused daily time
without clearing learning progress.

The real pinned SDK has registered and played against the shared MA server on
Mac Chrome. The full test observed `AA BB CC` twice (12 occurrences), preserved
first samples despite a 750 ms admission delay, checked native rate-1 output and
tail draining, and verified tab-close freezing, stable identity, silent reopen,
same-session Resume and Pause. A final renderer-generation refinement passed a
separate three-clip/lifecycle regression. These are software checks in a muted,
headless browser, not a human sound confirmation. See the
[completed candidate record](../validation/v2-web-receiver.md) for exact scope.

All SDK assets and licenses are bundled locally; runtime needs neither a CDN nor
a Node service. The candidate advertises FLAC/PCM, with PCM for Safari/Apple
mobile, and excludes unused Opus binaries. Its single-device `quality-local`
path disables speed/sample correction and uses one constant scheduling offset
per SDK stream to preserve held opening samples. It does not promise multiroom
synchronization with another speaker.

Held PCM is bounded by 60 audio seconds, 32 MiB and 1,024 chunks. Those are audio
buffer limits, distinct from the five-second connection freshness threshold;
neither proves physical audibility. Fully drained final EOF may advance learning
with at most the smaller of 250 ms and 1% of remaining queued media as a rounded
metadata tail, after at least 99% was rendered. This does not add time credit or
relax intermediate-track boundaries. A 59.9719/60-second group credits 59.9719
seconds rather than rounding up to 60.

NAS image build, installed runtime/source checks and state-preserving v2 promotion
have passed. Actual Windows, iPhone/iPad, physical sound and mandatory
network-speaker checks remain product gates. The [receiver design](design/browser-receiver.md)
distinguishes those from the completed software/deployment results.

### Deployed NAS preview and preservation

The live v2 application now runs dev13 and is healthy, with code/static hashes
matching the validated image. The account and private configuration, three saved
plans and their revisions were preserved. Application logs retain private
directory/file modes and the host owner's access, with seven total files of
10 MiB each configured for rotation. Existing v1, MA, HA and MQTT services were
not replaced or restarted. A consistent pre-upgrade backup and rollback path
were prepared; this run did not execute a rollback rehearsal.

Isolated NAS checks passed 439 tests on Python 3.14.7, three real clips with
playing/paused seek and selected-device volume, the actual Open/Enable/Back/Save
flow without autoplay or schedule changes, and two immediate silent reopens.
An initial controls attempt timed out before the successful same-harness retry;
its cause was not preserved. The acceptance record keeps both observations.

## Runtime controls and shared outputs

Use **Edit plan → Schedule → Enabled / Disabled → Save plan** to control scheduled
starts for each plan in either version. New plans default to Disabled, but users
may enable them; no server-wide development lock overrides the GUI. Disabled
preserves the timetable and learning progress and still permits Listen now and
Resume. It does not stop an already playing session; use Pause for that.

Each application engine retains the one-active-plan rule. Separate 1.0 and 2.0
engines do not coordinate ownership, reserve devices or arbitrate cross-instance
conflicts. Both may select any available output supplied by their shared MA,
including network speakers and Web receivers. The normal checks for an online,
enabled output, busy scheduled targets and confirmed output changes remain in
place; these are not a cross-instance lock. A manual Listen now may replace the
target queue, and Pause or Volume from either version can affect that same device.
Users manage accepted conflicts by coordinating schedules and controls in the
two GUIs, or by choosing separate outputs. The candidate's own managed Web
receivers additionally require this v2 instance's current render permit; shared
MA visibility does not authorize arbitrary external streams to render through
them. That scoped guard does not make ordinary shared speakers independent or
provide a global cross-version coordinator.

A missing selected receiver stays offline; the service never falls back to
another speaker. An empty selection cannot start playback or change volume.
Device catalog refresh happens
when the control view initially loads and through its Refresh action; a newly
opened plan view can request its initial catalog again. There is no periodic
ten-second device refresh. Progress/status polling does not perform LAN discovery
or change the selected output.

A dedicated Web receiver remains useful for repeatable software tests, but it is
not a system restriction. Selecting network speakers is allowed; mandatory B&W
Zeppelin playback and acoustic acceptance are still unfinished validation work.

## What sharing MA means

Both applications see the same playlist/audio catalog. Uploading and committing
new content deliberately adds files and a playlist to that shared library. The
existing importer uses separate job directories, reservations and publication
checks to avoid replacing unrelated files. Its subsequent `music/sync` indexes
the configured filesystem provider for tracks/playlists; that indexing is not
limited to the newly created playlist.

MA's process, version, credentials, provider configuration and availability are
also shared. A backend restart, upgrade or library problem can affect both
applications. This development profile does not automate those changes. Output
queues and live volume are shared too, so independent app databases do not provide
playback isolation. There is no automatic cross-instance conflict prevention.

## Standalone login and first ownership claim

The [local authentication module](../listening/local_auth.py) supports one owner
account for the household. The first visitor cannot claim the server merely by
reaching its LAN address: account creation also requires a private setup code.

Before the first account exists, the server accepts an operator-supplied
`EL_SETUP_SECRET` or creates `setup-code.txt` in the dedicated data directory
with mode `0600`. The operator retrieves and delivers that code privately. The
public login page, authentication status endpoint and context endpoint never
return it. Do not put the code in a URL, public report or repository.

The user enters the setup code, username and a password of 8–128 characters.
Account creation consumes initial-claim authorization; later claims are rejected,
including after a restart. The private setup-code file may remain on disk but
cannot reclaim an existing account. The implementation assumes a single process
and writer for its database.

Passwords use salted scrypt with bounded work outside the event loop. Persistent
sessions store hashes rather than raw cookie values, expire after inactivity and
have an absolute lifetime. Cookies are HttpOnly and SameSite; HTTPS deployment
also marks them Secure. Mutations require the configured browser Origin and the
application's request header, and login/setup attempts are rate limited. HA and
MA credentials are not used as household passwords or exposed to the browser.

Plain HTTP is limited to a trusted LAN development environment: it does not
encrypt passwords, setup codes, session cookies or application traffic. Do not
publish this profile directly to the internet. Use its exact configured origin;
opening an alternative host/port can cause CSRF checks to reject requests.

The container administrator can issue a one-use password reset code. See [household password recovery](installation.md#reset-the-household-password). Cookies are scoped to host/path rather than port, so
multiple local-mode instances on the same hostname need an explicit session
isolation design. The local cookie name differs from the existing HA-mode cookie.

## Browser implementation and language

The standalone page reuses the existing plan card through a small in-memory
presentation adapter. Card actions become same-origin HTTP requests directly to
the listening service; no real HA or MQTT connection is made by that adapter.
The bundled card must match the HA card, including command acknowledgements and
error/status descriptors. The protected Library keeps upload, preview, playlist
selection and review-before-save behavior, with a link back to standalone plans.

HA mode continues to follow the HA user's language. Standalone mode defaults to the
browser language for English/Simplified Chinese. Its global header picker offers
Automatic, English and Simplified Chinese. A manual choice overrides the browser until the
user selects Automatic again; it is remembered in this browser for this origin. User-authored plan and playlist
names remain unchanged. The preference is not a plan setting and does not change a saved schedule or
learning progress. Same-origin tabs and Library subscribe to live preference
changes without rebuilding inputs, files or uploads. HA mode ignores this local
preference and retains HA-user language behavior. User-provided names always
remain unchanged, even when they match a translatable system label.

## Deferred Web-device issue

The current MA Web output is used for development only.
[WEB-001](../validation/browser-receiver-poc.md#web-001--built-in-ma-web-player-after-background-inactivity)
records background inactivity, observed Chrome freezing and recovery on returning
to the same tab. Its initial disconnect cause and associated upstream HTTP 500
are unresolved. Its browser-freeze investigation remains deferred; the dedicated
receiver's Mac software result does not close that upstream issue or remove the
mandatory network-speaker acceptance requirement. The staged receiver candidate
handles basic loss/freeze conservatively; it does not claim to prevent browser
suspension or provide always-on background scheduling.

## Verification and remaining gates

Backend verification uses temporary databases and fake MA/HA endpoints. Current
checks must cover local authentication and first-claim races, per-plan scheduling
controls, empty selections, exact selected-output targeting, shared importer
constraints and existing engine/HA compatibility. The former development-wide
schedule/output guards are removed; their old tests are historical evidence for
that earlier slice, not current requirements. Automated checks do not establish
physical sound or a finished installer.

The [dev13 receiver record](../validation/v2-web-receiver.md) records 439 backend
passes locally and in the NAS image, 351 UI passes, actual-SDK/shared-MA results,
isolated NAS receiver/controls checks and the verified live v2 upgrade. Those
distinct results must not be conflated with human sound or other-platform
acceptance.

The [first slice record](../validation/v2-standalone-development.md) preserves
291 backend tests on Mac and NAS, 27 standalone browser cases, 15 HA Library
regressions, real shared-MA UI controls and the separately deployed NAS app.
Those results were obtained before the runtime restrictions were removed and
remain unchanged as a dated record; see its appended policy update. They are not
substitutes for the later dev13 source/runtime validation.

Actual acoustic output has not been confirmed by a person. Consumer
server/receiver installers, guided MA setup, owner recovery, credential rotation
and mandatory network-speaker acceptance remain product gates. Do not infer
those results from backend, browser or receiver state tests alone.
