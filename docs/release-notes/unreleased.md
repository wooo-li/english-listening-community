# Unreleased

## Native update notices · 原生更新通知

The next stable Mac, Windows and Linux servers accept signed notices without a weekly expiry. Signature, platform and file checks still apply. A publisher can withdraw an update. A client that has seen the withdrawal rejects the older offer. See [Updates and recovery](../installation-v5.md#updates-and-recovery) for the v5.0.0 limitation. Docker updates are unchanged.

下一版 Mac、Windows 和 Linux 原生正式版的更新通知取消七天期限，仍会验证签名、平台和文件。发布者可以撤回更新，已收到撤回通知的客户端会拒绝旧通知。v5.0.0 原生版的限制见[更新与恢复](../installation-v5.zh-CN.md#更新与恢复)。Docker 版升级方式不变。

## Windows speaker follow-ups after 5.0.0

- [ ] **HDMI display sleep can silence playback.** With a TV as the Windows audio output, the display turned off mid-session. The receiver kept streaming and history counted the full minute. A temporary display request kept all three clips audible. Test a playback-scoped request that releases on pause, stop, disconnect, error and exit, without changing the Windows power plan. Verify TV audio and recorded time after idle timeout.
- [ ] **Speech can clip with Music Assistant loudness normalization.** On the same three clips with the display awake, 32 of 61 one-second peak samples reached full scale. With normalization off for the test queue, 0 of 61 did and all three clips sounded clear. Recheck gain and peak headroom on quiet speech, compare source and rendered samples, and preserve the household's global audio settings.

## Mac installer release TODO

- [ ] Before public distribution, sign the Mac app and DMG with Developer ID, notarize the final DMG with Apple, staple and validate the ticket, then verify that a fresh browser download opens with default Gatekeeper settings. Paid developer enrollment is deferred during family testing.

## Historical development notes

The entries below describe earlier development builds. See the [changelog](../../CHANGELOG.md) for shipped versions.

### Standalone app icons

Controls, the standalone Library and the dedicated receiver now share an
original blue headphone/waveform icon. Previously Controls and the receiver
explicitly disabled their favicon. SVG and 16/32-pixel PNG favicons are provided,
with an opaque 180-pixel Apple touch icon and 192/512-pixel exports. Existing
page titles, language choices and HA page metadata are retained.

The vector source is `listening/static/icons/favicon.svg`, covered by the
project's Apache-2.0 license. Regenerate PNG exports with
`node tools/generate_app_icons.mjs` after installing development dependencies;
the renderer accepts `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` when using an installed
Chrome. Review regenerated images and update their pinned hashes in the public
source checker before committing. Wheel and source distributions include the
artwork. This change adds icon metadata, not an installer or offline app.

### Idle Web receiver liveness

A real locked-Mac test exposed repeated reconnects while playback was paused:
browser timer delays exceeded a five-second audio-telemetry lease. Verified
idle receivers now retain their authenticated WebSocket under native Ping/Pong;
fresh audio evidence is still required before starting or crediting playback.
Active permits, preparation and unverified connections keep strict expiry.
On returning to the page, telemetry refreshes readiness without needlessly
recreating a healthy connection. See the source-specific
[receiver validation record](../../validation/v2-persistent-receiver.md).

### 1.0 deployment simplification

The bundled reverse proxy and hostname routing setup were removed. The 1.0
stack used English Listening, MA, HA and MQTT, accessed through their
configured service URLs. The setup helper now supports only `check` and `ha`.
The frozen `v1.0-baseline` tag still contains the previous optional deployment.
No playback engine, UI or learning-state migration accompanies this removal.

### Legacy 1.0 Home Assistant interface language

The plan controls and Library support English and Simplified Chinese, following
the current HA user's interface language. There is no separate application language
setting or visible language switcher. Other languages fall back to English;
plan, playlist, track and device names keep their original text.

HA view/tab titles are user-defined content and remain exactly as configured,
including the default `Library` title. Internal page headings and controls are
localized independently; native navigation is not rewritten.

Changing language updates labels, status/results, errors, confirmations and
accessible text without restarting playback or discarding drafts, selected files
or pending work. A Library page opened from HA receives its initial language and
trusted opener updates; direct access without a valid HA hint uses English.
Existing English service messages and internal state/action values stay compatible;
unknown third-party technical messages retain their original text.

This is a presentation change, not a plan/database migration. See
[legacy UI language contract](../design/ui-language.md#legacy-home-assistant-dashboard). Acceptance of a legacy dashboard deployment requires checks
of the actual candidate NAS runtime and installed HA resources; the design contract
alone is not evidence that an installation has been upgraded.

### Per-plan output devices

Each listening plan can save a different MA output. **Plan settings → Output
device** shows the saved device in normal use; **Edit plan** replaces that field
with a dropdown and manual **Refresh** in the same position. The catalog loads
when the page/card opens, then on demand. Refresh preserves drafts and does not
start playback or silently replace an offline selection.

Saving an output change now retargets the current session immediately. Playing
stops on the old device and continues on the new one from the same occurrence and
position; Paused stays paused and Resume uses the new device. Learning progress and
remaining listening time are preserved. Ready, ended and skipped plans do not start
audio simply because an output was saved. Ordinary learning/timing edits retain
their next-new-session behavior, and confirmed playlist/progress reset keeps its
existing reset semantics.

A short streaming gap is possible. Destination preflight or an unconfirmed old
stop rejects the output edit without starting the destination. After a confirmed
old stop, a destination-start failure reports an error with the new target already
saved and the session paused or waiting for stop recovery. The service does not
automatically resume the old speaker. Volume addresses the actual device and is
not copied between outputs. Only one listening plan is active at a time; this is
not concurrent multiroom playback.

The deployment JSON's required `player_id` remains the initial/legacy default.
Existing plans and session snapshots without a player ID inherit that existing
output during upgrade; learning progress and listening-time budgets are preserved.
See [configuration](../configuration.md) for migration and
[validation](../../validation/README.md) for the candidate's acceptance gates.
