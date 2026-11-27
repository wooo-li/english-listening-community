# Dedicated browser receiver: technical validation

Date: 2026-11-11. Scope: the isolated experiment in
[tools/browser-receiver-poc](../tools/browser-receiver-poc/README.md), based on
source revision `531ca335f42478095a5f6f18c0efe8f41a6cbdfb`. This is feasibility
evidence, not acceptance or deployment of the family-facing receiver feature.
Exact prototype file hashes are recorded in the
[sanitized evidence manifest](browser-receiver-poc.json).

Earlier product decision on 2026-11-11: retain this evidence and defer browser
integration in favor of a direct-file playback backend. Later that day the
NAS-server/separate-computer use case was clarified: the browser remains a useful
zero-install alternative, existing native receivers are being evaluated, and the
direct-file backend is deferred. Dedicated browser production UI is still not
integrated. See the [native Mac trial](native-receiver-macos.md) and current
[receiver design](../docs/design/browser-receiver.md). The historical browser
results below are unchanged and do not validate another backend or receiver.

## Environment and isolation

| Component | Observed version |
| --- | --- |
| Music Assistant, read from the actual server | 2.10.9, schema 65 |
| Installed MA protocol library | aiosendspin 10.2.1 |
| Browser SDK | `@sendspin/sendspin-js` 6.0.0; exact npm integrity in its lockfile |
| Browser and host | Chrome 150.0.7871.184 on macOS 26.6.2 |
| Local prototype Python / aiohttp | 3.13.5 / 3.14.5 |
| Actual NAS prototype Python / aiohttp | 3.14.7 / 3.14.3, using the accepted service image |

The NAS prototype used a separate temporary container, LAN port, database and
authenticated browser session. No production listening database or MQTT
connection was mounted. Every mutating MA call was restricted to receiver IDs
verified by this experiment. The production image, HA resources and family plan
configuration were not replaced. The temporary service is not a new supported
installation mode.

## Results

| Gate | Result |
| --- | --- |
| Lifecycle helper with real Engine and deterministic MA/clock fixtures | 12 passed |
| Real Chrome against the local prototype | 13 passed |
| Real Chrome against the isolated NAS prototype over LAN HTTP | 13 passed |
| Additional nonsecure-origin decode/disconnect checks against NAS | 3 passed |
| Human confirmation of physical sound in this experiment | Not confirmed; no onsite listening was available |
| Windows / Safari / mobile receiver | Not tested |

The 13-check runs established:

- A fresh browser profile's AudioContext remained suspended before interaction;
  clicking Enable audio made it run. No media command or plan save accompanied
  connection.
- Two receivers with the same display name obtained distinct, exact MA IDs.
  SDK identity, captured handshake identity and MA ID agreed; MA echoed each
  current connection's metadata marker after the encrypted handshake.
- Duplicate tabs, stale connection generations/markers, unauthenticated API
  access and a wrong-Origin ticket request were rejected without taking over
  the current receiver.
- Explicit binding changed only the temporary plan and kept its schedules off.
  Explicit Play delivered decoded chunks to the SDK scheduler.
- Closing the page paused the owned session. Its stored position and budget
  remained exactly unchanged during a further six-second closed interval.
- Reopening the same profile kept the identity and session, created a new
  connection generation, and submitted zero audio chunks during three seconds
  before explicit Resume. Resume retained that session's identity and budget.
- Suspending the AudioContext invalidated admission and froze the checkpoint and
  budget, rather than consuming time merely from a progressing MA queue clock.

In the NAS run, remaining time was **289.292 seconds** both immediately after
close and after the six-second wait; position was **9.845 seconds** (rounded here;
the manifest retains the original numbers). The later suspension check likewise retained its own checkpoint.
These are software observations at durable checkpoints, not sample-exact loss
measurement or a claim that every submitted audio sample reached the speakers.

After testing, the temporary NAS container and its copied credentials/state were
removed. Nine exact experiment receiver configurations and three automatically
created parents linked exclusively to those IDs were removed from MA. The four
baseline outputs remained registered, with their playback state, volume, mute,
availability, enabled flag and name unchanged. The shared Sendspin provider was
not reloaded; no purge of a separate protocol trust store is claimed.

The ordinary LAN HTTP test observed `isSecureContext=false` and no WebCodecs
AudioDecoder. The SDK used **FLAC, 44,100 Hz, 16-bit, two channels**; nonzero PCM
was decoded and submitted to a running audio context. This proves the tested
HTTP/Chrome fallback, not support for every browser or subjective audio quality.

## Findings that affect implementation

**Standalone player classification matters.** MA 2.10.9 classifies a Sendspin
browser with the supported Web Player product category as a standalone player.
An arbitrary custom product instead became a protocol child, absent from the
default catalog and without its own queue. The prototype uses the truthful
`Web Player` category and retains its own manufacturer and connection metadata.

**Identity is verifiable for the pinned versions.** MA registers the authenticated
Sendspin peer ID as its player ID. A per-connection `softwareVersion` marker,
not a name match, distinguishes fresh registration from an old catalog record.
The gateway reserves a receiver before any asynchronous lookup and cleans up
only its own connection object. Readiness and HTTP controls also require the
page's own connection marker and generation.

**Strict reconnect behavior is additional work.** The existing engine's generic
availability wait can continue a returned queue, and the stock SDK wrapper can
let buffered audio finish after unexpected loss. The experiment therefore uses
the SDK's Core/Scheduler boundary with a closed rendering gate, plus guarded
session pause/recovery before admission. It does not silently change all existing
speakers' recovery policy.

**Connect is not a schedule-retry mechanism.** The current scheduler records a
failed offline attempt; simply bringing that receiver online does not retry that
same attempt. Future eligible starts on an already-ready receiver are compatible
with the proposal. Any additional retry policy needs an explicit design.

## Work required if the browser feature is reconsidered

Integrate the HA Connect action and launch correlation, draft/Save handling,
receiver routing/OAuth return, connection revocation and a public engine lifecycle
contract. Replace or formalize the pinned SDK internal-adapter coupling. Validate
actual first-use login/refresh rather than relying only on a seeded test grant.
An abrupt server crash before a managed loss marker exists still needs its own
receiver-specific recovery test. Broader fault, buffer/backpressure and browser
platform acceptance remain required.

The browser's running context and scheduler submissions do not establish OS
unmute or physical audibility. Human listening is a separate observation. This
record also does not accept Zeppelin output, a native Mac/Windows app, an
unattended receiver, or installation of the full stack on Docker Desktop.

## Upstream implementation references

- [MA 2.10.9 Sendspin provider](https://github.com/music-assistant/server/blob/2.10.9/music_assistant/providers/sendspin/provider.py)
  and [player classification/metadata](https://github.com/music-assistant/server/blob/2.10.9/music_assistant/providers/sendspin/player.py).
- [MA 2.10.9 player catalog and queue controller](https://github.com/music-assistant/server/blob/2.10.9/music_assistant/controllers/players/controller.py).
- [aiosendspin connection implementation at the inspected revision](https://github.com/Sendspin/aiosendspin/blob/692831b07bc453a38d5a39a16ee566141547bfa1/aiosendspin/server/connection.py).
- [Official SDK](https://github.com/Sendspin/sendspin-js) and its pinned npm package
  in the experiment lockfile; registry 6.0.0 was inspected directly rather than
  inferring APIs from an unrelated `main` package version.
- [Chrome audio activation policy](https://developer.chrome.com/blog/autoplay/).

## WEB-001 — Built-in MA Web player after background inactivity

**Status: deferred / development-only.** Recorded 2026-11-12. The current Web
output is used only during development. At the user's request, stop this
investigation and resume it when Web-device playback becomes an actual use case.
No workaround, browser setting change, MA upgrade or receiver fix was applied.
This observation concerns MA's built-in Web player; it is not acceptance or a
confirmed defect of the separate dedicated receiver prototype described above.

### Observed behavior and environment

- MA 2.10.9, frontend 2.17.297.post1, Chrome 150.0.7871.184 on macOS;
  the listening application was 2.0.0.dev12 by the end of the investigation.
- The user left the same MA tab open, with no audio playing, for approximately
  one hour. After the Web output went offline, returning to that tab without
  manually refreshing briefly showed a loading/login-like screen, then the home
  page; the output became available again.
- A subsequent user-provided `chrome://discards` screenshot showed MA as
  `hidden`, `loaded`, **`frozen`**, with **Discard Count = 0** and last active about
  41 minutes earlier. This proves freezing at the time of that snapshot, not a
  discard/reload or the initiating cause of the earlier disconnect.
- Server events showed an unavailable Web player and a `player_queues/play_index`
  `KeyError` / HTTP 500 at nearly the same time. Later, control authentication
  succeeded and the same Web-player identity registered again about 2.6 seconds
  afterwards. The direction of causality between the disconnect and HTTP 500 is
  not established.
- A later read-only catalog query still reported the Web output and its queue
  available/idle. Catalog availability alone does not establish that receiver
  JavaScript is running or that audible output is ready.

### Findings and limits

Exact frontend source inspected:
`dc3caf60f124301a32e21bcb053523d2451a6bfa` (2.17.297.post1).

- [App.vue](https://github.com/music-assistant/frontend/blob/dc3caf60f124301a32e21bcb053523d2451a6bfa/src/App.vue#L124)
  displays the Login component whenever the API is not fully initialized,
  including reconnect/authentication. This appearance does not itself prove
  logout. Reconnection uses the saved token and initializes the interface again.
- [web_player.ts](https://github.com/music-assistant/frontend/blob/dc3caf60f124301a32e21bcb053523d2451a6bfa/src/plugins/web_player.ts#L380)
  tears down the receiver after a main API disconnect and remounts it after
  recovery. The transport retries using JavaScript timers. No general one-hour
  inactivity logout/disconnect timer was found in the inspected lifecycle paths.
- The frontend's 75-second stale-owner check belongs to another-tab playback
  takeover, not an independent idle shutdown timer. While idle/paused, its silent
  media helper is paused; it does not provide continuous audio activity.
- Host records did not show system sleep or a whole-browser restart around the
  observed events. Browser freezing is confirmed, but the exact Chrome policy
  and whether it initiated the historical connection loss remain unresolved.
- An isolated headless test did **not** reach a genuinely frozen state: timers
  continued and no freeze/resume events occurred. It is inconclusive and must
  not be cited as evidence that WebSocket keepalive survives or fails freezing.
- Adding MA to Chrome's site-activity exception list was suggested but not
  applied or validated. On the inspected Chrome version, discard opt-out is not
  an unconditional freeze exemption. Do not record that suggestion as a fix.

### Resume criteria and acceptance

Reopen WEB-001 only when Web playback is needed for actual use. Then:

1. Capture real-tab lifecycle events, visibility, discard/reload indicators,
   WebSocket close details and correlated MA events before returning to the tab.
   Distinguish freeze, discard, timer throttling and independent transport loss.
2. Reproduce with no audio in the background for at least one hour, then verify
   scheduled playback and the return-to-tab flow. Confirm sound onsite.
3. Verify stable device identity, frozen listening budgets while offline and
   preserved learning/session progress. Reconnection must follow the existing
   explicit-Resume rule for an interrupted session.
4. Investigate the concurrent upstream `KeyError` separately rather than assuming
   that preventing freeze necessarily fixes the HTTP 500.
5. If testing a site exception or another mitigation, confirm the actual
   freezability/lifecycle and repeat the long-idle scenario before claiming a fix.

Raw household logs, host addresses, player/account IDs, screenshots and local
experimental artifacts are intentionally excluded from this public record.
