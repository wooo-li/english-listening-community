# Local speakers on macOS and Windows

Historical feasibility study (November 2026). For the 2.1 in-page receiver, see the [household guide](../USER_GUIDE.md). At the time, native receivers were being evaluated for a NAS-hosted service
stack with audio output on a separate computer. On 2026-11-11, scoped software
checks passed using Sendspin CLI 0.4.0 on Apple-silicon macOS against MA 2.10.9.
See the [native receiver validation](../../validation/native-receiver-macos.md).
Actual sound was not confirmed because the operator was using remote desktop.
This is not production installation, unattended-operation or Windows acceptance.

The [browser receiver](browser-receiver.md) remains a technically demonstrated,
zero-install alternative whose dedicated UI was not yet integrated at the time of this study.
The [direct-file backend proposal](local-playback-backend.md) is deferred while
existing receivers are evaluated. Both kinds of receiver still receive MA audio;
neither validates a direct-file backend.

## Goal and scope

A household can use a Mac or Windows computer as a dedicated listening device:
the NAS runs the scheduling service and MA, while a receiver on the computer
renders their network audio through built-in speakers or an attached output.
Family members keep the existing HA controls. A native receiver does not require
an audio tab to remain open. The computer does not need its own Docker stack or
a separate copy of the audio library for this topology.

macOS and Windows are the primary targets. Linux remains a possible later
deployment profile. The first validation targets should be Apple-silicon macOS
and Windows 11 x64. Intel Mac and Windows ARM support need separate receiver and
packaging verification; minimum OS versions will be chosen with pinned component
versions rather than assumed here. The completed Mac scope covers only the exact
OS/CPU and component versions in its validation report.

Two deliverables must be kept separate:

1. A native local-audio receiver that appears as a Music Assistant (MA) player.
2. A validated installation of the service stack on Docker Desktop.

The repository's current Compose deployment targets Linux host networking.
Adding a Mac/Windows receiver does not by itself establish that the complete
Compose stack works on either desktop platform. Both need their own acceptance.

## NAS services and a native receiver

Keep the scheduler, learning state and MA integration as they are. Add a native
Sendspin receiver on the listening computer and let MA deliver its audio stream.

```mermaid
flowchart LR
    Family[Family HA controls] --> HA[HA dashboard and MQTT]
    subgraph NAS[NAS or existing server]
        Engine[Listening service]
        MA[Music Assistant]
        Engine -->|MA API| MA
    end
    subgraph Computer[Listening computer: Mac or Windows]
        Receiver[Native Sendspin receiver]
        Speaker[Built-in speakers or attached output]
        Receiver --> Speaker
    end
    HA --> Engine
    MA -->|Sendspin audio| Receiver
```

HA and MQTT can also be on another host. Running the complete service stack on
the listening computer is an optional deployment profile with its own Docker
Desktop acceptance; it is not required for NAS-to-computer playback.

The receiver opens the OS audio device, decodes/renders the stream and reports
supported controls/status to MA. MA owns its player and queue. The listening
service retains schedules, budgets, repetition counts, learning progress and the
one-active-plan rule. No additional playback backend or scheduler was introduced
by the native receiver validation.

## Platform and component choices

| Target | Proposed deployment | Work still required |
| --- | --- | --- |
| macOS | Native receiver connected to existing NAS services | CLI 0.4.0 scoped Apple-silicon checks passed; human sound, background login, sleep and packaging remain open |
| Windows | Native receiver connected to existing NAS services | Select/pin receiver; verify audio session, controls, pairing, firewall and login startup |
| Linux, later | Optional Local Audio container or native receiver | Verify audio-device/socket access, permissions and coexistence with the host audio system |

The upstream [Sendspin CLI](https://github.com/Sendspin/sendspin-cpp-cli) is a
headless receiver candidate. Its current documentation lists Linux,
Apple-silicon macOS and Windows 10 1809 or later; that upstream platform list is
not this project's support guarantee. It can select an output and expose a
stable, persistent player identity.

The official [MA Desktop Companion App](https://www.music-assistant.io/companion-app/)
is another candidate with native audio and output-device selection. Its current
documentation labels it early alpha. It may help an initial proof of concept,
but the dedicated listening device should not depend on a visible window.
Receiver choice remains open until background operation and controls are tested.

The [Local Audio app](https://www.music-assistant.io/player-support/local-audio/)
is a separate Sendspin player, replacing MA's retired Local Audio Out provider.
Its [container project](https://github.com/music-assistant/local-audio-addon)
targets ALSA, PulseAudio and PipeWire and is currently experimental. It is a
possible Linux profile, not a documented cross-platform sound-device passthrough
solution for Docker Desktop. A container running locally must not be assumed to
have access to the Mac/Windows host's speakers.

Before selecting a receiver release, verify its Sendspin protocol/pairing
compatibility with the installed MA release.

## Meaning of local and device identity

Local means the computer running the selected receiver and producing audio.
The engine and MA may remain on the NAS. Opening HA on another phone or computer
does not move audio to that device.

Proposed English device names are `Local speakers · Study PC` and
`Local speakers · Living room Mac`. A browser receiver remains a separate entry,
such as `Web · Study PC`. Installation should establish which receiver belongs
to the listening computer explicitly; do not infer that relationship from an IP
address or whichever MA client connected most recently.

The output dropdown should continue to select real MA `player_id` values:

- Install and connect/pair the receiver before offering it as an online output.
- Use MA's catalog-visible queue-owning player. In the tested version, the CLI
  becomes a Sendspin protocol child behind a universal parent; the parent's real
  MA ID is the saved output. A friendly name or raw protocol ID is insufficient.
- Load the player catalog on page open and through the existing manual Refresh.
- Preserve the receiver's identity and pairing state across restarts/upgrades.
- Retain a saved missing/offline device without selecting another device for it.
- Do not add an always-present synthetic `local` option that has no working player.

If a receiver is reinstalled with a new identity, show the old selection as
unavailable and require an explicit replacement. No new installation-wide
configuration field or HTTP/MQTT endpoint is committed by this proposal; define
those only if the proof of concept shows they are needed.

## Audio output and volume

Prefer an explicitly selected output for a dedicated listening computer. Device
selection belongs in initial receiver setup; daily users should choose the named
computer in Plan settings rather than work with CoreAudio/WASAPI identifiers.

| Output policy | Expected behavior |
| --- | --- |
| Fixed output, recommended initially | Play through the chosen built-in output or DAC; a missing device is a fault requiring attention |
| Follow system default, optional later | Route according to OS defaults; headphones, HDMI or other default changes can move the audio |

Choose the actual supported policy after evaluating the receiver. A desired
fixed-output policy must be tested during unplug/replug; some upstream clients
may silently fall back or discard audio instead of exposing failure to MA.

The playback slider controls that player's live volume through MA. Receiver
software volume, OS master volume/mute and an amplifier's hardware level may be
separate controls. Do not copy volume from a previous output or automatically
raise/unmute OS audio during a device change. Verify which controls the selected
receiver implements and preserve the existing expected-player volume guard.

## Background operation and failure behavior

For the NAS topology, start the native receiver in the computer's validated user
session and connect to the existing MA service. The scoped Mac test used a direct
server endpoint, so it does not establish mDNS discovery. The receiver retained
its identity, pairing and volume across process restarts. MA restart recovery
and login startup remain separate tests. A complete local Docker stack has its
own startup ordering requirements.

Evaluate a per-user LaunchAgent/login item on macOS and a per-user startup task
or supported background mode on Windows. A Windows service runs in a different
session from the interactive user; access to that user's speakers is not assumed.
Do not promise playback before login until both the containers and receiver have
been tested in that mode.

Screen off, screen lock, sleep, logout, reboot and reboot without login are
different cases. Initial support should require an awake computer and the
validated user session. Document any power/login configuration needed for a
dedicated device. Do not silently change system-wide sleep or login settings.

Reuse the current [output-switch behavior](../architecture.md): Save immediately
retargets a paused session without starting sound; a playing transfer first
confirms the old output stopped, then continues on the new output with its
position, learning state and remaining time retained. Other session settings
keep their existing next-session semantics. The existing partial-save/error and
durable recovery rules also apply to a local receiver.

An offline receiver never triggers automatic fallback to another speaker.
Disconnection and unavailable-player errors can use existing engine behavior.
In the scoped native Mac test, offline time did not spend the listening budget.
A paused receiver stayed paused after restarting. Restarting during playback did
not automatically play; the engine took about 8.08 seconds after restart to settle
from Playing to Paused, then explicit Resume continued the same session. This is
an observed delay in the existing idle-state handling, not the browser prototype's
explicit reconnect gate or a guarantee for every native receiver.

A connected receiver and advancing MA queue do not prove audible output.
OS mute, an unavailable DAC or audio silently discarded by a receiver may not be
reported to MA. Do not claim the budget automatically pauses for every physical
audio failure; distinguish reported faults from failures requiring human checks.

## App access to the listening controls

The control application and audio receiver are separate roles. Installing a
control app on a phone does not move the selected server output to that phone.

The [official HA Companion apps](https://contributors.home-assistant.io/companion/)
provide an existing app entry point for the HA dashboard on Android and Apple
devices, including iPhone, iPad and Mac. Their main dashboard is the HA frontend
inside a WebView, with native features around it; see the
[official architecture description](https://contributors.home-assistant.io/architecture/platform/companion-apps/).
Thus the current listening card can be presented in an installed app without
opening a separate browser, but it is not an independently implemented native
English Listening interface. Its exact mobile behavior still needs app testing.

| Control surface | Proposed role |
| --- | --- |
| HA Companion on iOS/iPadOS/Android | Preferred first app experience for family controls; reuse the dashboard |
| HA Companion on macOS | Existing desktop app option for the same HA panel |
| Windows browser | Current control path; Windows is not listed among the official Companion app platforms |
| Future desktop wrapper | Optional Mac/Windows app window around the existing UI; still WebView-based |
| Future fully native English Listening app | Separate product scope, API/auth design and maintenance; deferred |

MA's own desktop app displays MA controls and can supply audio playback. It does
not by itself supply this project's custom schedules, repetition controls and
learning-progress panel. Do not present it as the listening-control app.

For Companion acceptance, check sign-in, card loading, phone-size editing,
device Refresh, Save acknowledgements, seeking, volume, Library navigation and
audio/ZIP upload on actual iOS and Android devices. Phone permissions, app store
availability and remote-access setup are separate from running the server locally.

## Implementation and validation sequence

1. Complete the Apple-silicon Mac receiver trial against existing NAS services.
   Scoped CLI software checks passed; actual sound, background launch and power
   behavior still need validation without moving service containers.
2. Repeat on Windows 11 x64, including lock/unlock and login startup behavior.
3. Select and pin receiver versions; write per-platform installation, upgrade,
   removal and troubleshooting instructions. Keep pairing/private state outside Git.
4. If adding the optional complete desktop deployment, validate its service stack
   on Docker Desktop for each primary platform:
   configured endpoints, published ports, discovery or direct connection,
   container-to-host and host-to-container reachability, persistent audio/data
   mounts, HA/MQTT authentication and restart ordering. Linux host networking
   examples are not sufficient evidence for this step.
5. Add only the necessary packaging/configuration/UI integration, preserving real
   MA player IDs and existing playback contracts. Reuse upstream receivers rather
   than implement another audio engine.
6. Validate family control through HA Companion; consider a separate desktop app
   only if the existing app experience does not meet the agreed need.

## Acceptance gates and deferred decisions

The native Mac report establishes scoped software results for installation-free
execution of the official CLI archive, secure pairing, output catalog, controls,
identity and process-restart behavior. The gates below define full acceptance;
the trial did not complete them all. Docker Desktop is an optional separate
deployment profile, not a prerequisite for NAS-to-computer playback. Existing
NAS/browser evidence does not
establish Windows, Docker Desktop or unattended native playback support.

| Gate | Required observation |
| --- | --- |
| Platform installation | Pinned packages install on the declared OS/CPU; supported startup session documented |
| Actual sound | Built-in speaker and one selected attached output work; human confirms sound |
| Identity/discovery | Same player after receiver/MA/computer restart; initial catalog load and manual Refresh work |
| Plan controls | Listen now, pause/resume, seek and volume target the receiver; paused operations stay silent |
| Output transfer | Both directions between local and another real output preserve progress/budget; failures are reported |
| Volume isolation | New output retains its level; stale old-device volume requests are rejected |
| Audio faults | Mute, missing output, default changes and unplug/replug behavior documented, including silent failures |
| Power/session lifecycle | Screen off, lock, sleep/wake, logout/login and reboot each have a recorded result |
| Docker Desktop (optional separate profile) | Full stack works using documented desktop networking/mounts without relying on native Linux assumptions |
| Companion controls | Real iOS and Android app checks pass; remote control does not change the chosen audio device |
| Upgrade/removal | Identity/pairing survive upgrades; removal stops the receiver and preserves listening data; retaining or deleting receiver identity/pairing is an explicit uninstall choice |

Open decisions include receiver/package choice per CPU, minimum OS versions,
fixed-output support, precise startup mode, the need for a guided installer,
display-name/local-role configuration and whether a Windows desktop control app
is worth maintaining. Recheck upstream status and licenses before bundling a
receiver or publishing an installer. Production installation and deployment remain
open; no native receiver startup item or production service change was installed
by the scoped trial.
