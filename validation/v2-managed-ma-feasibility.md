# 2.0 managed MA: initial feasibility

Date: 2026-11-12. Branch: `develop/2.0`, based on frozen 1.0 source
`889953be582386c7cf15b290482a85296fd36e15`. This experiment evaluates supported
MA setup APIs before building independent English Listening controls. It does
not deploy 2.0 or establish consumer installation/network-speaker acceptance.
The [sanitized manifest](v2-managed-ma-feasibility.json) records exact checks and
prototype hashes.

## Fixture and isolation

The existing pinned MA 2.10.9 image ran in a separate disposable container with
fresh data, three synthetic one-second WAV files and no production mounts or
published ports. Its dedicated Docker bridge was internal-only and contained
only that instance. No HA, MQTT, receiver or real speaker was connected.
All requests targeted the container's loopback HTTP API. No playback commands
were issued; administrator credentials and returned IDs stayed in private test
state, outside Git. The harness guards against an already-configured server.

## Results

| Check group | Result |
| --- | --- |
| Fresh-server and protected-initialization guards | Passed |
| First administrator, builtin login and backend token through API | Passed without HA or MA frontend interaction |
| Anonymous/invalid bearer access and duplicate administrator setup | Rejected as expected |
| Filesystem setup form, directory configuration and returned provider ID | Passed; no ID/token copying or MA configuration-file edits in the setup flow |
| Player and playlist catalogs | Available without HA; no real devices/playlists in the fixture |
| Restart persistence | Administrator identity, backend token, single provider and configured directory retained |
| Synthetic file indexing | Three tracks observed after restart |
| AirPlay provider readiness | Enabled and loaded automatically in this fixture; reused without manual fields or duplicate creation |

There were **16 fresh-bootstrap checks and six final restart/protocol checks**.
The earlier five-check restart run is subsumed by the final six and is not added
again. A source-review expectation that AirPlay might need explicit creation did
not match this fixture's observed automatic availability; a setup wizard must
inspect/reuse existing providers before offering creation.

## Deployment constraint found

MA failed to start on Docker `--network none` because Zeroconf lacked a usable
interface. An internal-only bridge with its default interface choice also failed.
Seeding the supported discovery option `zeroconf_interfaces = "all"` into only
the stopped fixture's settings selected its explicit bridge address and allowed
startup. Other generated settings were preserved; no source patch, external
network route or production configuration change was required.

The stopped disposable instance used this supported setting, merged with its
other generated settings:

```json
{"core":{"discovery":{"domain":"discovery","values":{"zeroconf_interfaces":"all"}}}}
```

The API tests therefore do not prove that every new installation starts with
untouched defaults. A supported Server package needs a validated network profile.
The internal test bridge does not establish LAN discovery or speaker reachability.

## Limits and next gates

B&W Zeppelin and other network speakers remain mandatory. Actual discovery,
per-device pairing, playback/controls, reconnect and listening-budget tests on a
real LAN are still required. Protocol readiness and an empty player catalog do
not satisfy them. Human sound was not tested in this experiment.

English Listening's independent interface/authentication, first-run GUI, partial
setup retry/recovery, credential rotation, least-privilege backend access and
receiver/server installers are not implemented by this prototype. The pinned
MA long-lived token's expiry/recovery also needs a product policy. The prototype
relies on its actual isolated-container boundary and should not be repurposed as
a general external-endpoint client or expose administrator credentials to browsers.

## Cleanup and preservation

The disposable container, internal network, test files and test credentials were
removed. All five original production containers retained their IDs/start times
and remained running. No production listening store was mounted or scheduler
started. The frozen 1.0 source and private backups remain separate from this work.

To reproduce, provision a fresh isolated instance with the documented test-network
profile, set `EL_V2_DISPOSABLE=1`, mount only synthetic media and the prototype
scripts, then run `bootstrap_ma.py --disposable`. Restart only that instance and
run `verify_ma_restart.py --disposable --enable-airplay`. Keep generated private
state outside source control, and remove the disposable resources after recording
sanitized results.
