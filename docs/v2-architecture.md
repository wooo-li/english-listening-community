# Standalone architecture for English Listening 2.1

The browser opens the listening service directly. It signs in with the household account and sends plan, playlist and playback requests to the service over HTTP. The service stores schedules and progress in SQLite and uses the Music Assistant API to manage playlists and control playback. Music Assistant delivers audio to the selected network speaker or browser receiver. The standard deployment requires no Home Assistant server or MQTT broker.

```mermaid
flowchart LR
    UI[Phone or desktop browser] -->|Household login and HTTP API| EL[English Listening]
    EL --> DB[(SQLite)]
    EL -->|Authenticated API| MA[Music Assistant]
    MA -->|Audio| Speaker[Selected speaker or receiver]
```

See [Installation](installation.md) and [2.1 playlist management](design/playlist-management-v2.1.md) for current setup and library behavior.

## Historical 2.0 implementation

The detailed diagrams below describe the dev13 preview, including its then-separate receiver tab. The 2.1 receiver opens inside the control page. The [dev13 validation record](../validation/v2-web-receiver.md) documents that deployment. For the older dashboard design, see [1.0 architecture](architecture.md).

## Dev13 system

The diagram shows the deployed dev13 responsibilities. All application modules
below run in the existing Python process; the Web receiver adds no new container.

```mermaid
flowchart LR
    subgraph Device["User device / browser — same application origin"]
        Controls["Standalone controls + Library<br/>HTML / CSS / JavaScript"]
        Receiver["Dedicated /receiver tab<br/>pinned Sendspin SDK + Web Audio"]
        LocalAudio["Device speakers / OS audio output"]
    end

    subgraph NAS["NAS / Docker host"]
        subgraph App["2.0 application container: one Python process"]
            Web["aiohttp web server<br/>static pages + authenticated HTTP APIs"]
            Auth["LocalAuth<br/>account, session, Origin and CSRF checks"]
            Engine["Listening engine<br/>schedule, repeats, budget, progress"]
            Registry["Receiver registry<br/>verified identities, leases, render permits"]
            Gateway["Receiver WebSocket gateway<br/>ticket admission + protocol relay"]
            Importer["Importer<br/>upload, validate, publish playlist"]
            Adapter["MA API client"]
        end
        State[("Private 2.0 state mount<br/>SQLite + config + uploads + logs")]
        Media[("Shared NAS audio files<br/>audio + M3U8 playlists")]
        MA["Existing Music Assistant container<br/>shared with 1.0"]
        Legacy["1.0 app / HA / MQTT<br/>separate environment"]
    end

    Outputs["Network speakers, including B&W target<br/>provider/device-dependent; acceptance pending"]

    Controls <-->|"same-origin HTTP: pages, JSON and uploads"| Web
    Web --> Auth
    Web --> Engine
    Web --> Importer
    Web --> Adapter
    Web --> Registry
    Auth --> State
    Engine --> State
    Registry --> State
    Importer --> State
    Engine <--> Registry
    Gateway <--> Registry
    Gateway --> Auth
    Receiver <-->|"same-origin WebSocket<br/>admission, protocol audio and scoped lifecycle controls"| Gateway
    Gateway <-->|"server-authenticated Sendspin WebSocket<br/>MA /sendspin"| MA
    Engine --> Adapter
    Importer --> Adapter
    Adapter <-->|"Bearer-authenticated POST /api<br/>JSON commands and results"| MA
    Importer -->|"validated files + playlist"| Media
    Media -->|"filesystem provider reads files"| MA
    Receiver -->|"decode + browser audio"| LocalAudio
    MA <-->|"configured AirPlay / Cast / DLNA providers"| Outputs
    Legacy -.->|"same backend, library and outputs"| MA
```

The family selects **Local receiver (this device)** in Edit plan, enables audio
in the separate receiver tab and saves the verified output. There is no need to
visit MA's page. The control page itself never decodes audio. Local audio follows
**MA → application WebSocket gateway → receiver/SDK → device audio output**;
network-speaker audio follows MA's configured provider path. The gateway forwards
audio/protocol messages; it does not become another decoder or learning scheduler.

Controls and Receiver have separate lifetimes. Opening Controls alone creates
no receiver. Its local-device selection opens/focuses an origin-scoped receiver
window; **Back to listening controls** preserves that window and its connection.
Closing Controls does not stop either the receiver or the NAS engine. Closing or
losing the receiver revokes its local rendering permission and invokes scoped
progress-preserving recovery; no other speaker is selected automatically.

An existing MA Web player remains an ordinary catalog output. It is not required
for the integrated dev13 receiver flow. The earlier separate test page is
historical feasibility tooling, not the family-facing entry point.

## Technology and hosting

| Part | Implementation |
| --- | --- |
| Application backend | Python 3.13+; `aiohttp` for the HTTP server, routes, middleware and outbound MA requests |
| Application frontend | Static HTML/CSS and plain JavaScript ES modules; native Web Components for the reusable plan card |
| Business rules | Python engine running as an asynchronous background task in the web-server process |
| Application database | Python `sqlite3`; one private `listening.sqlite3` database per app instance |
| Media storage | NAS filesystem/bind mount; audio bytes are files, not database blobs |
| Media inspection | Mutagen; FFmpeg is used for the available import validation/decoding checks |
| Playback backend | Separate Music Assistant service/container |
| Browser audio endpoint | Integrated `/receiver` page; locally bundled Sendspin JS 6.0.0 and browser audio, through the app gateway |
| Receiver lifecycle | Registry/gateway plus Engine's public managed-output interface; existing LocalAuth and SQLite |
| Build/verification tooling | Python tests, Node.js/esbuild for the pinned SDK bundle and Node.js/Playwright tests; Node.js is build/test-only |

[`python -m listening`](../listening/__main__.py) calls `aiohttp.web.run_app`.
The [application factory](../listening/app.py) serves `/`, `/library`, `/receiver`,
`/static/`, HTTP APIs and the receiver WebSocket from the same listener in
local-authentication mode. A separate
Nginx, Node, React or Vue runtime is not required for these pages. The reference
Compose mapping publishes application port 8098 at host port 19098 by default;
these are deployment settings, not hardcoded browser service addresses.

The portable Dockerfile uses a Python 3.13 base. The existing NAS compatibility
[Dockerfile](../Dockerfile.nas) reuses a cached MA upstream runtime image, clears
its entry point and runs only the listening application. Reusing that base does
not embed or start another MA server in the application container. The recorded
NAS application tests ran on Python 3.14.7; supported runtime and dependency
constraints remain defined by the source/package files.

## How the browser renders HTML

This frontend uses client-side rendering with ordinary JavaScript and native Web
Components, rather than React, Vue, JSX or a server-side template engine.

1. `GET /` returns `control.html`, which contains the app shell, navigation,
   household sign-in form and an `<english-listening-plan-card>` element.
2. The browser loads `standalone.js`, `locale.js` and `plan-card.js` as ES modules.
   The card module registers its custom element and creates its HTML/CSS inside
   a Shadow DOM. The Python server does not execute this browser code.
3. `standalone.js` gets JSON from the authenticated app APIs. It supplies that
   data to the card through its in-memory adapter. The card maintains local draft,
   pending acknowledgement and slider state, updating existing DOM fields.
4. Polling updates values and controls without reloading the page. A user action
   sends an HTTP request and consumes the returned acknowledgement/state.
5. Library uses `import.html` with its own ordinary script and DOM bindings for
   file input, previews and ordering; it shares `locale.js` in standalone mode.
6. `GET /receiver` serves `receiver.html`; `receiver.js` binds its own status,
   permission and live-volume UI. `receiver-audio.js` connects the pinned SDK's
   protocol core and scheduler. It shares `locale.js`, but not the Controls DOM
   or its polling/render lifecycle.

```mermaid
sequenceDiagram
    participant Browser
    participant Web as aiohttp server
    participant JS as Browser JavaScript / Web Component
    participant Engine as Python engine
    Browser->>Web: GET / and /static/*.js
    Web-->>Browser: HTML, CSS and JavaScript files
    Browser->>JS: Execute modules, register custom element, create Shadow DOM
    JS->>Web: GET /api/plans and /api/player
    Web->>Engine: Read plan and playback state
    Engine-->>Web: State snapshot
    Web-->>JS: JSON
    JS->>JS: Update existing DOM; keep local edits
    Browser->>JS: Click a control
    JS->>Web: POST save or command
    Web->>Engine: Validate and apply requested operation
    Web-->>JS: State / acknowledgement
    JS->>JS: Update pending and saved presentation
```

The server host is aiohttp; the UI renderer is browser JavaScript. Node.js is used
for tests and the committed receiver SDK's build recipe, not to host this app.
Receiver modules and bundled dependencies are served locally; runtime has no CDN
dependency or additional Node.js process.

## Browser-to-application communication

The browser signs in through `/auth/setup` or `/auth/login`. The server checks the
private first-claim code when creating the first household account, hashes the
password with scrypt, and issues an HttpOnly session cookie. Session records store
cookie hashes rather than raw cookie values. Mutations require the configured
Origin and `X-Requested-With` header; HTTPS also enables the cookie's Secure flag.
HTTP on the current trusted LAN does not encrypt these exchanges.

Controls read plans, current output and catalogs through the application's HTTP
API. Save, Pause, Resume, Seek and Volume are explicit JSON requests. Uploads use
multipart HTTP to the same application. Backend credentials, local filesystem
paths and the private setup code are not returned by the public context endpoint.

The standalone host adapts the shared card's HA-shaped in-memory interface to
these HTTP calls. The `hass`-shaped object and `mqtt.publish`-shaped callback are
compatibility interfaces inside JavaScript; in standalone mode they do not
contact an HA server or MQTT broker. The real HA card remains reusable for the
legacy authentication/control mode.

Current foreground state polling waits about one second after each completed
refresh; hidden tabs use about five seconds. A refresh reads plans and the
selected plan's output state. Commands are serialized, and stale reads are
discarded when a command supersedes them. Device catalog refresh is separate:
initial view loading and the user's Refresh button request MA's registered
outputs. There is no ten-second device-discovery loop. The application also
maintains a periodically refreshed playlist catalog; this is distinct from
device discovery.

Language is presentation state in the browser. Standalone supports Automatic,
English and Simplified Chinese, persisting the preference in browser storage.
Names supplied by users/providers remain unchanged; service-owned messages use
descriptors with an English fallback and optional Chinese text. Locale changes
do not save a plan or issue playback commands. Plan, playlist, track and device
names remain user/provider content even if they resemble a translated system
label. Receiver messages use the same current browser language preference.

## Application-to-MA communication and scheduling

The [MA adapter](../listening/ma.py) sends an HTTP POST to MA's `/api`, with an
`Authorization: Bearer ...` server credential. Its JSON envelope contains
`message_id`, `command` and `args`. Examples include playlist catalog reads,
`players/all`, `player_queues/get`, queue loading, playback controls and live
volume. The adapter handles ordinary JSON results and MA's streamed
newline-delimited results. This remains MA's command API, not a browser database connection. The integrated
receiver adds a separate, server-authenticated Sendspin WebSocket to MA's
`/sendspin`; protocol/audio traffic is not tunneled through the JSON command API.
MA credentials remain server-side.

The [engine](../listening/engine.py) checks state and scheduling approximately
once per second. It expands the playlist into ordered occurrences, such as
`AA BB CC`, and uses MA queue-item identities to track the owned session. Repeat
counts, playlist rounds, actual listening budgets, pause accounting, bookmarks
and recovery belong to this application. MA repeat/shuffle/autoplay settings are
set to suit the engine's explicit sequence rather than providing a second
independent learning scheduler.

Each plan stores its actual MA output ID. Each app instance allows one active
listening plan at a time. Closing the control page does not stop the NAS engine.
An integrated receiver's lease/audio evidence can make it unavailable even while
MA still has a registered player entry. Losing that receiver preserves the last
trusted learning/budget checkpoint, and reconnecting alone does not resume an
interrupted stream. The user returns to the plan and uses Resume.

The current application has no development-wide schedule lock or Web-only device
allowlist. Users enable or disable each plan through its GUI. The 1.0 and 2.0
applications have independent plans/databases but share MA, playlists, physical
outputs, queues and live volume. Receiver integration does not reset existing
plan enable flags. New plans still start disabled, and Weekly schedule displays
the real saved/draft plan state independently of receiver online/offline status. They do not arbitrate cross-instance playback
conflicts; using the same output from both applications can affect the same
queue. This accepted shared-backend behavior is not changed by separate app
containers or databases.

## Dedicated receiver onboarding and audio authorization

The [registry and gateway](../listening/receivers.py) reuse the existing LocalAuth
household session and private Store. A nonsecret browser-origin reference links
Controls to its receiver; the actual SDK identity, fresh connection marker and
current MA player/queue relationship prove the output binding. Display names,
IP addresses and connection order are not binding evidence. Only a verified real
MA player ID reaches the plan configuration; the dropdown's local-choice sentinel
is never saved.

```mermaid
sequenceDiagram
    actor Family
    participant Controls
    participant Receiver
    participant App as v2 app / registry / gateway
    participant MA as Music Assistant
    Family->>Controls: Edit plan, select Local receiver (this device)
    Controls->>Receiver: Open or focus separate receiver page
    Controls->>App: Create session-bound plan/edit launch
    Family->>Receiver: Enable audio gesture
    Receiver->>Receiver: Construct/unlock AudioContext before network awaits
    Receiver->>App: Request ticket, then WebSocket admission
    App-->>Receiver: Accept session-bound admission
    Receiver->>App: SDK client/init
    App->>MA: Authenticated Sendspin connection, forward handshake
    MA-->>App: SDK protocol responses
    App-->>Receiver: Relay protocol responses
    App->>MA: Verify exact identity, marker and queue relationship
    App-->>Controls: Verified launch result for matching edit context
    Controls->>Controls: Connected, not saved
    Family->>Controls: Save plan
    Controls->>App: Revision-checked Save with real output ID
    Note over Controls,MA: Connecting does not itself Save or issue Play
```

The receiver shell requires the same household login. Admission also checks exact
Origin and a short-lived, session-bound one-use ticket supplied in a WebSocket
control frame, not in a URL. Session expiry/logout closes only that session's
receivers. Application control frames use a separate reserved namespace from the
SDK protocol. MA's credential is used by the server only; users do not sign into
MA to make this device a receiver.

Onboarding state checks are bounded to the active launch, and window/broadcast
messages are notification hints followed by authenticated reads. A late handshake
cannot overwrite a different plan, a newer output choice or a cancelled edit.
Unrelated text edits and language changes remain valid. Existing ready receivers
are focused without reload; duplicate pages cannot silently take over.

Before an owned start, Engine requires a ready managed output and a renderer
prepare acknowledgement before sending MA its start command. Per-stream ownership
checks then authorize buffered decoded audio. The adapter waits for clock sync,
retimes a held opening if necessary and keeps decoder-generation fencing separate
from the renderer generation needed to drain already-decoded samples after end.
This local output does not promise multiroom synchronization.

Receiver render-clock evidence uses actual scheduled source intervals, counts
source overlaps once and accounts for base/output latency. It combines with the
owned MA queue evidence rather than trusting MA's clock or decoded chunk counts
alone. A separate drained-tail proof is scoped to the current permit. The narrow
terminal-EOF metadata tolerance requires positive rendering and that proof; it
cannot grant completion from zero render evidence or MA idle alone.
Precise rules and observed scope are in the
[integration validation](../validation/v2-web-receiver.md) and
[receiver design](design/browser-receiver.md).

A lost transport/audio context closes local rendering, expires its lease and
pauses only the matching owned session. Timers use a five-second freshness
threshold, not a guaranteed physical stop deadline. A renewed connection does
not inherit the old render permit. Live volume applies to this receiver's own
software level; it is neither a plan default nor a copy of another device's
volume or an instruction to change OS mute/volume.

## Persistence and files

The [Store](../listening/store.py) is a SQLite table with a text primary key and
JSON-encoded text values. It enables WAL journaling and `synchronous=FULL`.
Examples of stored records are plan configuration/drafts, learning progress,
session/recovery checkpoints, cached catalog metadata, import jobs and local
account/session records and private verified receiver mappings. Receiver leases
and live permits are transient; persisted mapping/recovery information is loaded
before generic queue recovery so stale MA time cannot advance an interrupted
managed session. There is one writer process per app database.

Private JSON deployment configuration is a file alongside private application
state. In-progress uploads and prepared files use `data_dir/uploads`. The
[importer](../listening/imports.py) checks file/archive paths, size limits, audio
metadata and decoding, then publishes validated audio and an M3U8 playlist into
the shared audio root. It asks the configured MA filesystem provider to index
the catalog. That provider-wide indexing is a shared-backend operation.

App state, staging and shared media are separate backup/lifecycle concerns.
Restarting an app container retains its mounted database and files; deleting an
app database does not remove audio files or MA's catalog. MA maintains its own
state independently. This document does not specify MA's internal database
engine or schema, which are outside this application's persistence contract.

## Implemented components and remaining product work

The dedicated same-origin receiver is implemented in dev13; it is no longer only
a proposal or an external test page. **The NAS deployment is a developer preview,
not yet a stable household release.** Runtime/image source verification passed
for revision `31750b0`; the original services and saved state were preserved.
Read [integration validation](../validation/v2-web-receiver.md) for the exact
revision, software evidence and remaining checks rather than inferring support
from implementation status.

| Implemented in dev13 | Remaining or not yet accepted |
| --- | --- |
| Independent controls, local login, Library, engine and private app state | Family-facing server installer, guided MA provisioning and upgrades |
| Existing MA integration and per-plan output selection | Mandatory B&W Zeppelin end-to-end/reconnection/acoustic acceptance and full protocol/device matrix |
| Deployed receiver launch, verified binding, authenticated gateway and managed-session lifecycle | Windows, physical phone/tablet and acoustic acceptance beyond the recorded software checks |
| English/Chinese controls, receiver and browser-local language preference | Owner recovery, credential rotation and consumer backup/restore workflow |
| Separate receiver tab using browser/OS output | Native macOS/Windows receiver installers and unattended/background guarantees |

Desktop receiver targets are awake macOS Chrome and Windows Chrome/Edge.
Phone/tablet foreground playback is experimental; a mobile viewport or iPhone-like
user-agent test is not an actual iOS/WebKit or Android device acceptance test.
Lock-screen, background and long-idle automatic playback remain unverified.
The earlier Chrome/MA Web-device freezing investigation stays deferred; the new
receiver handles basic lifecycle loss without promising to prevent OS/browser
suspension.

MA provides the network-speaker integration. AirPlay, Google Cast and DLNA remain
provider/device/version-dependent paths, not protocols newly implemented or
universally verified by this application. B&W network-speaker support remains a
mandatory product requirement; the Web receiver does not replace that work.
Connected sockets, healthy containers and scheduled native sources do not prove
physical audibility or acoustic quality.

For configuration and shared-output behavior, see the
[standalone development guide](v2-standalone-development.md). Dated evidence is
separated into [dev13 Web receiver integration](../validation/v2-web-receiver.md),
[GUI scheduling](../validation/v2-gui-scheduling.md),
[historical receiver PoC](../validation/browser-receiver-poc.md) and
[native receiver experiments](../validation/native-receiver-macos.md).

## Operational diagnostics

The application adds structured JSON event logging alongside its mutable SQLite
state. Context variables correlate HTTP/MQTT requests, durable listening sessions
and MA message IDs without logging request bodies or credentials. Key lifecycle,
command outcomes, schedule and occurrence changes are INFO; routine request
starts and successful HTTP/MA transport details are DEBUG, including mutations.
Distinct explicit failures retain their outcomes; only background repeats are
coalesced. Command intent and observed queue playback use separate fields/events.
Private size-rotated files under `data_dir/logs` survive container recreation.
An authenticated, CSRF-protected diagnostic export produces a bounded sanitized
ZIP on a worker thread; it does not contact MA or copy databases/configuration.
See [Logs and diagnostic exports](observability.md) for privacy, retention and
the distinction between request acceptance and observed playback.
