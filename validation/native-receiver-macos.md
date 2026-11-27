# Native Mac receiver: scoped validation

Date: 2026-11-11. Scope: an existing Sendspin CLI receiver on a separate
Apple-silicon Mac, connected to the NAS-hosted MA service. The trial used a
fresh private local Store and the real Engine/MA adapter from source revision
`531ca335f42478095a5f6f18c0efe8f41a6cbdfb`. No custom audio backend was implemented.
The [sanitized manifest](native-receiver-macos.json) records versions, hashes,
checks and limits. This is feasibility evidence, not production installation or
unattended-playback acceptance.

## Environment and isolation

| Component | Observed version |
| --- | --- |
| Receiver / protocol library | Sendspin CLI 0.4.0 / sendspin-cpp v0.9.5 |
| Computer | Apple-silicon arm64, macOS 26.6.2 |
| NAS Music Assistant / protocol library | MA 2.10.9 / aiosendspin 10.2.1 |
| Test Engine runtime | Python 3.13.5 / aiohttp 3.14.5 |
| Observed stream and OS output | FLAC, 44,100 Hz, two channels, 24-bit; CoreAudio output opened at that format |

The official Mac archive was downloaded and checked against its release digest.
It ran from a private temporary directory with a separate state directory,
control socket, port and log. No system installation or login item was created.
The receiver connected to a configured MA endpoint and completed ordinary dynamic
PIN pairing; unpaired access was not enabled. This establishes direct connection,
not automatic mDNS discovery.

A three-track, 10-second fixture playlist was used with two plays per track,
two rounds and an independent two-minute manual session. Scheduling stayed off.
The test exercised controls and restarts; it did not run a complete repetition
cycle. Every Engine/adapter mutation was restricted to the newly verified output.
The production listening database, MQTT and production HA controls were not used.
Existing household outputs were never playback targets. Receiver software volume
started at 15% and was tested at 12%; OS master volume was not changed.

## Results

Ten scoped checks passed:

1. Initial adapter catalog load and manual-refresh-equivalent calls returned an
   online, enabled output with the same identity.
2. Saving the isolated plan did not start playback.
3. Listen now created an advancing MA queue and decreased the remaining session budget.
4. Pause stopped playback and froze the session budget.
5. Paused seeking updated the bookmark, stayed paused and issued no MA mutation.
6. Resume played from the saved position.
7. Playing seek changed the actual queue position.
8. Live volume changed only the test output.
9. Paused process restart retained device identity, pairing, session and progress,
   without automatically playing.
10. An offline receiver froze the listening budget.

The receiver logs showed FLAC codec headers and a CoreAudio stream opening on
the selected output. **Physical sound and subjective quality were not confirmed:**
the operator was using remote desktop. Software progress and decoder/output logs
are not proof of audibility.

## Playing disconnect and reconnect

A separate observation found that reconnecting did not automatically play, while
the existing Engine still temporarily reported Playing. A targeted follow-up
observed the Engine settling to Paused about **8.08 seconds** after restart.
No listening budget was consumed during the offline/stopped interval. Explicit
Resume then played successfully using the same session.

This delay follows the current generic idle-state handling. It needs UX review
before treating receiver exit/reopen as a polished family flow. Do not apply the
browser prototype's stricter explicit-recovery gate to this native receiver by
assumption, or promise the same reconnect behavior for another client/version.

## Identity and integration finding

MA registered the CLI as a Sendspin protocol child and exposed a separate
universal player as its queue-owning output. The existing adapter's normal
catalog returned that parent, so the current Output device choice can save its
real MA ID. Do not match by friendly name, use a raw Sendspin peer ID as the plan
output, or save an ambiguous `local` alias. The trial verified adapter/Engine
behavior, not a live interaction with the deployed HA dropdown or Save button.

## Cleanup and remaining gates

The temporary process was stopped. Its one protocol configuration and two
exclusively linked universal configurations were removed: an initial parent
removal recreated a parent while the protocol remained registered, so cleanup
first disabled only the test protocol and then removed its configuration and
linked parent. The four baseline outputs retained their names, availability,
enabled flags, state, volume and mute. No shared provider or service was restarted.
No purge of the separate protocol trust store is claimed.

Still untested: human sound, MA restart, login/background startup, app-window
close versus quit, screen lock, sleep/wake, reboot, Windows, Intel Mac, automatic
mDNS discovery, MA Desktop Companion, real two-device handoff and a complete
native repetition/EOF cycle. Docker Desktop installation is a separate scope.
The receiver was not left installed or running as a household output.

To reproduce, use a separate state directory and test output, pair through MA,
select the catalog-visible output, create a fresh disabled test plan and perform
the ten checks above. Observe queue state and the listening session together
during a reconnect for longer than the idle timeout. Confirm sound onsite,
stop the test receiver, remove only its verified configurations and compare the
pre-existing outputs with a saved baseline. Keep private credentials, player IDs,
state, audio files and raw logs outside Git.

See the [receiver architecture](../docs/design/local-speaker-macos-windows.md),
[official CLI project](https://github.com/Sendspin/sendspin-cpp-cli/tree/v0.4.0)
and [official installation guide](https://github.com/Sendspin/sendspin-cpp-cli/wiki/Installation).
