# Browser receiver technical experiment

This is an isolated feasibility tool, not an installed feature or a production
receiver gateway. It uses the existing engine with a separate SQLite database,
no MQTT connection and a write-restricted MA adapter. The HA plan panel is not
changed. Read the [design](../../docs/design/browser-receiver.md) and
[validation record](../../validation/browser-receiver-poc.md) before extending it.

## What it proves

- A pinned SDK can adopt a gateway-admitted socket after browser audio unlock.
- A real MA receiver can be identified without matching names or discovery order.
- Closing or losing the receiver can freeze an owned session and require an
  explicit Resume after reconnection.
- Chrome can decode FLAC over an ordinary nonsecure HTTP origin.

The prototype uses MA 2.10.9 classification rules: `productName: 'Web Player'`
creates a standalone player/queue. An arbitrary custom product can become a
hidden protocol child without its own queue. That rule must be rechecked on
upgrades. Identity verification requires the SDK ID, gateway-observed v1
`client/init` ID and MA player ID to agree, with the current connection's
`softwareVersion` marker echoed by MA after its encrypted handshake.

## Run locally

Use Python 3.13+ and the repository's Python dependencies, plus Node 24+ and an
installed Chrome. From this directory:

```sh
npm ci --ignore-scripts
npm run build
```

Copy [config.example.json](config.example.json) to a private directory outside
the checkout. Replace its URLs, token and an existing short test playlist URI.
Make the private directory mode 700 and the file mode 600. The playlist must
belong to your own MA installation. Never use a household speaker's player ID
as a synthetic receiver identity.

From the repository root, with its Python environment active:

```sh
python tools/browser-receiver-poc/server.py \
  --private-config /absolute/private-directory/config.json \
  --state-dir /absolute/private-directory/state
```

The default bind address is loopback. Open the configured `public_url`, sign in
through HA, then **Enable audio and connect → Bind verified receiver → Listen
now / Resume**. Bind modifies only this temporary engine's plan. Existing family
plans, their schedules and selected outputs are not loaded.

Use a fresh state directory for independent runs. The process refuses MA writes
outside receiver IDs verified through its own transport. Keep the default
loopback binding unless deliberately testing a private LAN deployment with HA
authentication. A real NAS experiment can reuse the accepted application image
with separate source/state mounts and port; if launching a script in that image,
set `PYTHONPATH` to the image's application source directory. Do not mount the
deployed `/data` directory or connect its MQTT broker.

## Automated checks

```sh
python -m unittest discover -s tools/browser-receiver-poc -p test_lifecycle.py -v
```

The real-browser scripts expect a private `state/browser-auth.json` cookie file,
then write private reports/screenshots next to it:

```sh
cd tools/browser-receiver-poc
node verify.mjs /absolute/private-directory
node verify-lan.mjs /absolute/private-directory
```

For an explicitly controlled automation run, `server.py` can seed that cookie
from an optional `qa_tokens` object in the private config. It contains an HA
`access_token`, `refresh_token` and `expires` timestamp in milliseconds; it never
enters HTML, a query string, a window message or a public report. This shortcut
tests a validated existing grant and gateway admission, not the final first-use
OAuth flow or grant refresh. Omit it for normal interactive HA sign-in. Protect
and remove test sessions/configuration when finished.

Chrome runs with user-activation policy enforced and audio muting removed from
automation defaults. The harness briefly plays the chosen playlist on this
computer. The LAN check requires a reachable, nonsecure HTTP origin; localhost
is a secure context and cannot substitute for that check.

## Important prototype limits

- `lifecycle.py` uses private Engine APIs and an explicit durable receiver-loss
  marker. Integrate a reviewed public engine contract before production use.
- The SDK Core/Scheduler adapter uses its exported but `@internal` state/time
  handles. This coupling is pinned and tested, not an upstream stability promise.
- Decoder/scheduler telemetry is software evidence, not proof of physical
  audibility. The diagnostic `decodedFrames`/`renderedFrames` names count decoded
  chunks and scheduler submissions, not hardware-rendered PCM samples.
- Queue-clock accounting is frozen after detected loss. Unreported loss is
  bounded by observation/lease timing, not sample-exact. A process crash before
  the managed loss marker exists retains the engine's generic recovery behavior
  and has not passed this receiver-specific acceptance.
- Opening after an offline scheduled attempt does not add schedule retries. The
  existing scheduler consumes that attempt; a ready-before-start schedule and an
  interrupted-session Resume are different cases.
- This does not implement the family-facing HA launch/Save flow, a complete
  `/receiver` OAuth return, per-user receiver ownership or supported Windows,
  Safari, mobile/background and unattended operation.
- Stop the temporary process/container and close test pages after validation.
  MA may retain a disconnected player's registration briefly. Remove only exact
  experiment IDs/configs verified against your baseline; do not reload the
  shared provider or remove an unrelated universal player.

Dependencies are installed from [package-lock.json](package-lock.json). Generated
bundles, browser profiles, credentials and operational evidence are not committed.
See [third-party components](../../THIRD_PARTY_NOTICES.md) before distributing a
bundle; dependency package metadata does not replace bundled codec notices.
