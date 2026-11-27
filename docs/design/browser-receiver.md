# Dedicated browser receiver

Status: **2.0.0.dev21 preview: persistent in-page receiver,
explicit output confirmation, graceful SDK disconnect, owned-identity recovery
bounded same-document automatic reconnection, idle transport/audio-lease separation
and original app icons.** Dated browser, NAS and actual Arc results are distinguished
in the current record below. Updated 2026-11-13. The initial dev13 Mac software, real
shared-MA integration and isolated NAS/runtime/promotion checks passed; those
results retain their original scope. Physical sound and additional platform gates
remain pending. Only the v2 application is in scope; v1, MA, HA and MQTT services
remain unchanged.
Completed integration and deployment evidence is recorded in
[v2 Web receiver acceptance](../../validation/v2-web-receiver.md) and
[dev14 UI patch validation](../../validation/v2-web-receiver-ui-fixes.md).
The current preview has its own
[persistent receiver validation](../../validation/v2-persistent-receiver.md).
Earlier Chrome/NAS passes did not reproduce Arc Peek's window lifecycle. The earlier
technical prototype and [validation](../../validation/browser-receiver-poc.md)
remain evidence only for their separately recorded scope.
Historical v1/HA design is preserved afterwards.

## v2 standalone proposal — 2026-11-12

This section began as the 2026-11-12 proposal and now describes the dev21 preview
implementation and its remaining product acceptance gates.

### Product and scope

The candidate reuses the dedicated receiver document inside a persistent panel
owned by the v2 Controls page. Its
intended family workflow makes the current device/browser a verified MA output
without visiting MA, copying device IDs or entering MA credentials. Existing
network speakers remain normal plan outputs.

Reuse the current aiohttp application, local household login, SQLite Store,
HTTP plan API, shared plan card and `locale.js`. Add no HA/MQTT dependency, new
database service, frontend framework or container. JavaScript/decoder assets are
built from pinned dependencies and served locally; runtime must not require a CDN
or a Node service. Bundle dependency licenses/notices with the locally built assets.

Mac Chrome software integration has passed with the real shared MA backend.
Windows Chrome/Edge remains an intended desktop target requiring actual platform
and audio acceptance. Physical sound has not been confirmed. Phone/tablet foreground
playback is experimental: the candidate offers PCM for Apple mobile browsers and
shows a foreground-scope notice, but real iPhone/iPad audio, lock-screen and
background behavior have not been accepted. A narrow Chromium viewport or an
iPhone-like user agent in a mock test is not an iOS browser test.

**Local receiver (this device)** always means the device/browser opening the
receiver, not the NAS or a remotely controlled computer. A phone can control a
network speaker or computer, but cannot open a receiver on that other device.

### Architecture and ownership

```mermaid
flowchart LR
    subgraph Browser[Device browser — same application origin]
        Controls[V2 controls and Plan settings]
        Receiver[Persistent receiver iframe /receiver?embedded=1]
        SDK[Pinned Sendspin SDK and browser audio]
        Receiver --> SDK
        Controls -->|Owns document lifetime; Return only hides panel| Receiver
    end
    subgraph App[Existing v2 aiohttp application]
        HTTP[Authenticated HTTP API and local login]
        Registry[Receiver registry, launch flows and connection leases]
        Gateway[Authenticated receiver WebSocket gateway]
        Engine[Listening engine]
        Store[(Existing SQLite Store)]
        Registry --> Store
        Engine --> Store
        HTTP --> Registry
        HTTP --> Engine
        Registry <--> Engine
        Gateway <--> Registry
    end
    Controls <-->|HTTP: plan commands, Save, launch status| HTTP
    Receiver <-->|Same-origin authenticated WebSocket| Gateway
    Gateway <-->|Server-authenticated Sendspin transport| MA[Shared Music Assistant]
    Engine <-->|Existing JSON command API| MA
    SDK -->|Decoded audio| Speaker[Device audio output]
    MA -->|Existing network protocols| Network[Network speakers]
```

Audio travels from MA through Gateway and Receiver/SDK to the device audio output.
The receiver module decodes audio, while the control UI does not. Controls owns
the embedded document's lifetime: closing, reloading or navigating away from
Controls destroys that renderer. Returning from or dismissing the application
panel only hides it; the iframe, AudioContext and socket remain mounted. Plan-tab
navigation does not unload it. This is an application-owned panel, not a browser
popup or disposable preview. The separately accessible `/receiver` page remains
usable with its own independent tab/window lifetime. Engine alone owns
plans, schedules, repetitions, learning progress and
listening budgets. Receiver does not create an independent playlist or scheduler.

MA registration/availability, a current receiver lease, audio readiness and the
session's render permit are separate states. UI readiness and start admission
must use the verified current lease/audio evidence, not MA's available flag alone.

Gateway is a module inside the existing app. The candidate uses MA's
authenticated `/sendspin` endpoint with the configured server-side MA token; the
browser connects only to the v2 origin. It identifies itself as a Web Player for
that endpoint. No MA token or direct unauthenticated MA-port setup is required
in the family browser. Both authenticated registration and the integrated
receiver's real-SDK playback/lifecycle have passed scoped Mac software checks;
the earlier transport-only experiment remains separate evidence.

### Family interaction

| Context | Presentation and behavior |
| --- | --- |
| Edit plan | Output device gains **Local receiver (this device)**; existing MA outputs and manual Refresh remain |
| Explicitly select Local receiver | Synchronously show the persistent in-page receiver panel; **Open local receiver** reopens the same panel |
| Connecting or audio blocked | Show a compact status below Output device; the unresolved local choice cannot be saved |
| Verified ready | Resolve the local choice to the real MA player in this draft; retain an explicit output-confirmation intent |
| Save plan | Persist/confirm the real player ID using existing revision-checked Save and immediate output-switch rules; confirming the already-selected ID needs no unrelated setting change |
| Normal view, saved receiver online | Show saved device and status in Plan settings; no extra launch button |
| Normal view, saved receiver offline and belongs to this browser | Show **Open local receiver** without requiring Edit |
| Normal view, saved receiver offline and belongs to another browser/computer | Show its saved name and a prompt to open the receiver there; never silently create/bind the current device |

Connecting, saving and starting listening remain separate operations. There is
no **Use for this plan** action. An already-playing session moves immediately
when an output edit is successfully saved; a paused session stays paused. Ready,
ended and skipped plans do not start merely because a receiver connected or was
saved. A receiver already ready for a separately eligible schedule can receive
that scheduled start normally.

The default Controls flow mounts one same-origin iframe at
`/receiver?embedded=1` and reuses it across plans. Opening it again does not
navigate or reload that document. **Back to listening controls** sends an exact
origin/source-checked return request to its parent; the panel's own **Back to
controls** action and Escape use the same hide-only behavior. They retain the
audio document, selected plan and unsaved draft. Page teardown/logout, explicit
Disconnect or a transport/audio lifecycle failure can end the receiver; hiding
the panel itself does not. Dev19 may recover unexpected loss after prior manual
audio enable in the same document; explicit Disconnect remains an opt-out. A duplicate
receiver document does not silently take over an existing connection. Existing
one-active-plan behavior is unchanged.

The default flow does not call `window.open()` or depend on a browser honoring
`opener.focus()`. Actual Arc reproduction of dev14 showed that its native Back
link could leave Peek visible; dismissing Peek then destroyed the renderer.
Reopening initialized a new idle document. Keeping the renderer in Controls
removes that browser-owned preview lifetime from the normal workflow. The
standalone `/receiver` route retains its separate Back-link behavior for direct
use; closing that standalone page still disconnects it.

### dev15 persistent receiver corrections — 2026-11-13

- Mount one receiver iframe and hide/show its application panel without removing,
  reparenting or reloading the audio document. Returning must retain its ready
  generation; reopening must not ask for audio permission merely because the
  panel was hidden.
- Preserve first-time Enable audio as a gesture inside the receiver document.
  `allow="autoplay"` on the same-origin iframe is not a replacement for that
  explicit action or authenticated server verification.
- Treat an explicitly verified local-output choice as a pending Save
  confirmation even when its player ID equals the already-saved ID. Both the
  button state and Save handler must accept that intent. The preceding QA
  workflow changed the plan name and therefore missed this no-other-edits case.
- Retain registry freshness, authenticated launch associations, revision checks,
  cancellation fencing and the separation between connecting, saving and
  playing. No automatic Save or playback is added.
- Keep Controls open. Full page reload, closing it, navigation away, logout or
  browser/OS lifecycle interruption can end the renderer. Hiding a panel is not
  background-service or mobile lock-screen support.

The new [validation record](../../validation/v2-persistent-receiver.md) tracks
Chrome, Arc/Chromium and Firefox checks separately. Historical dev13/dev14
results must not be relabeled as dev15 passes.

### dev17 graceful disconnect correction — 2026-11-13

Let the Sendspin SDK send its encrypted `client/goodbye` before closing the
WebSocket. Do not send a separate application `disconnect` frame first: that
closes the relay before goodbye can reach MA. Installed aiosendspin 10.2.1 keeps
an unexpectedly disconnected client for 180 seconds, but removes an explicitly
departing client immediately. This ordering preserves immediate reconnect
without weakening duplicate-player admission or identity checks. Audio rendering
still stops immediately when Disconnect is clicked.

The current validation record includes 804 Chromium/Firefox UI tests, 442 NAS
backend tests, a negative-control regression for dropped goodbye, and actual
Arc clean activation, Return/Save availability, persistent reopening and two
immediate reconnect cycles. The actual household Arc draft was cancelled;
Save requests were exercised in isolated Chrome/Firefox acceptance instead.

### dev18 recovery after lease expiry — 2026-11-13

Unexpected loss differs from an explicit SDK goodbye. A browser that sleeps or
loses its network cannot reliably deliver goodbye before the gateway lease
expires. MA may retain that disconnected identity as available for 180 seconds.
The former unconditional available-player guard rejected its legitimate return.

Persist `last_verified_marker` only after exact MA identity, provider, player
type, fresh marker and queue verification. A retained available MA row may enter
the normal Sendspin handshake only when it matches that proof and the exact
saved browser/receiver/player mapping, remains enabled, and has no live competing
registry connection. Ticket issuance must not overwrite verified proof. Existing
pre-upgrade records receive no inferred proof; one normal new verification is
required. Other available players and unproved records retain the rejection.

MA's Noise key-authenticated same-client reconnection replaces its retained
transport and cancels cleanup. The old row never establishes new readiness:
fresh marker, exact queue and running audio evidence remain required. Old render
permits and eligibility are revoked; no automatic playback or resumed listening
budget follows from reconnection. `receiver.reconnect_admitted` records entry
to this recovery path, separately from `receiver.verified`.

Known occupied-connection errors receive specific English/Chinese recovery
copy. Unknown errors remain generic; raw upstream reasons are never displayed.

### dev19 automatic recovery after prior audio enable — 2026-11-13

Keep the user's receiver-online intent in document memory only. Arm it only
after an explicit Enable audio gesture has actually unlocked audio. Unexpected
socket, lease, network or audio-context loss immediately revokes rendering, then
may create a new SDK/audio context, one-use ticket and connection generation.
The dev18 owned-identity handshake remains the only MA recovery path; the backend
and rendering-permit rules do not change. No Save, Play or Resume request is made.

One serialized retry timer uses 1, 2, 4, 8 and 15 second delays. Online, focus,
visibility return, document resume and BFCache pageshow feed the same scheduler.
Focus storms do not replenish an exhausted retry budget. A real connectivity or
visibility restoration can allow a new cycle. Frozen/offline documents wait;
an otherwise runnable background document may recover without opening its panel.
Epoch checks fence old constructors, callbacks, tickets and transport responses.
Unlock waits are bounded at two seconds and ticket requests at ten seconds.

Explicit Disconnect clears intent and cancels queued and in-flight recovery;
the control remains available while retrying. Full page teardown clears intent,
while BFCache/freeze preserves it for the returning document. Storage, duplicate,
authentication and protocol failures stop automatic retries. An unavailable or
blocked audio context requires Enable audio rather than an endless Connecting
state. New documents never infer audio permission from stored identity.

The pinned SDK has no supported external AudioContext injection, so the minimal
implementation recreates it and attempts resume after prior user activation.
Autoplay permission remains browser-controlled; see the official
[Chrome autoplay policy](https://developer.chrome.com/blog/autoplay) and
[AudioContext resume reference](https://developer.mozilla.org/en-US/docs/Web/API/AudioContext/resume).
This does not establish background execution while a browser is frozen, nor
Safari/mobile lock-screen support. Source-specific software and native acceptance
remain recorded separately in the current validation record.

### dev20 verified idle liveness correction — 2026-11-13

A real locked-Mac run found 85 successful but unnecessary reconnects because a
five-second audio-telemetry lease was also closing idle transport. Delayed browser
timers are not proof that the authenticated WebSocket has died. Verified idle
connections without a render permit now remain open under native Ping/Pong;
readiness and rendered-time accounting retain their five-second freshness gate.
Stale idle evidence cannot prepare a stream or earn listening credit. Unverified
connections and prepared/active permits retain strict expiry.

The frontend similarly distinguishes an idle delayed callback from active audio
lease loss. Returning to an already-connected document sends fresh telemetry,
then notifies Controls once after acknowledgement. It does not create a new
ticket or generation solely because an idle timer ran late. Tests use a single
20-second clock jump to reproduce the timer gap, rather than executing each
interval on schedule. Long-lock and actual OS sleep acceptance remain separate
from the passing software regressions in the validation record.

### dev14 receiver UI corrections — 2026-11-13

Historical changes below passed their recorded Chrome/NAS scope, but the native
popup workflow was insufficient for Arc Peek and is superseded above.

- The pending local choice explains **Enable audio → keep the receiver page
  open → return to save**. Merely opening the page is not audio authorization;
  Save remains unavailable until the receiver is verified ready.
- A fresh authenticated receiver-ready result enables Save even if the plan's
  separately polled playback snapshot still reports that output offline. An
  earlier in-flight current-device response cannot overwrite a newer verified
  launch result. Server-side Save validation remains authoritative.
- A launch association expires after approximately 120 seconds. If the user
  enables audio afterwards, a fresh ready status from focus/lifecycle refresh
  starts a new verification for the still-current plan/edit/selection context.
  It does not reopen the audio page, discard other draft fields, save the plan
  or start playback. Cancel, plan changes and output changes still fence late
  results. A disconnected receiver still requires explicit audio enable/reconnect.
- The native Back link addresses ignored opener-focus requests while retaining
  the receiver connection and control-page draft. This does not turn a browser
  receiver into a background service or add mobile/background acceptance.

### Dedicated receiver page

The page contains the device name, connection/audio status, current track when
available, this receiver's actual software volume and **Back to listening
controls**. Actions vary by state:

| State | Main action |
| --- | --- |
| Signed out | Sign in through the existing v2 account flow, then return here |
| Audio not authorized | **Enable audio** |
| Connecting / verifying | Progress and **Disconnect**; no automatic plan write |
| Ready | **Disconnect**; start through the plan controls |
| Receiving | Live volume and **Disconnect** |
| Lost connection or suspended audio | **Reconnect** / **Enable audio**, as appropriate |
| Reconnected interrupted session | **Back to listening controls**; explicit Resume is required |
| Previous stream not confirmed stopped | Recovery status; rendering and new starts remain blocked |

**Ready** means the connection and browser audio are ready. An interrupted plan
can still require its old queue's stop reconciliation; Engine grants no new
render permit before that check completes. The status is not proof of physical
sound or permission to resume an interrupted session automatically.

Opening another page cannot guarantee its audio authorization. Construct/unlock
audio directly from the receiver page's own user gesture before unrelated awaits.
Normal use shares the existing same-origin login cookie, so a second sign-in is
usually unnecessary. An expired login uses an allowlisted receiver return route;
the launch locator is never a credential or an arbitrary redirect destination.

Reuse `locale.js`: follow the browser by default, honor the existing manual
English/Simplified Chinese choice and synchronize same-origin pages. Do not add
a separate receiver language preference. User-supplied names remain unchanged.

Do not copy another output's volume, force OS volume/unmute or turn the PoC's
15% test level into a plan setting. Show the actual receiver level; restore only
its own previously chosen level if the receiver supports persistence. The first
version follows the browser/OS audio output rather than exposing a hardware
speaker selector. Layout/status areas keep a stable height and work on narrow
screens and with keyboard controls.

### Identity, launch results and draft safety

| Identity | Purpose |
| --- | --- |
| Browser-profile reference | App-origin-local hint linking this control browser to its receiver; not authentication |
| SDK identity and pairing material | Persistent protocol identity in private browser storage |
| Verified MA player/queue ID | Actual output stored in the plan's existing `player_id` |
| Connection generation and lease | Current verified connection; temporary and invalidated on loss/restart |
| Launch flow | Short-lived, session-bound association with a plan/edit/output selection |

Names, IPs and connection order cannot prove identity. Verify the authenticated
SDK handshake identity, a fresh connection marker and the current MA registration
or its supported parent/queue relation. Do not assume every future MA version
uses SDK ID = queue-owning player ID. Persist the verified mapping privately;
clear storage or a new browser/profile is a new receiver and requires explicit
selection/Save instead of replacing an old offline target by name.

Local receiver is temporary UI intent, never a synthetic saved `player_id`.
Preserve the prior actual output while verification is pending. When ready, apply
the real result only if the plan, edit-session nonce, launch and output-selection
generation still match. Editing an unrelated field such as the plan name must
remain valid and retain that edit. Cancel, Save, plan navigation or choosing a
different output invalidates late automatic binding. A late receiver can remain
available, but must be selected explicitly in the newer context.

Show/reuse the receiver panel synchronously from the explicit selection/click,
before network awaits. Creating a server launch must not navigate/reload its
already-ready iframe. The default flow has no popup-blocking dependency.
Authenticated server launch status remains authoritative. Check embedded
`postMessage` by exact origin and the current iframe's `contentWindow`; a Return
message may hide the panel but cannot bind an output or authorize playback.
The fetched launch result must match its flow and edit context.
BroadcastChannel has no trusted expected-window sender;
use it only as a notification hint, then fetch authenticated server status.
Neither message mechanism can authorize binding, Save or playback.

Keep existing catalog behavior: initial load and manual Refresh. A verified
receiver event may update that specific device immediately. Only a live launch
gets bounded short-lived status checks; there is no new periodic catalog refresh.

### Authentication and candidate API boundaries

Reuse the current household trust model, not a new per-user account system.
The receiver HTML shell carries no secret. Setup requires authenticated HTTP,
existing Origin/CSRF checks and bounded inputs. WebSocket admission separately
requires exact Origin, a valid cookie session and a short-lived single-use ticket
issued by authenticated POST. Send the ticket in the admission exchange, never
in a URL or window message. Revalidate session absolute/idle expiry and revocation
while connected. Signing out closes connections associated with that session,
not unrelated family devices signed in separately.

The staged routes are:

| Interface | Responsibility |
| --- | --- |
| `GET /receiver` | Dedicated shell, existing login and shared locale; `embedded=1` selects the parent-panel view, not authentication or an output identity |
| `GET /api/receivers/current?browser_ref=…` | Read registered receivers and this browser's relationship; no discovery or playback mutation |
| `POST /api/receivers/launch` | Create a bounded plan/edit association; no Save/start |
| `GET /api/receivers/launch/{flow}` | Authenticated status/result for that flow only |
| `POST /api/receivers/ticket` | Issue an expiring, session-bound, single-use admission ticket |
| `GET /api/receivers/transport` | Authenticated WebSocket admission, protocol relay and scoped control frames |
| Reserved WebSocket `$receiver` control frames | Admission, lease telemetry, prepare/ack, owned-stream checks, revoke and explicit disconnect |
| Existing plan Save/command endpoints | Persistent binding and all play/pause/resume/seek/volume actions |

Receiver readiness/lease/render-permit updates use the established connection,
not the prototype's 500 ms HTTP render-gate polling loop. Control frames
must have a strict separate namespace/framing from SDK protocol traffic. Apply
bounded message/buffer sizes, relay backpressure, connection/ticket/flow limits,
expiry and cleanup. Upstream endpoints come only from trusted server config.
Never expose or log MA tokens, tickets, cookies, pairing secrets or audio payloads.

### Engine integration and first-audio correctness

Engine implements the public `managed_outputs.py` lifecycle contract rather than
the PoC's private-field adapter. It covers every start path: manual Play/Resume,
schedules, queue continuation and output transfer.
An unready managed receiver rejects/defer-reports the start through the existing
session rules rather than starting a queue clock that cannot deliver audio.

For a new authorized start, resolve the current ready generation, prepare the
owned session/queue, discard stale audio and establish its local render permit
**before MA is allowed to send the new stream**. The permit binds the exact
session/generation/stream attempt and fails closed on timeout. Each new stream
also waits for Engine's fresh MA-owned-queue check before rendering. The tested
adapter preserves held opening samples under a 750 ms injected admission delay;
it does not infer identity from encrypted payloads or wait for a later UI poll.

The candidate closes rendering on detected transport/audio loss, revokes the
lease and freezes accounting from its last trusted checkpoint before network
awaits. The browser normally reports telemetry every second. Both its watchdog
and the server use a five-second freshness threshold; the server monitor checks
approximately every half-second. These are configured detection thresholds, not
a guaranteed physical stop deadline. Timer throttling, an event-loop stall,
network delivery and OS audio buffers can change observed timing. Mock timers
verify the intended expiry branch; actual browser/network/freeze behavior is a
separate acceptance gate. Unreported network/crash/freeze intervals are bounded by the defined
lease/telemetry freshness limits; detection is not instantaneous.
Only conditionally pause the still-owned plan/session/queue. Stale callbacks must
not stop a newer receiver generation, another session or another speaker.
Reconnection may register a fresh audio-ready generation, but Engine reconciles
the old owned queue before granting it a new permit. Obsolete buffers remain
closed, and MA's Playing state never reopens an interrupted stream by itself.
Explicit Resume or a separately eligible new session provides new authorization.

Persist managed-output associations and loss/recovery intent in the existing
Store. On service restart, classify these outputs before generic queue recovery
can advance a cursor from stale MA time. Ephemeral leases do not survive restart.
If the old stop is unconfirmed, expose recovery status and hold rendering closed.
Receiver exit/crash must be detected through transport presence and an expiring
lease; correctness cannot rely on an async unload request completing.

Budget credit requires owned-queue evidence plus receiver readiness/progress
evidence; MA's advancing clock alone is insufficient. Accounting uses fresh
source-interval/audio-clock evidence, capped by elapsed time, rather than decoded
or submitted chunk counts. The implementation preserves manual/shared budgets,
pause behavior and local-midnight expiry. Scheduled sources are not proof that
hardware was audible, and no sample-exact listening claim follows.

This is a receiver managed by this v2 instance. Visibility in shared MA does not
grant another controller permission to render arbitrary streams through it. Keep
its permit tied to the v2-owned session; do not change ordinary network-speaker
behavior or invent cross-instance arbitration for all shared outputs.

### Pinned audio adapter and measured behavior

The candidate bundles Sendspin JS 6.0.0 locally. Its wrapper uses the exported
Core/Scheduler boundary and two pinned internal state/time-filter accessors;
SDK upgrades require revalidation. Browser decoding offers FLAC/PCM where
supported and PCM for Safari/Apple mobile; it does not advertise Opus or download
an Opus decoder. SDK/decoder assets and dependency notices are served locally,
with no runtime CDN or Node service.

SDK metadata comes from the `onStateChange` snapshot. The public `playerState`
property is a string, not that snapshot. Audio permission is unlocked within the
receiver's own click before fetching its ticket. Admission is followed by the
SDK's `client/init` before application telemetry shares the transport.

Each start uses a prepare acknowledgement before MA receives its start command.
Decoded first chunks wait for owned-stream approval and time synchronization.
Undecided PCM is bounded by 60 audio seconds, 32 MiB and 1,024 chunks; these limits
are separate from the five-second connection/audio freshness threshold. One
constant offset per SDK stream supplies a 250 ms scheduling margin after
authorization, preserving a held opening instead of dropping it as late.
The pinned `quality-local` policy and threshold overrides favor unmodified-rate
playback; the tested sources ran at rate 1. SDK clock-source and lifecycle
cutovers are not all disabled and remain covered by the scoped sample tests. Retiming means this output does not promise
multiroom synchronization with another speaker.

The renderer state proxy fences decoded audio separately from SDK decoder
generation changes. SDK `stream/end` or reset must not invalidate already-decoded
authorized tail samples. The full real-MA cycle observed 12 occurrences in order;
the final renderer-generation/tail refinement passed a separate three-clip and
lifecycle regression. All observed native sources in the scoped check ran at
rate 1, with final scheduled samples drained before completion.

Rounded library durations may exceed actual decoded media slightly. Only MA's
owned, ended final queue item may finish with a fresh exact-permit drained
report and a positive render total. Its missing metadata tail must be no more
than the smaller of 250 ms and 1% of remaining queued media duration. The rule
advances learning only; actual time credit is not rounded up. Intermediate item
boundaries remain strict. For example, a fully drained 59.9719/60-second group
may advance, while 57/60 seconds or 0.01/0.2 seconds cannot.

Browser accounting observes scheduled source intervals against the audio clock,
subtracts reported base/output latency and counts overlaps once. It does not prove
that speakers were audible or establish sample-exact listening duration.

### Module changes and implementation gates

| Candidate module | Responsibility |
| --- | --- |
| `app.py` and local authentication helpers | Wire receiver routes, allowlisted login return and lifetime cleanup |
| `receivers.py` | Registry, flows/tickets, verification, leases, relay and auth revalidation |
| `ma.py` | Supported authenticated transport/pairing and exact current output relation |
| `engine.py` / `managed_outputs.py` | Public managed-output admission/start/loss/recovery/accounting contract |
| `standalone.js`, `plan-card.js`, `receiver-controls.js`, `receiver-identity.js` | Conditional launch UI, draft fencing and existing Save/command integration |
| New receiver page/JS + pinned built SDK assets | Audio gesture, state machine, local rendering gate and lifecycle reporting |
| `locale.js` / translation catalogs | Existing language preference and translated receiver messages |
| Existing Store/event logs/diagnostics | Private durable mappings and bounded sanitized lifecycle evidence |

The deployed dev13 development preview passed 439 backend tests locally and in
the actual NAS image, 351 UI cases and the scoped Mac real-SDK/shared-MA runs in
[Web receiver acceptance](../../validation/v2-web-receiver.md). They establish
software registration, owned-stream admission, opening/tail preservation,
`AA BB CC` twice and tested disconnect/reconnect/Resume behavior. NAS checks also
passed real three-clip playback, seek/live volume, the actual control-page bind
flow and two immediate silent reopens. These results do not establish physical
sound, Windows/iOS or new B&W hardware acceptance.

The recorded dev13/dev14 NAS v2 upgrades passed health and reviewed code/image
checks. The household
account, private configuration, all three saved plans/revisions and private log
ownership/modes were preserved, including seven-file/10 MiB retention. A backup
was created and rollback was prepared; an executed rollback rehearsal is not
claimed. Those historical checks preserved v1/MA/HA/MQTT. The dev15–dev17 preview's
promotion and actual Arc completion are tracked separately in its validation record. Additional
platform and human sound checks remain separate product acceptance gates.

Acceptance must include identical friendly names on distinct browsers, same
identity after reopening, duplicate/stale generations, expired/replayed tickets,
logout/restart, hidden-panel connection survival, same-ID Save confirmation,
direct-page fallback, language changes with a pending
launch, late results after Cancel/Save/selection changes, first syllables,
`AA BB CC` twice, both directions of playing/paused output transfer, AudioContext
suspension and offline budget/progress preservation. Keep v1/shared services and
household data unchanged during isolated tests; record actual Windows/macOS and
physical sound results separately.

[WEB-001](../../validation/browser-receiver-poc.md#web-001--built-in-ma-web-player-after-background-inactivity)
remains deferred as a Chrome/root-cause investigation. The receiver design still
handles basic page freeze/resume, suspension and loss conservatively; it does not
promise to prevent browser freezing. Long-idle/background unattended scheduling
requires that issue's acceptance gates before being advertised as reliable.

The Weekly schedule banner continues to follow the actual saved/draft plan
`enabled` value. Receiver offline status never silently disables a plan, and a
sample's fixed **Listening disabled** text is not a runtime policy or a
version-wide scheduling lock.

## Historical v1/HA design context

The sections below preserve the earlier HA-based proposal and mockups. Their
HA OAuth, MQTT launch flow and HA language handoff are historical choices; the
v2 proposal above replaces them with standalone login, HTTP and shared locale.

The topology was reconsidered later that day: existing
[native receivers](local-speaker-macos-windows.md) are being evaluated for fixed
computers, with scoped Mac software results recorded separately. The
[direct-file backend](local-playback-backend.md) is deferred. The UI below remains
a design for possible browser integration, not a shipped feature.

## Deferred development issue

[WEB-001: built-in MA Web player after background inactivity](../../validation/browser-receiver-poc.md#web-001--built-in-ma-web-player-after-background-inactivity)
is recorded and deferred at the user's request. The current Web device is only a
development output. Chrome freezing was observed, while the initial disconnect
cause and concurrent upstream HTTP 500 remain unresolved. Resume investigation
when actual Web playback is needed; the record lists evidence and acceptance
criteria. No browser workaround or receiver fix is accepted by this decision.

## Explored goal and final UI decisions

A family without a streaming speaker can open a small receiver page on a Mac or
Windows computer and use that computer's speakers for listening. The receiver
page identifies its own real Music Assistant (MA) player, so the family does not
need to find a similarly named Web player in MA.

The final explored entry point is **Open local receiver**, beside **Output
device** in Plan settings. In Edit plan, it appears only when the dropdown selects
**Local receiver (this computer)**. In the normal information view, it appears
only when the saved output is that local receiver and it is offline.

User selection of Local receiver attempts to open the receiver tab if it is not
already open. An existing tab is reused; the visible button provides a manual
fallback when automatic opening is blocked. Entering Edit, refreshing a catalog,
restoring a draft or observing a closed receiver never automatically opens it.
Here, local means the computer/browser receiving the audio, not the NAS or
another computer controlled remotely.

Connecting, choosing a plan output and starting listening are separate actions:

- Connecting makes a verified receiver available; it does not save a plan or
  issue a play command.
- Choosing it changes the local plan draft. **Save** makes it the plan's saved
  output and applies the existing immediate output-switch behavior.
- **Listen now**, **Resume** or an eligible scheduled start begins listening.

An existing eligible schedule may start independently once its saved receiver
becomes ready. Connecting does not create that authorization or enable a disabled
schedule. Reopening an interrupted session still requires explicit Resume.
An offline schedule attempt is not automatically retried by the current engine;
this proposal does not add a receiver-online retry policy.

The receiver uses the existing central listening service and MA. It does not
install a service stack on every computer. A
[native Sendspin receiver](local-speaker-macos-windows.md) uses the same central
services while replacing the browser audio endpoint with an installed process.
The deferred direct-file backend is a separate architecture.

## Family experience

### First connection

1. Open Edit plan on the computer that should play the audio. Choose
   **Local receiver (this computer)** in Output device. That explicit selection
   attempts to open the receiver tab; **Open local receiver** is the manual fallback.
2. A dedicated receiver page opens in a separate top-level tab/window. Sign in
   through HA if needed. Click **Enable audio / 启用声音** on that page if the
   browser requires it.
3. The receiver connects. The service confirms its identity, actual MA player ID,
   availability and current connection. Both pages show the verified device name.
4. The Local receiver draft choice resolves to that verified MA player ID; other
   edits stay intact. A new unresolved local output cannot be saved. Review and
   click **Save** to persist the real device and apply the output change.
5. Later, the overview's offline-only **Open local receiver** action reconnects
   the already-saved receiver without entering Edit or saving the plan again.
   It does not resume an interrupted session. A saved/session target mismatch
   still uses the existing Edit/Save switch path rather than claiming the
   session has already moved.
6. Use the normal listening controls. Leave the receiver page open and the
   computer awake while listening or waiting for a scheduled session.

On later visits, opening and enabling the same receiver should restore its
identity. It can become ready for a future schedule without another plan edit.
Reconnecting a session interrupted by receiver loss does not itself resume it.

The control page may be closed after connection; the receiver page remains
independent. Closing the receiver removes that computer's receiving capability.
A phone can control a receiver already opened on a computer, but clicking
Open local receiver on the phone does not launch a receiver on that computer.
The reopened receiver ID must match the saved target before it is called
reconnected. Opening from a different computer/browser must show the mismatch
and retain the saved output; changing to that new receiver requires explicit
Edit/Save rather than automatic rebinding.

### Placement and content

Keep Output device in the same Plan settings location in normal and edit views.
Show its saved computer/device name and availability in the overview. In Edit,
retain the dropdown and manual Refresh; Open local receiver is conditional on
the Local receiver choice. The only normal-view exception is a saved local
receiver that is offline. Avoid a second selector in Playback and progress.

The earlier Use for this plan shortcut was removed from the final UI because it
duplicated Edit plan. Connecting never saves a plan, starts listening or changes
a newer draft after the user selected another output or cancelled editing.

### Archived UI examples

These English mockups illustrate the final explored interaction; they are not
screenshots of a deployed HA feature.

![Editing a plan with Local receiver selected](assets/browser-receiver-edit.png)

![Overview with the saved local receiver offline](assets/browser-receiver-offline.png)

The receiver page contains only:

- A clear heading, **Listening receiver / 熏听接收端**, and its device name.
- Connection/audio readiness and a short explanation of the next action.
- Current track and receiving state when applicable.
- This receiver's live volume, with mute status when supported.
- **Enable audio**, **Reconnect** or **Disconnect**, according to state.
- A compact reminder to keep the page open and computer awake, plus a link back
  to the listening controls.

Schedule editing, playlist management, repeat counters and ordinary play/pause
controls remain in the HA plan panel. Receiver controls must not bypass the
engine by sending independent play/next/repeat commands to MA.

| Receiver state | Suggested English text | Available action |
| --- | --- | --- |
| Not authenticated | Sign in to connect this device | Sign in |
| Audio blocked | Enable audio on this device | Enable audio |
| Connecting | Connecting… | Disconnect |
| Online and audio unlocked | Ready to receive | Disconnect |
| Owned stream rendering | Receiving audio | Volume, Disconnect |
| Connection lost; pause unconfirmed | Connection lost · checking session… | Reconnect/reconcile; no start |
| Connection lost; pause confirmed | Connection lost · listening paused | Reconnect |
| Reopening an interrupted session | Connected · resume from the plan | Open listening controls |
| Stop/recovery not confirmed | Checking previous session… | Retry/check status; no start |
| Failed connection or pairing | Could not connect this device | Retry; concise diagnostic |

Use a stable-height status area so messages do not move the rest of the page.
“Ready” means the software is connected and able to receive; it does not prove
that OS mute, the speaker or the room's physical audio is working.

The UI follows HA's language using the existing allowlisted language handoff
pattern. English and Simplified Chinese are supported; no new language setting
is added. User-defined device, plan and track names remain unchanged, as do HA
navigation titles. A directly opened receiver without a valid hint uses English.

## Architecture

```mermaid
flowchart LR
    HA[HA plan panel] -->|authenticated MQTT actions| Service[Listening service]
    Service -->|state and launch results| HA
    Receiver[Dedicated receiver page] -->|HA sign-in and authenticated connection| Gateway[Receiver gateway in listening service]
    Gateway -->|configured Sendspin transport| MA[Music Assistant]
    Service -->|queue and player API| MA
    MA -->|audio| Gateway
    Gateway -->|audio| Receiver
    Receiver --> Speakers[This computer's audio output]
```

The proposed receiver route is `/receiver` on the listening service's existing
public origin. The exact route/API names are illustrative until the proof of
concept. Use a top-level page rather than an HA card iframe, so changing the HA
view does not destroy the audio receiver.

Reuse the official [Sendspin JavaScript SDK](https://github.com/Sendspin/sendspin-js)
for browser audio. The SDK exposes audio unlock and connection operations. Its
documented unlock step belongs directly in a click/tap handler, before unrelated
awaited work. Browser audio permission remains a real step: the
[Chrome autoplay policy](https://developer.chrome.com/blog/autoplay/) can suspend
Web Audio until user interaction. Do not promise that a click in the parent HA
window always authorizes sound in a newly opened receiver.

MA continues to own the stream, player and queue. The listening engine remains
the only owner of schedules, actual listening-time budgets, learning progress,
track repetitions, rounds and the one-active-plan rule. The gateway forwards
the compatible transport; it does not add direct-file playback or a second
scheduler/audio queue.

A same-origin receiver gateway is preferred over exposing an MA administrator
token or making the browser discover arbitrary MA endpoints. HTTPS uses WSS to
the gateway; its upstream endpoint comes only from server configuration. Buffer
limits, backpressure, heartbeat cleanup and connection limits are part of the
gateway design. It must not record or persist audio streams.

This transport choice needs an early compatibility experiment. An encrypted
Sendspin connection cannot be assumed to let the gateway inspect/rewrite client
identity or selectively filter audio frames. Identity verification and a local
rendering gate must use supported protocol/SDK behavior, not an opaque proxy's
guessed interpretation of packets.

## Identity, discovery and binding

Keep four different identities/lifetimes:

| Item | Purpose and lifetime |
| --- | --- |
| Receiver identity | Stable browser-profile/origin identity, using the SDK's supported persistent identity/pairing mechanism |
| MA player ID | Real catalog identifier verified against that receiver; stored in the existing plan `player_id` |
| Connection generation/lease | One currently authorized receiver connection; expires on disconnect/loss and fences stale tabs |
| Launch flow | One short-lived, one-use association between a plan-panel request and a receiver connection |

A friendly name is presentation only. Do not match by IP, browser type, device
name or most recently connected player. Do not assume an SDK client ID equals an
MA player ID. The service must obtain a verifiable registration/identity relation
from the supported MA/Sendspin integration and confirm the catalog entry is
online, enabled and attached to the current receiver generation.

The current MA adapter's public catalog fields are insufficient to prove this
relation. The isolated MA 2.10.9 experiment verified authenticated Sendspin ID
equality and a current connection marker in MA's device metadata, together with
standalone Web Player classification. Integrating that verification into the
production adapter is still required. If later installed
versions expose no reliable mapping, the automatic-binding feature is blocked
until an explicit verified pairing method is designed; selecting the newest Web
player is not an acceptable fallback.

The same physical computer may have different receivers in different browsers
or profiles. Clearing storage, using private browsing, changing origin or
reinstalling can create a new identity. Preserve the old saved output as
unavailable and require an explicit replacement. Do not silently rebind it by name.
Receiver/pairing state stays outside Git and public diagnostics.

### Launch sequence and concurrent editing

Open the receiver window synchronously from the user's click, before waiting
for a network response, to reduce popup blocking. Bootstrap the receiver route
on the listening service origin (which can differ from HA), while creating the
correlated launch through the card's existing
authenticated MQTT transport. A blocked popup yields a visible **Open receiver**
link; it must not leave a permanent “connecting” message.

The receiver signs in on its own origin, unlocks audio and establishes its
identity and connection lease. Only after service verification does the launch
result contain the actual MA player ID and display information. HA receives the
result through authenticated state/acknowledgements, with a targeted catalog
update. `postMessage` may help coordinate the windows, but cannot establish
player identity or authorize a plan write.

Bind each launch result to its original `plan_id`, request/flow ID and draft
generation. A late result must not overwrite a newer output selection, a draft
already saved/cancelled or a different plan opened in the meantime. In those
cases show the receiver as available and let the user choose it explicitly.
Preserve unrelated edits, learning-reset confirmations and pending save state.

If `opener` is unavailable after login or browser policy, authenticated server
launch status remains the source of truth. A bounded status check for this
specific launch is acceptable; it is not recurring device-catalog polling.
Closing the parent must not close an already connected receiver.

Enforce one active receiver for each browser identity using a server lease and
generation fencing. Prefer focusing an existing receiver window. If it cannot
be focused, a duplicate page offers **Receiver already open** rather than
silently creating another player or taking over. An explicit takeover, if
needed, must close/fence the old connection before allowing the new one to render.
An old tab's disconnect callback cannot stop the new generation.

The device catalog keeps its current policy: load on opening the panel and
refresh manually. A verified receiver-ready event can update that one device
immediately. Do not add a ten-second catalog refresh or rebuild the whole panel.

## Plan save and playback behavior

Read-only Output device describes saved configuration. Device readiness and the
active session's actual target are separate state. Even if the saved output
already matches, a recovered/partially transferred session may still need the
existing Edit/Save output-switch path. Do not report a completed switch merely
because the saved player ID matches.

| Plan/session state when Save selects the ready receiver | Result |
| --- | --- |
| Playing | Confirm the old owned output stopped, then continue on the receiver at the same occurrence/position |
| Paused | Retarget the session immediately; keep it paused until explicit Resume |
| Ready or session ended | Save the output; start only through Listen now or an eligible schedule |
| Skipped today | Save the output; remain skipped; Undo skip does not start playback |
| Transfer failed or stop uncertain | Preserve the existing error/recovery semantics and show the real result |

Reuse revision-checked Save, queue ownership, preflight, deduplication and
expected-player guards. Learning position, repetition/round counters and
remaining listening time survive an ordinary output transfer. A destination
failure after saving may leave the new output saved and the session paused;
do not report it as a successful audible transfer or automatically roll back.
See [architecture](../architecture.md#sessions-and-learning).

The new output retains its own volume; do not copy the old speaker's volume,
raise OS volume or unmute the computer automatically. The page's volume slider
controls this receiver through the same guarded MA path. OS volume/mute can be
separate. First version follows the browser/OS audio output rather than adding
an unverified cross-browser hardware-output dropdown.

Saving the output is persistent: future scheduled sessions also use it. A
session-only **Listen here** override would require a separate contract and is
deferred. Connecting a receiver does not enable a disabled schedule or change
the default separation of manual and scheduled budgets.

## Closing, interruption and reconnect

The intended managed-receiver behavior is: closing/disconnecting it interrupts
listening, retains learning progress and unused time, and reopening it does not
resume the interrupted session automatically. This requires new lifecycle work;
the engine's existing unavailable-player wait alone does not establish it.

An explicit **Disconnect** requests a server-side conditional pause and waits
for confirmation where possible before closing transport. Browser X, crashes,
sleep and network failure cannot depend on `beforeunload` completing an async
request. Server transport presence and a bounded receiver lease detect loss.
On lost service authorization/lease, the receiver must suspend local rendering
and discard stale buffered audio rather than keep playing independently.

The pause operation must be scoped to the expected receiver identity,
connection generation, player ID and owned plan/session. Under the engine lock,
re-read the actual target and queue ownership. Ignore stale loss events after a
transfer to another output, a replaced session or a newer receiver connection.
Do not pause unrelated playback or make this a global policy for existing
streaming speakers.

Reconnect is ordered: hold local rendering closed; validate a fresh generation;
conditionally pause/reconcile the interrupted owned session and confirm its MA
state; discard obsolete buffered audio; then expose the paused session for
explicit Resume. If stop cannot be confirmed, display recovery/waiting and
keep rendering blocked. Merely reconnecting must not let MA's old queue produce
a brief burst of audio before the engine notices it.

An already-ready receiver can render a newly authorized scheduled or manual
session. The gate distinguishes a new authorized start from the interrupted
session's stale stream; it must not disable ordinary schedules after setup.
How the SDK exposes that distinction is a proof-of-concept gate.

Only confirmed playback progress consumes the listening budget. Receiver loss,
suspended AudioContext and unavailable playback must not consume time merely
because a queue clock advances. Integrate reliable local render status with
engine observations; OS/hardware audibility still requires human validation.
Abrupt loss can retain only the last trustworthy durable checkpoint, not a
sample-accurate final position. Existing local-midnight expiry remains unchanged.

## Authentication and transport changes

Use the existing household trust model, not a new per-user ownership promise.
Current HTTP auth provides a validated HA browser session or bearer access, but
does not expose a durable HA user ID to the application. A receiver identity
is not authorization, and a launch correlation ID is not a login credential.

Required additions include:

- An allowlisted OAuth return destination for `/receiver`, retaining the launch
  correlation and supported language in server-side OAuth state. The current
  callback returns to the Library root; arbitrary redirect URLs are prohibited.
- Authenticated same-origin receiver setup operations with the existing mutation
  header/origin checks. Receiver WebSocket admission separately checks the exact
  Origin, cookie session and a short-lived single-use connection ticket obtained
  through authenticated POST. A browser WebSocket cannot reuse a custom HTTP
  mutation header, and the existing GET exemption is insufficient.
- Ticket delivery in an initial bounded WS admission exchange, without putting
  credentials in its URL or admitting upstream traffic before validation.
  Revalidate/expire long-lived connections and close them on session revocation.
  This requires a supported SDK transport/admission hook; a stock client that
  immediately sends Sendspin messages cannot be assumed to understand a custom
  gateway preamble. Prove that integration or revise the admission mechanism.
- Window messages checked by exact sender origin, expected window and launch
  correlation. Do not pass HA access/refresh tokens, MA credentials or connection
  tickets through this bridge, MQTT state payloads or query strings.
- Bounded launch expiry, one-use claims, connection-generation checks, and
  server-validated player mappings. Do not accept a browser's arbitrary
  `player_id` assertion as proof of binding.

Store long-lived MA credentials server-side and receiver protocol keys using
the selected SDK's supported persistence. Specify logout/expiry cleanup and
secret-redacted diagnostics before implementing. A missing login, incompatible
protocol or failed verification yields an actionable connection error, not a
synthetic “local speaker” entry.

## Implementation sequence if resumed

1. **Compatibility experiment:** pin the installed MA version and an SDK release;
   prove browser audio, stable identity, verified MA mapping, authenticated
   transport including SDK admission support, and rendering blocked through an
   interrupted-session reconnect.
   Verify secure-context/crypto requirements against the intended HTTP/HTTPS
   deployment. If a prerequisite is missing, revise the design before UI work.
2. **Receiver and handoff:** add authenticated receiver routing, OAuth return,
   lease registry, flow acknowledgements, readiness UI and exact draft binding.
3. **Lifecycle integration:** implement guarded loss pause, ordered reconnect,
   render/accounting observation and generation fencing. Keep existing speaker
   behavior unchanged.
4. **Family UI and validation:** add the Plan settings entry, bilingual text,
   accessible keyboard/status behavior and focused tests; validate actual sound
   on desktop Mac Chrome and Windows Chrome/Edge with versions recorded.
5. **Deployment acceptance:** deploy the finished candidate to the NAS with a
   backup/rollback path, then run the real receiver and multi-track tests. Update
   installation/user/developer/security/license documentation for shipped
   components and record results before calling the feature complete.

| Acceptance area | Required evidence |
| --- | --- |
| Correct identity | Two computers/browsers with identical display names bind to their own real players; restart preserves identity |
| First use | Fresh browser sign-in/audio permission works; blocked popup and missing opener have a usable path |
| Draft safety | Late handshake, plan navigation, output changes, Save conflict and Cancel never overwrite newer edits |
| No implicit action | Connect/Refresh/draft selection issue no play/save/reset/enable command; an independently eligible schedule may start on its now-ready saved receiver |
| Playback | Listen now, pause/resume, seek, volume and `AA BB CC → AA BB CC` update the expected progress |
| Transfer | Playing and paused transfers in both directions preserve position/budget; unavailable/busy/failed destinations report accurately |
| Lifecycle | Disconnect, tab X, refresh, crash, lost network, MA/service restart and sleep/wake do not cause stale audio or false accounting |
| Races | Duplicate tabs, expired leases, stale disconnects and an interrupted session already moved elsewhere remain isolated |
| Budget/date | Pause freezes time; default manual separation and optional sharing remain; midnight expires unused time without resetting learning |
| Security | Wrong Origin, expired/replayed ticket, untrusted player ID and revoked login are rejected; logs/URLs contain no credentials |
| Presentation | Both languages, keyboard use, stable status height and narrow layouts preserve state and usable controls |
| Human audio check | Sound confirmed on both desktop targets, including OS mute and documented background/lock behavior |

First-release support requires an awake desktop computer, an open receiver page
and reachable central services. Phone/background playback, HA Companion external
browser handoff, Safari/Firefox, PWA/native packaging, unattended reboot/login,
full-stack Docker Desktop installation and session-only output overrides each
need separate acceptance; none is implied by a working desktop prototype.

## Upstream references

Sources checked on 2026-11-11; these describe upstream capabilities, not a test
of the installed NAS version:

- [MA Sendspin documentation](https://www.music-assistant.io/player-support/sendspin/):
  MA's browser player uses Sendspin. The current docs distinguish the external
  client endpoint from the main web interface's reserved built-in-player route,
  and describe Sendspin as a technical preview. Select the installed version's
  supported endpoint/pairing path; do not copy an SDK example URL blindly.
- [Sendspin JS SDK](https://github.com/Sendspin/sendspin-js): browser client and
  user-gesture audio-unlock integration. Pin and review the selected release.
- [Chrome autoplay policy](https://developer.chrome.com/blog/autoplay/): why audio
  readiness may require interaction on the receiving page.
