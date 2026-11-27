# Dedicated Web receiver for development checks

This is a **test harness**, not the user-facing local receiver feature. It uses the public `SendspinPlayer` API from the SDK pinned in `tools/browser-receiver-poc/package-lock.json`. It connects directly to an existing trusted LAN MA endpoint with legacy/unpaired Web access enabled; it does not request an administrator token or alter MA settings. Do not enable legacy access just for this test on an untrusted network.

Build using the existing test dependencies:

```sh
cd tools/browser-receiver-poc
npm ci
receiver_deps="$(pwd)/node_modules"
NODE_PATH="$receiver_deps" ./node_modules/.bin/esbuild ../v2-feasibility/web-receiver/receiver.js --bundle --format=esm --outfile=../v2-feasibility/web-receiver/receiver.bundle.js
```

Serve only this directory at a loopback HTTP origin, open it in Chrome and enter the Sendspin WebSocket URL. Click **Enable audio and connect** directly to unlock audio. It starts at 15% volume.

Read the identity printed on the page and verify the corresponding Sendspin Web
player appears in MA. In either version, open **Edit plan → Plan settings → Output
device**, use **Refresh** if necessary, select this player and save. No application
allowlist or `dev_player_ids` configuration is required. A separate receiver is
convenient for a controlled test, but both development versions can select MA's
other available outputs too. They share those devices and do not arbitrate
cross-instance playback conflicts; coordinate the two GUIs when testing.

Closing the page disconnects this output; reopen at the same browser origin/profile
to reuse its identity. A new origin or cleared storage creates a new identity,
which must be selected again if the plan still points to the old one. Each plan's
**Schedule → Enabled / Disabled** controls scheduled starts; neither version has a
development-wide schedule lock. Disabling a schedule does not pause current audio.

The playback test checks stream negotiation and receiver state. A human must separately confirm that the intended physical speaker is audible and sounds correct. Do not treat a running AudioContext as proof of physical sound.
